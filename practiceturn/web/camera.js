import { actions, api, button, card, download, input, label, make, metric, note, options, scenes,
  section, select, table } from "./production.js";

const svgNS = "http://www.w3.org/2000/svg";

function svg(key, attrs, text) {
  const item = document.createElementNS(svgNS, key);
  for (const [name, value] of Object.entries(attrs)) item.setAttribute(name, value);
  if (text !== undefined) item.textContent = text;
  return item;
}

function preview(plan, choose) {
  const [width, depth] = plan.floor;
  const [left, top, viewWidth, viewHeight] = plan.bounds;
  const root = svg("svg", { viewBox: [left, top, viewWidth, viewHeight].join(" "), "aria-label": "排练试拍机位覆盖图", role: "img" });
  const graph = svg("rect", { x: 0, y: 0, width, height: depth, fill: "#f1eedf", stroke: "#678675", "stroke-width": ".09" });
  const visible = svg("polygon", { points: plan.cover.map(row => row.join(",")).join(" "), fill: "#90b9a76a", stroke: "#52796a",
    "stroke-width": ".055" });
  const camera = svg("circle", { cx: plan.camera.x, cy: plan.camera.y, r: ".18", fill: "#84543d" });
  root.append(graph, visible, camera,
    svg("text", { x: plan.camera.x + .22, y: plan.camera.y - .09, "font-size": ".29", fill: "#593d30" }, plan.camera.name));
  for (const point of plan.marks) {
    const color = point.result === "可入镜" ? "#427c60" : "#a5644b";
    const part = svg("g", { class: "stage-map-mark" });
    part.append(svg("circle", { cx: point.x, cy: point.y, r: ".15", fill: color }),
      svg("text", { x: point.x + .14, y: point.y - .14, "font-size": ".29", fill: color }, point.mark),
      svg("title", {}, point.mark + " · " + point.result));
    part.addEventListener("click", () => choose?.(point));
    root.append(part);
  }
  return root;
}

export function cameraRoom(dialog, context) {
  const scene = select(scenes(context.script), context.current);
  const title = input("text", "固定试拍机位", { required: true, maxlength: 55 });
  const x = input("number", 4.5, { step: ".1", required: true });
  const y = input("number", 7, { step: ".1", required: true });
  const degree = input("number", -90, { min: -360, max: 360, step: 1, required: true });
  const span = input("number", 55, { min: 10, max: 145, step: 1, required: true });
  const far = input("number", 9, { min: 1, max: 60, step: ".1", required: true });
  const near = input("number", 1, { min: 0, max: 60, step: ".1", required: true });
  const view = make("form");
  const message = make("p", null, { role: "status" });
  const figure = make("div", null, { class: "stage-map" });
  const reads = make("div");
  const info = make("div");
  const roles = card("已有走位中各角色的入镜情况");
  const which = select([["all", "全部地标"], ["out", "不在取景区"], ["in", "可以取景"]]);
  const estimated = make("button", "检查机位", { type: "submit", class: "primary" });
  const save = button("下载取景草图 SVG", () => {
    if (!model) return;
    const data = new XMLSerializer().serializeToString(preview(model));
    download(new Blob([data], { type: "image/svg+xml" }), "practiceturn-camera.svg");
  });
  const handoff = button("下载可打印的试拍交接单", async () => {
    if (!model) return;
    const requested = model;
    const endpoint = "/api/production/stage/" + encodeURIComponent(scene.value) + "/camera-sheet";
    handoff.disabled = true;
    try {
      const response = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ revision: requested.revision, camera: requested.camera }),
      });
      if (!response.ok) {
        const problem = await response.json();
        throw new Error(problem.error || "试拍交接单制作失败。");
      }
      const report = await response.blob();
      if (model !== requested || !message.isConnected) return;
      download(report, "practiceturn-camera-handoff.html");
      note(message, "试拍交接单可以打印给机位操作员。");
    } catch (error) {
      if (model === requested) note(message, error.message, true);
    } finally {
      if (model === requested) handoff.disabled = false;
    }
  });
  view.append(actions(label("场次", scene), label("机位名称", title), label("横向 X m", x), label("纵深 Y m", y),
    label("机位指向角", degree), label("取景角", span), label("近端 m", near), label("远端 m", far), estimated, save, handoff));
  section(dialog, "排练试拍机位", "在已经保存的舞台图上检查平面取景，有便于判断的镜头范围和落点清单。");
  dialog.append(view, message, figure, info, actions(label("筛选地标", which)), reads, roles);
  let model;
  let ticket = 0;
  save.disabled = true;
  handoff.disabled = true;

  function markers() {
    if (!model) return;
    const points = model.marks.filter(row => which.value === "all" || (row.result === "可入镜") === (which.value === "in"));
    reads.replaceChildren(points.length ? table(["地标", "类型", "距机位 m", "偏离机位角", "取景判断"], points.map(row => [
      row.mark, row.kind, row.distance, row.bearing, row.result,
    ])) : make("p", "没有符合条件的舞台地标。"));
  }

  function show(value) {
    model = value;
    figure.replaceChildren(preview(value, point => note(message, point.mark + "，距机位 " + point.distance + " m · " + point.result)));
    info.replaceChildren(actions(metric("已有地标", value.marks.length), metric("可入镜", value.marks.filter(row => row.result === "可入镜").length)));
    roles.replaceChildren(make("h3", "走位入镜分析"), table(["角色", "入镜 / 总走位", "漏掉的真实台词位置"],
      value.roles.map(row => [row.role, row.visible + " / " + row.count,
        row.misses.map(item => item.cue + " · " + item.spot + " · " + item.reason).join("；") || "—"])));
    markers();
    save.disabled = false;
    handoff.disabled = false;
  }

  async function build() {
    const now = ++ticket;
    estimated.disabled = true;
    try {
      const plan = await api("/api/production/stage/" + encodeURIComponent(scene.value) + "/camera", {
        name: title.value, x: x.valueAsNumber, y: y.valueAsNumber, heading: degree.valueAsNumber,
        span: span.valueAsNumber, near: near.valueAsNumber, reach: far.valueAsNumber,
      });
      if (now !== ticket || !message.isConnected) return;
      show(plan);
      note(message, "机位检查完成。");
    } catch (error) { if (now === ticket) note(message, error.message, true); }
    finally { estimated.disabled = false; }
  }
  which.addEventListener("change", markers);
  view.addEventListener("input", () => {
    ticket++;
    model = null;
    save.disabled = true;
    handoff.disabled = true;
    note(message, "机位已改动，重新检查后可下载。");
  });
  function validateDistance() {
    const maximum = far.valueAsNumber;
    const minimum = near.valueAsNumber;
    const invalid = Number.isFinite(maximum) && Number.isFinite(minimum) && minimum >= maximum;
    near.setCustomValidity(invalid ? "近端必须小于远端。" : "");
    return !invalid;
  }
  [near, far].forEach(field => field.addEventListener("input", validateDistance));
  view.addEventListener("submit", event => {
    event.preventDefault();
    if (validateDistance()) build();
    else near.reportValidity();
  });
}
