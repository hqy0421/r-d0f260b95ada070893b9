import { setupProduction } from "./production.js";

const byId = id => document.getElementById(id);
const labels = {active: "进行中", paused: "已暂停", finished: "已排完", archived: "已封存"};
const cuePlayer = new Audio();
let script;
let room;
let recording;
let draft;
let pending;
let busy = false;

async function request(path, data) {
  const options = data === undefined ? {} : data instanceof Blob
    ? {method: "POST", body: data}
    : {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(data)};
  const response = await fetch(path, options);
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error);
    error.status = response.status;
    throw error;
  }
  return result;
}

function roomPath(id = room.id) {
  return "/api/rooms/" + id;
}

function show(message) {
  byId("status").textContent = message;
}

function button(label, run) {
  const element = document.createElement("button");
  element.type = "button";
  element.textContent = label;
  element.addEventListener("click", run);
  return element;
}

function guarded(run) {
  return async event => {
    event?.preventDefault();
    if (busy) return;
    busy = true;
    try {
      await run();
    } catch (error) {
      if (error.status === 409 && room) {
        try {
          room = await request(roomPath());
          await render();
        } catch (refreshError) {
          show(refreshError.message);
          return;
        }
      }
      show(error.message);
    } finally {
      busy = false;
    }
  };
}

function selectedScene() {
  return script.scenes.find(scene => scene.id === room.scene);
}

function setRoles() {
  const scene = script.scenes.find(scene => scene.id === byId("scene").value);
  const roles = [...new Set(scene.lines.map(line => line.role))];
  byId("role").replaceChildren(...roles.map(role => new Option(role, role)));
}

function silence() {
  cuePlayer.pause();
  if ("speechSynthesis" in window) window.speechSynthesis.cancel();
}

function cueVoice(text) {
  if (!("speechSynthesis" in window)) return;
  const voice = window.speechSynthesis.getVoices().find(item => item.localService && /^zh/i.test(item.lang));
  if (!voice) return;
  const utterance = new SpeechSynthesisUtterance(text);
  utterance.voice = voice;
  utterance.lang = voice.lang;
  window.speechSynthesis.speak(utterance);
}

async function mutate(action, data = {}) {
  const result = await request(roomPath() + "/" + action, {...data, revision: room.revision});
  room = result.room;
  return result.event;
}

function renderReview(takes) {
  const review = byId("review");
  const open = new Set(Array.from(review.querySelectorAll("details[open]"), item => item.dataset.take));
  review.replaceChildren();
  for (const take of [...takes].reverse()) {
    const panel = document.createElement("details");
    panel.dataset.take = take.number;
    panel.open = take.number === room.take || open.has(String(take.number));
    const title = document.createElement("summary");
    title.textContent = "第 " + take.number + " 次 · " + labels[take.status] + " · " + take.entries.length + " 句";
    const list = document.createElement("ol");
    for (const entry of take.entries) {
      const row = document.createElement("li");
      const time = (entry.at_ms / 1000).toFixed(1);
      const sourceTag = entry.kind === "actor" && entry.source === "manual" ? " · 手选" : "";
      row.textContent = time + " 秒 · " + entry.role + " · " + entry.line_id + " · " + entry.text + sourceTag;
      const detail = document.createElement("small");
      detail.textContent = entry.kind === "partner" ? "当时提示：" + (entry.hint || "使用台词原文")
        : "选读：" + entry.reading + (entry.matched ? " · 匹配：" + entry.matched.matched : " · 手选（未走候选匹配）");
      row.append(detail);
      if (entry.audio) {
        const player = document.createElement("audio");
        player.controls = true;
        player.preload = "none";
        player.src = roomPath() + "/audio/" + entry.id;
        player.setAttribute("aria-label", entry.role + " " + entry.line_id + " 的回听音频");
        row.append(player);
        if (entry.audio === "cue") row.append(button("用本机语音读提示", () => {
          silence();
          cueVoice(entry.hint || entry.text);
        }));
      }
      list.append(row);
    }
    panel.append(title, list);
    review.append(panel);
  }
}

function loadHint() {
  const key = byId("hint-line").value;
  const line = selectedScene().lines.find(item => item.id === key);
  byId("hint").value = line ? room.hint_overrides[key] ?? line.hint : "";
}

