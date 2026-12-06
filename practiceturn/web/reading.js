import { actions, api, button, card, download, input, label, make, metric, note, options, scenes, section, select,
  table } from "./production.js";

function seconds(value) {
  return value.toFixed(1) + " s";
}

function roleChart(items) {
  const body = make("ul", null, { class: "reading-chart", "aria-label": "角色桌读分钟估计" });
  const longest = Math.max(1, ...items.map(row => row.estimated_seconds));
  for (const item of items) {
    const line = make("li");
    const bar = make("span", null, { class: "reading-bar", "aria-hidden": "true" });
    const fill = make("span");
    fill.style.width = (100 * item.estimated_seconds / longest) + "%";
    bar.append(fill);
    line.append(make("span", item.role), bar, make("span", seconds(item.estimated_seconds)));
    body.append(line);
  }
  return body;
}

export function readingRoom(dialog, context) {
  const scene = select(scenes(context.script), context.current);
  const rate = input("number", 175, { min: 60, max: 430, step: 1, required: true });
  const rest = input("number", .55, { min: 0, max: 8, step: ".05", required: true });
  const role = select([]);
  const wanted = input("search", "", { placeholder: "按句号或关键词查台词" });
  const eventLevel = select([["", "全部依赖层"]]);
  const form = make("form");
  const message = make("p", null, { role: "status" });
  const stats = make("div");
  const overall = card("角色负荷");
  const depth = card("剧本接话依赖层");
  const detail = card("桌读逐句");
  const chart = make("div");
  const graphGroups = make("div");
  const lineView = make("div");
  const modes = actions(label("角色", role), label("依赖层", eventLevel), label("定位台词", wanted));
  const run = make("button", "估算桌读", { type: "submit", class: "primary" });
  const file = button("下载估时页", exportEstimate);
  file.disabled = true;
  let model;
  let sequence = 0;
  form.append(actions(label("场次", scene), label("每分钟约读字词", rate), label("每句留白秒数", rest), run, file));
  overall.append(chart);
  depth.append(graphGroups);
  detail.append(modes, lineView);
  section(dialog, "桌读估时", "从当前剧本原词和已登记的接话关系估算工作量。");
  dialog.append(form, message, stats, overall, depth, detail);

  function clear() {
    sequence++;
    model = null;
    file.disabled = true;
    for (const view of [stats, chart, graphGroups, lineView]) view.replaceChildren();
    note(message, "估时条件已改动，重新计算即可查看。");
  }

  function paint() {
    if (!model) return;
    const query = wanted.value.trim().toLocaleLowerCase();
    const lines = model.lines.filter(item => (!role.value || item.role === role.value) &&
      (!eventLevel.value || item.earliest + 1 === Number(eventLevel.value)) &&
      (!query || (item.line + " " + item.text).toLocaleLowerCase().includes(query)));
    lineView.replaceChildren(lines.length ? table(["句号", "角色", "文字", "字词数", "估时", "被几句等待"],
      lines.map(row => [row.line, row.role, row.text, row.words, seconds(row.estimate), row.next])) :
      make("p", "没有匹配的台词。"));
  }

  function open(value) {
    model = value;
    stats.replaceChildren(actions(metric("场次总字词", model.total_units),
      metric("顺次估时", seconds(model.serial_seconds)), metric("仅按依赖串起的最长估时", seconds(model.network_seconds))));
    options(role, [["", "全部角色"], ...model.roles.map(row => [row.role, row.role])], role.value);
    options(eventLevel, [["", "全部依赖层"], ...model.groups.map(row => [String(row.number + 1), "第 " + (row.number + 1) + " 层"])]);
    chart.replaceChildren(roleChart(model.roles), table(["角色", "句数", "字词估算", "净估时"],
      model.roles.map(row => [row.role, row.lines, row.words, seconds(row.estimated_seconds)])));
    graphGroups.replaceChildren(table(["依赖层", "同层角色", "台词编号", "数量"], model.groups.map(row => [
      button(String(row.number + 1), () => { eventLevel.value = row.number + 1; paint(); }),
      row.roles.join("、"), row.line_ids.join(" / "), row.count,
    ])));
    paint();
    file.disabled = false;
  }

  function body(useRole) {
    return { rate: rate.valueAsNumber, rest: rest.valueAsNumber, role: useRole ? role.value : "" };
  }

  async function calculate() {
    const ticket = ++sequence;
    run.disabled = true;
    try {
      const result = await api("/api/production/reading/" + encodeURIComponent(scene.value), body(false));
      if (ticket !== sequence || !message.isConnected) return;
      open(result);
      note(message, "已估算" + result.title + "的桌读工作量。");
    } catch (error) { if (ticket === sequence) note(message, error.message, true); }
    finally { run.disabled = false; }
  }

  async function exportEstimate() {
    if (!model) return;
    const token = sequence;
    const path = "/api/production/reading/" + encodeURIComponent(scene.value) + "/sheet";
    try {
      const content = await api(path, body(true), "blob");
      if (token === sequence && dialog.open && message.isConnected) download(content, "practiceturn-reading.html");
    } catch (error) { if (token === sequence) note(message, error.message, true); }
  }
  form.addEventListener("submit", event => { event.preventDefault(); calculate(); });
  form.addEventListener("input", clear);
  role.addEventListener("change", paint);
  eventLevel.addEventListener("change", paint);
  wanted.addEventListener("input", paint);
  calculate();
}

