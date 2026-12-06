import { stageRoom } from "./stage.js";
import { propRoom } from "./props.js";
import { callRoom } from "./calls.js";
import { debriefRoom, readingRoom } from "./reading.js";
import { loadInRoom } from "./loadin.js";
import { cameraRoom } from "./camera.js";

export function make(tag, text = null, attrs = {}) {
  const node = document.createElement(tag);
  if (text !== null) node.textContent = text;
  for (const [key, value] of Object.entries(attrs)) node.setAttribute(key, value);
  return node;
}

export function button(text, action, kind = "") {
  const node = make("button", text, { type: "button", class: kind });
  node.addEventListener("click", action);
  return node;
}

export function actions(...nodes) {
  const zone = make("div", null, { class: "production-actions" });
  zone.append(...nodes);
  return zone;
}

export function input(type, value = "", attrs = {}) {
  const node = make("input", null, { type, ...attrs });
  node.value = value;
  return node;
}

export function label(text, form) {
  const row = make("label", text);
  row.append(form);
  return row;
}

export function options(select, list, selected) {
  select.replaceChildren(...list.map(([value, title]) => new Option(title, value, false, value === selected)));
  select.disabled = !list.length;
}

export function select(items, value) {
  const node = make("select");
  options(node, items, value);
  return node;
}

export function section(dialog, title, explanation) {
  const header = make("header", null, { class: "production-head" });
  const space = make("div");
  space.append(make("h2", title), make("p", explanation));
  header.append(space, button("关闭", () => dialog.close()));
  dialog.setAttribute("aria-label", title);
  dialog.replaceChildren(header);
}

export function note(node, text, alert = false) {
  node.textContent = text;
  node.dataset.warn = String(alert);
}

export function table(headers, data) {
  const outer = make("div", null, { class: "production-table" });
  const grid = make("table");
  const heading = grid.createTHead().insertRow();
  for (const name of headers) heading.append(make("th", name, { scope: "col" }));
  const body = grid.createTBody();
  for (const row of data) {
    const line = body.insertRow();
    for (const value of row) {
      const td = line.insertCell();
      if (value instanceof Node) td.append(value);
      else td.textContent = value ?? "—";
    }
  }
  outer.append(grid);
  return outer;
}

export function card(title = "") {
  const area = make("section", null, { class: "production-card" });
  if (title) area.append(make("h3", title));
  return area;
}

export function metric(name, value) {
  const item = make("div", null, { class: "production-value" });
  item.append(make("span", name), make("strong", value));
  return item;
}

export async function api(path, payload, type = "json") {
  const request = payload === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  };
  const response = await fetch(path, request);
  if (!response.ok) {
    const issue = await response.json().catch(() => ({}));
    const error = new Error(issue.error ?? "请求失败 " + response.status);
    error.status = response.status;
    throw error;
  }
  return response[type]();
}

export function download(blob, name) {
  const address = URL.createObjectURL(blob);
  const link = make("a", null, { href: address, download: name });
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(address), 1_250);
}

export function today() {
  const now = new Date();
  return new Date(now.valueOf() - now.getTimezoneOffset() * 60_000).toISOString().slice(0, 10);
}

export function scenes(script) {
  return script.scenes.map(scene => [scene.id, scene.title]);
}

export function roleList(scene) {
  return [...new Set(scene.lines.map(line => line.role))];
}

export function displayedMinutes(minutes) {
  return String(Math.floor(minutes / 60)).padStart(2, "0") + ":" + String(minutes % 60).padStart(2, "0");
}

export function setupProduction(read) {
  const host = document.getElementById("production");
  const pages = { stage: stageRoom, calls: callRoom, props: propRoom, reading: readingRoom,
    debrief: debriefRoom, loadin: loadInRoom, camera: cameraRoom };
  for (const choice of document.querySelectorAll("[data-production]")) {
    choice.addEventListener("click", () => {
      const target = read();
      if (!target.script) return;
      pages[choice.dataset.production](host, target);
      host.showModal();
    });
  }
}
