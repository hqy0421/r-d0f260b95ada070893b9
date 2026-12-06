import { actions, api, button, card, download, input, label, make, metric, note, options, section, select, table, today } from "./production.js";

export function propRoom(dialog) {
  const state = { data: null, busy: false, reading: 0, selected: null };
  const props = card("道具与柜位");
  const loans = card("实际领用");
  const info = make("p", null, { role: "status" });
  const rows = make("div");
  const tableLoans = make("div");
  const balances = make("div");
  const search = input("search", "", { maxlength: 60, placeholder: "名称、柜位或编号" });
  const on = input("date", today(), { required: true });
  const filter = select([["all", "全部"], ["out", "仍有人持有"], ["late", "逾期"]]);
  const title = input("text", "", { required: true, maxlength: 65 });
  const code = input("text", "", { required: true, pattern: String.raw`[a-z][a-z0-9\-]{0,24}`, maxlength: 25 });
  const shelf = input("text", "", { required: true, maxlength: 42 });
  const quantity = input("number", 1, { min: 1, max: 120, step: 1, required: true });
  const detail = input("text", "", { maxlength: 125 });
  const object = select([]);
  const person = input("text", "", { required: true, maxlength: 65 });
  const issue = input("date", today(), { required: true });
  const due = input("date", today(), { required: true });
  const units = input("number", 1, { min: 1, max: 120, step: 1, required: true });
  const list = make("form");
  const sign = make("form");
  const register = make("button", "登记道具", { type: "submit", class: "primary" });
  const take = make("button", "登记领取", { type: "submit", class: "primary" });
  list.append(actions(label("编号", code), label("道具名", title), label("柜位", shelf), label("总数量", quantity),
    label("备注", detail), register, button("新建道具", reset)));
  sign.append(actions(label("领用道具", object), label("领取人", person), label("领取日期", issue), label("预计归还", due),
    label("领用件数", units), take));
  props.append(actions(label("过滤", search)), balances, rows, list);
  loans.append(sign, actions(label("核对日", on), label("显示", filter)), tableLoans);
  section(dialog, "道具出入册", "记录场务借出的实际道具、余量、归还及逾期情况。");
  dialog.append(actions(button("重新读取", load), button("下载道具核对单", sheet)), info, props, loans);

  function route(extra = "") {
    return "/api/production/props" + extra + "?" + new URLSearchParams({ day: on.value });
  }

  function reset() {
    state.selected = null;
    code.value = title.value = shelf.value = detail.value = "";
    quantity.value = 1;
    code.readOnly = false;
    register.textContent = "登记道具";
  }

  function open(item) {
    state.selected = item.id;
    code.value = item.id;
    code.readOnly = true;
    title.value = item.name;
    shelf.value = item.shelf;
    quantity.value = item.quantity;
    detail.value = item.note;
    register.textContent = "更新道具";
    list.scrollIntoView({ block: "nearest" });
  }

  function loanRow(row) {
    const count = row.count - row.returned;
    const form = make("form", null, { class: "production-inline" });
    const amount = input("number", 1, { min: 1, max: count, step: 1, required: true, "aria-label": row.name + " 归还件数" });
    form.append(amount, make("button", "归还", { type: "submit" }));
    form.addEventListener("submit", event => {
      event.preventDefault();
      change("return", { id: row.id, count: amount.valueAsNumber }, "已登记归还。");
    });
    return [row.name, row.person, row.on, row.due, count, row.late ? "逾期" : row.ongoing ? "持有" : "已还", count ? form : "—"];
  }

  function render() {
    if (!state.data) return;
    const items = state.data.props;
    const query = search.value.trim().toLocaleLowerCase();
    const filtered = items.filter(row => !query ||
      [row.name, row.shelf, row.id].join(" ").toLocaleLowerCase().includes(query));
    options(object, items.filter(item => item.available > 0).map(row => [row.id, row.name + "（余 " + row.available + "）"]), object.value);
    take.disabled = object.disabled;
    balances.replaceChildren(actions(metric("登记类型", items.length),
      metric("可借总件数", items.reduce((sum, row) => sum + row.available, 0)),
      metric("未归还总件数", items.reduce((sum, row) => sum + row.out, 0))));
    rows.replaceChildren(filtered.length ? table(["道具", "柜位", "库存", "可借", "已借", "备注"], filtered.map(item => [
      button(item.name, () => open(item)), item.shelf, item.quantity, item.available, item.out, item.note || "—",
    ])) : make("p", "没有匹配的道具。"));
    const wanted = state.data.loans.filter(row => filter.value === "all" || filter.value === "out" && row.ongoing ||
      filter.value === "late" && row.late);
    tableLoans.replaceChildren(wanted.length ? table(["道具", "领取人", "领取", "预计还", "未归还", "状态", "操作"],
      wanted.map(loanRow)) : make("p", "没有符合筛选的领取记录。"));
  }

  async function load() {
    const stamp = ++state.reading;
    try {
      const result = await api(route());
      if (stamp !== state.reading || !info.isConnected) return;
      state.data = result;
      render();
    } catch (error) { if (stamp === state.reading) note(info, error.message, true); }
  }

  async function change(task, data, message) {
    if (state.busy || !state.data) return;
    state.busy = true;
    state.reading++;
    try {
      const result = await api(route("/" + task), { revision: state.data.revision, data });
      if (!info.isConnected) return;
      state.data = result;
      if (task === "add") reset();
      render();
      note(info, message);
    } catch (error) {
      note(info, error.message, true);
      if (error.status === 409) await load();
    } finally { state.busy = false; }
  }

  async function sheet() {
    try {
      const blob = await api(route("/sheet"), undefined, "blob");
      if (info.isConnected && dialog.open) download(blob, "practiceturn-props.html");
    } catch (error) { note(info, error.message, true); }
  }

  list.addEventListener("submit", event => {
    event.preventDefault();
    change(state.selected ? "revise" : "add", { id: code.value, name: title.value, shelf: shelf.value,
      quantity: quantity.valueAsNumber, note: detail.value }, "已保存道具资料。");
  });
  sign.addEventListener("submit", event => {
    event.preventDefault();
    change("loan", { prop: object.value, person: person.value, on: issue.value, due: due.value, count: units.valueAsNumber }, "已登记领取。");
  });
  on.addEventListener("change", load);
  for (const control of [search, filter]) control.addEventListener("input", render);
  load();
}