async function render() {
  byId("desk").hidden = false;
  const scene = selectedScene();
  byId("take").textContent = scene.title + " · 第 " + room.take + " 次 · " + labels[room.status];
  byId("pause").textContent = room.status === "paused" ? "继续" : "暂停";
  byId("pause").disabled = !["active", "paused"].includes(room.status);
  byId("suggest").disabled = room.status !== "active";
  byId("record").disabled = room.status !== "active" && !recording;
  byId("matches").replaceChildren();
  const actorLines = room.available.filter(line => line.role === room.role);
  byId("samples").replaceChildren(...actorLines.map(line => button("选读 " + line.text, () => {
    byId("reading").value = line.text;
    byId("matches").replaceChildren();
  })));
  byId("manual").replaceChildren(...actorLines.map(line => {
    const after = line.after?.length ? " · 接在 " + line.after.join("、") + " 后" : "";
    return button("手选 " + line.text + " · " + line.id + after, guarded(async () => {
      if (recording) throw new Error("请先结束当前录音。");
      if (pending && draft) throw new Error("请先重试保存上一句录音。");
      const reading = byId("reading").value.trim();
      if (!reading) throw new Error("先填写或点选本次实际要念的选读片段，再手选台词。");
      // 手选不依赖候选结果；服务端会按确认当时的实际进度重新核对资格。
      const event = await mutate("manual", {line_id: line.id, reading});
      if (draft) {
        pending = {roomId: room.id, eventId: event.id, blob: draft};
        byId("pending-audio").hidden = false;
      }
      discardDraft();
      byId("reading").value = "";
      byId("matches").replaceChildren();
      await render();
      if (pending?.eventId === event.id) {
        await savePending();
        await refreshRecordingReview();
      }
      show("已手选确认 " + line.id);
    }));
  }));
  if (!actorLines.length) byId("manual").replaceChildren();
  byId("manual-hint").hidden = !actorLines.length;
  const partners = room.available.filter(line => line.role !== room.role);
  byId("partners").replaceChildren(...partners.map(line => button(
    "播放 " + line.role + " · " + (line.hint || line.text),
    guarded(async () => {
      const event = await mutate("partner", {line_id: line.id});
      silence();
      cuePlayer.src = roomPath() + "/audio/" + event.id;
      const played = cuePlayer.play().then(() => true, () => false);
      cueVoice(event.hint || event.text);
      await render();
      show(await played ? "已接对手句 " + event.line_id : "浏览器未播放提示音。可在历次回听中重试。");
    })
  )));
  if (!partners.length) byId("partners").textContent = "当前没有可接的对手句。";
  const hintSelect = byId("hint-line");
  const previous = hintSelect.value;
  hintSelect.replaceChildren(...scene.lines.filter(line => line.role !== room.role)
    .map(line => new Option(line.role + " · " + line.text, line.id)));
  if ([...hintSelect.options].some(option => option.value === previous)) hintSelect.value = previous;
  hintSelect.disabled = !hintSelect.options.length;
  byId("revise").querySelector("button").disabled = hintSelect.disabled;
  loadHint();
  await refreshRecordingReview();
}

async function refreshRecordingReview() {
  byId("pending-audio").hidden = !pending;
  renderReview(await request(roomPath() + "/review"));
}

async function savePending() {
  if (!pending) return;
  await request(roomPath(pending.roomId) + "/audio/" + pending.eventId, pending.blob);
  pending = null;
  byId("recording-status").textContent = "录音已保存。";
}

function discardDraft() {
  draft = null;
  if (recording) {
    const previous = recording;
    recording = null;
    if (previous.state !== "inactive") previous.stop();
  }
  byId("record").textContent = "录制选读";
  byId("recording-status").textContent = "";
}

