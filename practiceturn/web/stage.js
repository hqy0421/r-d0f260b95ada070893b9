import { actions, api, button, card, download, input, label, make, metric, note, options, roleList,
  scenes, section, select, table } from "./production.js";

const svgNS = "http://www.w3.org/2000/svg";
const types = ["站位", "上场口", "下场口", "设备"];
const colors = ["#466e58", "#6187a1", "#a66444", "#a5804e"];

function svg(tag, attrs, text) {
  const item = document.createElementNS(svgNS, tag);
  for (const [key, value] of Object.entries(attrs)) item.setAttribute(key, value);
  if (text !== undefined) item.textContent = text;
  return item;
}

function drawStage(value, saved, role, at) {
  const width = value.width;
  const depth = value.depth;
  const drawing = svg("svg", { viewBox: "-1 -.9 " + (width + 2) + " " + (depth + 2), role: "img", "aria-label": "舞台走位图" });
  drawing.append(svg("rect", { x: 0, y: 0, width, height: depth, fill: "#f0eee3", stroke: "#527160", "stroke-width": .055 }));
  for (let x = 0; x <= width; x += 1) {
    drawing.append(svg("line", { x1: x, x2: x, y1: 0, y2: depth, stroke: "#c4d2c6", "stroke-width": .018 }));
  }
  for (let y = 0; y <= depth; y += 1) {
    drawing.append(svg("line", { x1: 0, x2: width, y1: y, y2: y, stroke: "#c4d2c6", "stroke-width": .018 }));
  }
  const known = new Map(value.marks.map(mark => [mark.id, mark]));
  const members = new Map(saved?.roles.map((row, index) => [row.role, colors[index % colors.length]]) ?? []);
  for (const item of saved?.lines ?? []) {
    if (!item.previous || role && item.role !== role) continue;
    const a = known.get(item.previous);
    const b = known.get(item.mark_id);
    if (!a || !b || a.id === b.id) continue;
    drawing.append(svg("line", { x1: a.x, x2: b.x, y1: a.y, y2: b.y, stroke: members.get(item.role),
      "stroke-width": .08, "stroke-dasharray": ".14 .11" }));
  }
  for (const mark of value.marks) {
    const group = svg("g", { class: "stage-map-mark" });
    group.append(svg("circle", { cx: mark.x, cy: mark.y, r: .13, fill: colors[types.indexOf(mark.kind)] }));
    group.append(svg("text", { x: mark.x + .15, y: mark.y - .16, "font-size": .26, fill: "#263e34" }, mark.name));
    group.append(svg("title", {}, mark.name + " · " + mark.kind));
    group.addEventListener("click", event => { event.stopPropagation(); at(mark.x, mark.y, mark); });
    drawing.append(group);
  }
  drawing.append(svg("text", { x: 0, y: depth + .65, "font-size": .32, fill: "#263e34" }, value.audience || "观众侧"));
  drawing.addEventListener("click", event => {
    const coordinates = drawing.createSVGPoint();
    coordinates.x = event.clientX;
    coordinates.y = event.clientY;
    const point = coordinates.matrixTransform(drawing.getScreenCTM().inverse());
    if (point.x >= 0 && point.y >= 0 && point.x <= width && point.y <= depth) at(point.x, point.y);
  });
  return drawing;
}

