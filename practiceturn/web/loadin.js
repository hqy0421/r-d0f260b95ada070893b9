import { actions, api, button, card, download, input, label, make, metric, note, options, scenes, section,
  select, table } from "./production.js";

const checklist = ["通道畅通", "桌面清空", "值班签收", "站位贴已放", "电源已点检", "离场复位"];

export function loadInRoom(dialog, context) {
  const scene = select(scenes(context.script), context.current);
  const title = input("text", "", { required: true, maxlength: 73 });
  const lead = input("text", "", { maxlength: 58 });
  const memo = input("text", "", { maxlength: 200 });
  const prop = select([]);
  const units = input("number", 1, { min: 1, max: 120, step: 1, required: true });
  const place = input("text", "", { maxlength: 60, required: true });
  const packing = input("text", "", { maxlength: 55 });
  const mark = select([]);
  const task = select(checklist.map(name => [name, name]));
  const where = input("text", "", { maxlength: 55, required: true });
  const owner = input("text", "", { maxlength: 60 });
  const signed = input("checkbox", "yes");
  const message = make("p", null, { role: "status" });
  const counts = make("div");
  const supply = card("现场需带道具");
  const duties = card("进场核对");
  const list = make("div");
  const steps = make("div");
  const addProp = make("form");
  const addCheck = make("form");
  const save = button("保存进场清单", commit, "primary");
  const print = button("打印进场清单", exportSheet);
  const reload = button("重读", load);
  const top = actions(label("场次", scene), save, reload, print);
  const base = actions(label("进场清单名", title), label("领班", lead), label("额外事项", memo));
  addProp.append(actions(label("道具", prop), label("需求件数", units), label("放在何处", place), label("分箱或打包人", packing),
    make("button", "加入需求", { type: "submit" })), actions(label("现有舞台地标", mark), button("采用地标代号", () => {
    if (mark.value) place.value = mark.value;
  })));
  addCheck.append(actions(label("检查内容", task), label("核对位置", where), label("负责人员", owner), label("已检查", signed),
    make("button", "登记检查", { type: "submit" })));
  supply.append(addProp, list);
  duties.append(addCheck, steps);
  section(dialog, "进场清单", "把舞台位置、库存数量和进场检查汇总到当前场次。");
  dialog.append(top, message, base, counts, supply, duties);
  let data;
  let report;
  let revision;
  let changes = false;
  let waiting = false;
  let token = 0;
  let focused;
  let viewing;

  function dirty() {
    changes = true;
    print.disabled = true;
    save.disabled = waiting;
    note(message, "进场草稿已改动。保存时重新核对库存和地标。");
    paint();
  }

  function paint() {
    if (!data) return;
    const metrics = report?.summary;
    counts.replaceChildren(actions(metric("道具类型", data.picks.length), metric("所需件数",
      data.picks.reduce((sum, row) => sum + row.count, 0)),
    metric("当前缺件", !changes && metrics ? metrics.missing : "待保存"),
    metric("已检查 / 检查项", data.checks.filter(item => item.completed).length + " / " + data.checks.length)));
    list.replaceChildren(table(["道具", "柜位", "需备", "差额", "用在", "包装", "操作"], data.picks.map(row => {
      const current = !changes ? report.demand.find(value => value.prop === row.prop) : null;
      const name = report.inventory.find(value => value.id === row.prop)?.name ?? row.prop;
      return [name, current?.shelf ?? "—", row.count, current?.missing ?? "—", row.station, row.pack || "—", actions(
        button("编辑", () => { prop.value = row.prop; units.value = row.count; place.value = row.station; packing.value = row.pack; }),
        button("移出", () => { data.picks = data.picks.filter(item => item.prop !== row.prop); dirty(); }),
      )];
    })));
    steps.replaceChildren(table(["检查", "位置", "经手人", "状态", "操作"], data.checks.map(row => [row.check, row.location,
      row.owner || "—", row.completed ? "已核" : "待核", actions(button("编辑", () => editCheck(row)),
        button("移出", () => { data.checks = data.checks.filter(item => item.id !== row.id); dirty(); }))])));
  }

  function editCheck(row) {
    focused = row.id;
    task.value = row.check;
    where.value = row.location;
    owner.value = row.owner;
    signed.checked = row.completed;
  }

  function route() {
    return "/api/production/loadin/" + encodeURIComponent(scene.value);
  }

  function adopt(current) {
    report = current;
    data = structuredClone(current.plan);
    revision = current.revision;
    changes = false;
    title.value = data.name;
    lead.value = data.lead;
    memo.value = data.note;
    options(prop, current.inventory.map(item => [item.id, item.name]), prop.value);
    options(mark, current.marks.map(item => [item.id, item.name]), mark.value);
    paint();
    print.disabled = save.disabled = false;
  }

  async function load() {
    if (changes && !window.confirm("未保存的进场清单会丢失。继续吗？")) {
      scene.value = viewing;
      return;
    }
    const id = ++token;
    waiting = true;
    const chosenScene = scene.value;
    try {
      const current = await api(route());
      if (id !== token || !message.isConnected) return;
      viewing = chosenScene;
      adopt(current);
      focused = null;
      note(message, "已打开本场准备。");
    } catch (error) { if (id === token) note(message, error.message, true); }
    finally { if (id === token) waiting = false; }
  }

  async function commit() {
    if (!data || waiting) return;
    const id = ++token;
    waiting = true;
    save.disabled = true;
    try {
      const replacement = { ...data, name: title.value, lead: lead.value, note: memo.value };
      const current = await api(route(), { revision, data: replacement });
      if (id !== token || !message.isConnected) return;
      adopt(current);
      note(message, "已保存进场清单。");
    } catch (error) { if (id === token) note(message, error.message, true); }
    finally { if (id === token) { waiting = false; save.disabled = false; } }
  }

  async function exportSheet() {
    if (!data || changes) return;
    try {
      const file = await api(route() + "/sheet", undefined, "blob");
      if (dialog.open && message.isConnected) download(file, "practiceturn-loadin.html");
    } catch (error) { note(message, error.message, true); }
  }

  for (const value of [title, lead, memo]) value.addEventListener("input", () => { if (data && !waiting) dirty(); });
  scene.addEventListener("change", load);
  addProp.addEventListener("submit", event => {
    event.preventDefault();
    if (!data || waiting || !prop.value) return note(message, "先去道具册登记至少一种道具。", true);
    const item = { prop: prop.value, count: units.valueAsNumber, station: place.value.trim(), pack: packing.value.trim() };
    data.picks = [...data.picks.filter(row => row.prop !== item.prop), item];
    dirty();
  });
  addCheck.addEventListener("submit", event => {
    event.preventDefault();
    if (!data || waiting) return;
    if (signed.checked && !owner.value.trim()) return note(message, "填入实际检查人。", true);
    const item = { id: focused ?? "check-" + crypto.randomUUID().slice(0, 14), check: task.value,
      location: where.value, owner: owner.value, completed: signed.checked };
    data.checks = [...data.checks.filter(row => row.id !== item.id), item];
    focused = null;
    where.value = owner.value = "";
    signed.checked = false;
    dirty();
  });
  print.disabled = save.disabled = true;
  load();
}