export function debriefRoom(dialog, context) {
  const subset = select([]);
  const reviewer = input("text", "", { maxlength: 55, required: true });
  const title = input("text", "单遍排练复盘", { maxlength: 72, required: true });
  const comments = input("text", "", { maxlength: 200 });
  const message = make("p", null, { role: "status" });
  const summary = make("div");
  const form = make("form");
  const review = make("div");
  const submit = make("button", "下载复盘页", { type: "submit", class: "primary" });
  form.append(actions(label("第几遍", subset), label("复盘人", reviewer), label("复盘标题", title), label("复盘摘要", comments), submit));
  section(dialog, "打印单遍复盘页", "从这个排练的实际交棒生成纸面复盘页，便于现场讨论。");
  dialog.append(message, form, summary, review);
  let takes = [];
  submit.disabled = true;
  if (!context.roomId) {
    note(message, "先开始或重开一个排练，再打印它的复盘页。");
    return;
  }

  function show() {
    const row = takes.find(item => item.number === Number(subset.value));
    if (!row) return;
    summary.replaceChildren(actions(metric("真实交棒", row.entries.length),
      metric("留有可听声音", row.entries.filter(item => item.audio).length)));
    review.replaceChildren(row.entries.length ? table(["顺序", "句号", "来源", "原词或实际提示", "声音"],
      row.entries.map((item, index) => [index + 1, item.line_id,
        item.kind === "partner" ? "对手" : item.source === "manual" ? "演员·手选" : "演员",
        item.hint || item.text, item.audio ? "可回听" : "—"])) : make("p", "这一遍还没有交棒。"));
  }

  async function load() {
    try {
      const current = await api("/api/rooms/" + context.roomId + "/review");
      if (!message.isConnected) return;
      takes = current;
      options(subset, takes.map(row => [String(row.number), "第 " + row.number + " 遍"]));
      submit.disabled = !takes.length;
      show();
    } catch (error) { note(message, error.message, true); }
  }

  subset.addEventListener("change", show);
  form.addEventListener("submit", async event => {
    event.preventDefault();
    if (submit.disabled) return;
    const snapshot = subset.value;
    submit.disabled = true;
    const details = { number: Number(snapshot), reviewer: reviewer.value, title: title.value, note: comments.value };
    try {
      const path = "/api/production/review/" + context.roomId + "/sheet";
      const blob = await api(path, details, "blob");
      if (dialog.open && message.isConnected && subset.value === snapshot) download(blob, "practiceturn-debrief.html");
    } catch (error) { note(message, error.message, true); }
    finally { submit.disabled = false; }
  });
  load();
}