byId("setup").addEventListener("submit", guarded(async () => {
  const next = await request("/api/rooms", {scene: byId("scene").value, role: byId("role").value});
  silence();
  discardDraft();
  byId("reading").value = "";
  room = next;
  location.hash = room.id;
  await render();
  show("现在排练 " + room.role + "。");
}));
byId("scene").addEventListener("change", setRoles);
byId("reading").addEventListener("input", () => byId("matches").replaceChildren());
byId("hint-line").addEventListener("change", loadHint);
byId("pause").addEventListener("click", guarded(async () => {
  await mutate(room.status === "paused" ? "resume" : "pause");
  if (room.status === "paused") silence();
  await render();
  show(labels[room.status]);
}));
byId("restart").addEventListener("click", guarded(async () => {
  await mutate("restart");
  silence();
  discardDraft();
  byId("reading").value = "";
  await render();
  show("已保留前次排练，从场首重演。");
}));
byId("revise").addEventListener("submit", guarded(async () => {
  await mutate("hint", {line_id: byId("hint-line").value, hint: byId("hint").value});
  await render();
  show("已更新下次交棒的对手提示。");
}));
byId("suggest").addEventListener("click", guarded(async () => {
  const reading = byId("reading").value;
  const matches = await request(roomPath() + "/suggest", {revision: room.revision, reading});
  if (reading !== byId("reading").value) return;
  const lines = selectedScene().lines;
  byId("matches").replaceChildren(...matches.map(match => {
    const line = lines.find(item => item.id === match.line_id);
    const after = line.after.length ? " · 接在 " + line.after.join("、") + " 后" : "";
    const title = "确认 " + line.text + " · " + line.id + after + " · " + Math.round(match.score * 100) + "%";
    return button(title, guarded(async () => {
      if (recording) throw new Error("请先结束当前录音。");
      if (pending && draft) throw new Error("请先重试保存上一句录音。");
      const event = await mutate("confirm", {line_id: line.id, reading});
      if (draft) {
        pending = {roomId: room.id, eventId: event.id, blob: draft};
        byId("pending-audio").hidden = false;
      }
      discardDraft();
      byId("reading").value = "";
      await render();
      if (pending?.eventId === event.id) {
        await savePending();
        await refreshRecordingReview();
      }
      show("已确认 " + line.id);
    }));
  }));
  show(matches.length ? "请按接话位置确认候选。" : "当前没有匹配的本角色台词。");
}));
byId("save-audio").addEventListener("click", guarded(async () => {
  await savePending();
  await refreshRecordingReview();
}));
byId("record").addEventListener("click", guarded(async () => {
  if (recording) {
    if (recording.state === "recording") recording.stop();
    return;
  }
  if (!navigator.mediaDevices?.getUserMedia || !window.MediaRecorder) {
    throw new Error("当前浏览器无法录音，可继续使用选读片段排练。");
  }
  const stream = await navigator.mediaDevices.getUserMedia({audio: true});
  let recorder;
  try {
    recorder = new MediaRecorder(stream);
    const chunks = [];
    recorder.addEventListener("dataavailable", event => chunks.push(event.data));
    recorder.addEventListener("stop", () => {
      stream.getTracks().forEach(track => track.stop());
      if (recording !== recorder) return;
      recording = null;
      const blob = new Blob(chunks, {type: recorder.mimeType.split(";")[0]});
      draft = blob.size > 0 && blob.size <= 2_000_000 ? blob : null;
      byId("record").textContent = "录制选读";
      byId("record").disabled = room.status !== "active";
      byId("recording-status").textContent = draft ? "录音待随下一句确认保存。" : "录音为空或超过 2 MB。";
    });
    recorder.start();
  } catch (error) {
    stream.getTracks().forEach(track => track.stop());
    throw error;
  }
  draft = null;
  recording = recorder;
  byId("record").textContent = "结束录制";
  byId("recording-status").textContent = "正在录制。";
}));

try {
  script = await request("/api/script");
  setupProduction(() => ({ script, current: room?.scene ?? byId("scene").value, roomId: room?.id }));
  byId("scene").replaceChildren(...script.scenes.map(scene => new Option(scene.title, scene.id)));
  setRoles();
  const id = location.hash.slice(1);
  if (/^[a-f0-9]{32}$/.test(id)) {
    room = await request(roomPath(id));
    byId("scene").value = room.scene;
    setRoles();
    byId("role").value = room.role;
    await render();
    show("已恢复 " + room.role + " 的排练。");
  }
} catch (error) {
  show(error.message);
}

