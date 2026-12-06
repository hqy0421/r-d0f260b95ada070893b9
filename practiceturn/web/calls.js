import { actions, api, button, download, input, label, make, metric, note, section, select, roleList,
  scenes, table, today, displayedMinutes } from "./production.js";

export function callRoom(dialog, context) {
  const remark = make("p", null, { role: "status" });
  const area = make("div");
  const entries = make("div");
  const people = make("fieldset", null, { class: "production-picks" });
  const form = make("form");
  const oneDay = input("date", "");
  const performer = select([["", "全部演员"], ...[...new Set(Object.values(context.script.roles))].sort().map(id => [id, id])]);
  const date = input("date", today(), { required: true });
  const scene = select(scenes(context.script), context.current);
  const start = input("time", "19:00", { required: true });
  const length = input("number", 30, { min: 5, max: 480, step: 1, required: true });
  const site = input("text", "", { maxlength: 55, required: true });
  const focus = input("text", "", { maxlength: 140 });
  const ready = make("button", "登记排练", { type: "submit", class: "primary" });
  const controls = actions(label("按日期查", oneDay), label("按演员查", performer),
    button("新建安排", fresh), button("重新读取", load), button("下载该日期集合单", sheet),
    button("下载本地日历", calendarFile));
  form.append(actions(label("场次", scene), label("排练日", date), label("开始时间", start),
    label("时长分钟", length), label("地点", site), label("本次要练", focus), ready), people);
  section(dialog, "排练集合单", "安排演员和场地的集合时间。同一演员或场地在同一时段只能有一个安排。");
  dialog.append(controls, remark, area, entries, form);
  let record;
  let active;
  let ticking = false;
  let turn = 0;
  let actors = [];

  function options(picked) {
    const found = context.script.scenes.find(row => row.id === scene.value);
    actors = roleList(found).map(role => {
      const check = input("checkbox", role);
      check.checked = !picked || picked.includes(role);
      return { check, role };
    });
    people.replaceChildren(make("legend", "到场的角色"), ...actors.map(({ role, check }) => label(
      role + " · " + context.script.roles[role], check)));
  }

  function show() {
    if (!record) return;
    const current = record.entries.filter(row => (!oneDay.value || row.on === oneDay.value) &&
      (!performer.value || row.cast.includes(performer.value)));
    const planned = current.reduce((sum, row) => sum + row.length, 0);
    area.replaceChildren(actions(metric("显示安排", current.length), metric("计划分钟", planned),
      metric("场地", new Set(current.map(row => row.place)).size)));
    entries.replaceChildren(current.length ? table(["日期", "集合时段", "场次", "地点", "到场演员", "本次要练", "操作"],
      current.map(row => [row.on, displayedMinutes(row.start) + "–" + displayedMinutes(row.end), row.scene_name,
        row.place, row.cast.join("、"), row.focus || "—",
        actions(button("调整", () => edit(row)), button("移除", () => {
          if (window.confirm("从集合单中移除这场安排？")) alter("remove", { id: row.id }, "已移除安排。");
        }))])) : make("p", "没有符合筛选的集合安排。"));
  }

  function fresh() {
    active = null;
    ready.textContent = "登记排练";
    date.value = oneDay.value || today();
    start.value = "19:00";
    length.value = 30;
    site.value = focus.value = "";
    options();
  }

  function edit(row) {
    active = row.id;
    ready.textContent = "保存调整";
    scene.value = row.scene;
    date.value = row.on;
    start.value = displayedMinutes(row.start);
    length.value = row.length;
    site.value = row.place;
    focus.value = row.focus;
    options(row.roles);
  }

  async function load() {
    const stamp = ++turn;
    try {
      const result = await api("/api/production/calls");
      if (stamp !== turn || !remark.isConnected) return;
      record = result;
      show();
    } catch (error) { if (stamp === turn) note(remark, error.message, true); }
  }

  async function alter(operation, data, message) {
    if (!record || ticking) return;
    ticking = true;
    ready.disabled = true;
    turn++;
    try {
      const changed = await api("/api/production/calls/" + operation, { revision: record.revision, data });
      if (!remark.isConnected) return;
      record = changed;
      show();
      if (operation === "remove" && active === data.id || operation === "new") fresh();
      note(remark, message);
    } catch (error) {
      note(remark, error.message, true);
      if (error.status === 409) await load();
    } finally {
      ticking = false;
      ready.disabled = false;
    }
  }

  async function sheet() {
    try {
      const blob = await api("/api/production/calls/sheet?" + new URLSearchParams({ day: oneDay.value }), undefined, "blob");
      if (dialog.open && remark.isConnected) download(blob, "practiceturn-calls.html");
    } catch (error) { note(remark, error.message, true); }
  }

  async function calendarFile() {
    try {
      const path = "/api/production/calls/calendar?" + new URLSearchParams({ day: oneDay.value });
      const blob = await api(path, undefined, "blob");
      if (dialog.open && remark.isConnected) download(blob, "practiceturn-calls.ics");
    } catch (error) { note(remark, error.message, true); }
  }

  scene.addEventListener("change", () => options());
  performer.addEventListener("change", show);
  oneDay.addEventListener("change", show);
  form.addEventListener("submit", event => {
    event.preventDefault();
    const [hr, min] = start.value.split(":").map(Number);
    const data = { scene: scene.value, on: date.value, start: hr * 60 + min, length: length.valueAsNumber,
      place: site.value, focus: focus.value, roles: actors.filter(item => item.check.checked).map(item => item.role) };
    if (active) data.id = active;
    alter(active ? "edit" : "new", data, "已保存集合安排。");
  });
  fresh();
  load();
}