export function stageRoom(dialog, context) {
  const selection = select(scenes(context.script), context.current);
  const actors = select([]);
  const markName = input("text", "", { maxlength: 42 });
  const kind = select(types.map(title => [title, title]));
  const x = input("number", "0", { min: 0, step: "any" });
  const y = input("number", "0", { min: 0, step: "any" });
  const width = input("number", "9", { min: 1, max: 40, step: "any" });
  const depth = input("number", "6", { min: 1, max: 32, step: "any" });
  const title = input("text", "", { maxlength: 70 });
  const audience = input("text", "", { maxlength: 85 });
  const lines = select([]);
  const marks = select([]);
  const move = input("text", "", { maxlength: 110 });
  const include = input("checkbox", "yes");
  include.checked = true;
  const banner = make("p", null, { role: "status" });
  const map = make("div", null, { class: "stage-map" });
  const marksTable = make("div");
  const movementTable = make("div");
  const top = actions(label("场次", selection), label("角色路线", actors), label("桌读页附前置", include));
  const settings = actions(label("方案", title), label("场宽 m", width), label("纵深 m", depth), label("观众方向", audience));
  const markers = card("舞台地标");
  const steps = card("按台词记走位");
  let model;
  let previous;
  let busy = false;
  let selectedMark;
  let count = 0;
  let changes = 0;
  let version = 0;
  const save = button("保存舞台图", persist, "primary");
  const dropEdit = button("新地标", reset);
  const writeMark = button("登记地标", addMark);
  const print = button("下载走位图", () => report("sheet"));
  const sides = button("下载角色桌读页", () => report("sides"));
  const load = button("重开场次", loadScene);
  top.append(save, load, print, sides);
  markers.append(actions(label("名称", markName), label("类型", kind), label("横向 X m", x), label("纵深 Y m", y),
    writeMark, dropEdit), marksTable);
  steps.append(actions(label("台词", lines), label("到达位置", marks), label("动作备注", move), button("登记走位", addMove)), movementTable);
  section(dialog, "走位图和角色桌读页", "从剧本取实际句号做位置提示，绘制各角色的舞台位置和要携带的桌读页。");
  dialog.append(top, banner, settings, map, markers, steps);

  function current() {
    return context.script.scenes.find(row => row.id === selection.value);
  }

  function identity() {
    return "/api/production/stage/" + encodeURIComponent(selection.value);
  }

  function dirty() {
    changes++;
    print.disabled = true;
    save.disabled = busy || !model;
    note(banner, "走位草稿已变化。保存后可查看路线和下载走位图。");
  }

  function reset() {
    selectedMark = null;
    markName.value = "";
  }

  function setMark(xx, yy, mark) {
    selectedMark = mark?.id ?? null;
    x.value = Number(xx.toFixed(2));
    y.value = Number(yy.toFixed(2));
    markName.value = mark?.name ?? "";
    if (mark) kind.value = mark.kind;
  }

  function snapshot() {
    return { ...model, width: width.valueAsNumber, depth: depth.valueAsNumber, name: title.value.trim(),
      audience: audience.value.trim() };
  }

  function repaint() {
    if (!model) return;
    const trial = snapshot();
    if (trial.width > 0 && trial.depth > 0 && trial.width <= 40 && trial.depth <= 32) {
      const live = changes === version ? previous : null;
      map.replaceChildren(drawStage(trial, live, actors.value, setMark));
    }
    options(marks, model.marks.map(mark => [mark.id, mark.name]), marks.value);
    marksTable.replaceChildren(table(["名称", "类型", "X m", "Y m", "调整"], model.marks.map(row => [
      button(row.name, () => setMark(row.x, row.y, row)), row.kind, row.x, row.y,
      button("移除", () => {
        if (model.cues.some(cue => cue.mark === row.id)) return note(banner, "先移除使用这处地标的走位。", true);
        model.marks = model.marks.filter(mark => mark.id !== row.id);
        dirty();
        repaint();
      }),
    ])));
    const assigned = previous?.lines ?? [];
    movementTable.replaceChildren(table(["台词", "地标", "动作", "已保存移动 m", "控制"], model.cues.map(row => [
      row.line, model.marks.find(mark => mark.id === row.mark)?.name, row.movement,
      changes === version ? assigned.find(entry => entry.line === row.line)?.distance : "待保存",
      actions(button("编辑", () => { lines.value = row.line; marks.value = row.mark; move.value = row.movement; }),
        button("移除", () => {
          model.cues = model.cues.filter(cue => cue.line !== row.line);
          dirty();
          repaint();
        })),
    ])));
    if (assigned.length && changes === version) {
      map.append(actions(...previous.roles.filter(row => !actors.value || actors.value === row.role)
        .map(row => metric(row.role + " 估算移动", row.distance + " m"))));
    }
  }

  function addMark() {
    if (!model || busy) return;
    const value = snapshot();
    if (!markName.value.trim() || !Number.isFinite(x.valueAsNumber) || !Number.isFinite(y.valueAsNumber) ||
        x.valueAsNumber < 0 || y.valueAsNumber < 0 || x.valueAsNumber > value.width || y.valueAsNumber > value.depth) {
      return note(banner, "填写地标名称并把点放在舞台内。", true);
    }
    if (!selectedMark && model.marks.length === 24) return note(banner, "本场最多 24 个地标。", true);
    const mark = { id: selectedMark ?? "mark-" + crypto.randomUUID().slice(0, 12), name: markName.value,
      x: x.valueAsNumber, y: y.valueAsNumber, kind: kind.value };
    model.marks = [...model.marks.filter(row => row.id !== mark.id), mark];
    setMark(mark.x, mark.y, mark);
    dirty();
    repaint();
  }

  function addMove() {
    if (!model || busy || !lines.value || !marks.value) return note(banner, "先选台词与现有地标。", true);
    model.cues = [...model.cues.filter(row => row.line !== lines.value), { line: lines.value, mark: marks.value, movement: move.value }];
    dirty();
    repaint();
  }

  async function report(type) {
    if (!model) return;
    if (type === "sides" && !actors.value) return note(banner, "先选要下载桌读页的角色。", true);
    const route = identity() + "/" + type + "?" + new URLSearchParams({ role: actors.value, before: include.checked ? "yes" : "" });
    try {
      const blob = await api(route, undefined, "blob");
      if (dialog.open && banner.isConnected) download(blob, "practiceturn-" + type + ".html");
    } catch (error) { note(banner, error.message, true); }
  }

  function open(result) {
    model = result.blocking;
    previous = result;
    changes = version = result.revision;
    title.value = model.name;
    width.value = model.width;
    depth.value = model.depth;
    audience.value = model.audience;
    repaint();
    print.disabled = save.disabled = false;
  }

  async function loadScene() {
    const selected = current();
    if (model && changes !== version && !window.confirm("切换将放弃未保存的走位。继续吗？")) {
      selection.value = model.scene;
      return;
    }
    const token = ++count;
    busy = true;
    options(actors, [["", "看全部"], ...roleList(selected).map(role => [role, role])]);
    options(lines, selected.lines.map(row => [row.id, row.role + " · " + row.text]));
    try {
      const report = await api(identity());
      if (token !== count || !banner.isConnected) return;
      open(report);
      model.scene = selected.id;
      reset();
      note(banner, "已打开" + selected.title + "的走位。");
    } catch (error) { if (token === count) note(banner, error.message, true); }
    finally { if (token === count) busy = false; }
  }

  async function persist() {
    if (!model || busy) return;
    busy = true;
    save.disabled = true;
    const token = ++count;
    const { scene, ...data } = snapshot();
    try {
      const report = await api(identity(), { revision: version, data });
      if (token !== count || !banner.isConnected) return;
      open(report);
      model.scene = scene;
      note(banner, "已保存场次走位。");
    } catch (error) { if (token === count) note(banner, error.message, true); }
    finally {
      if (token === count) {
        busy = false;
        save.disabled = false;
      }
    }
  }

  selection.addEventListener("change", loadScene);
  actors.addEventListener("change", repaint);
  for (const item of [title, audience, width, depth]) {
    item.addEventListener("input", () => { if (model && !busy) { dirty(); repaint(); } });
  }
  save.disabled = print.disabled = true;
  loadScene();
}
