"""A local prop inventory and sign-out ledger for rehearsal preparation."""

from dataclasses import asdict, dataclass
from datetime import date
from uuid import uuid4

from practiceturn.scriptbook.blocking import fields, items, key, label, number


@dataclass(frozen=True)
class Prop:
    id: str
    name: str
    shelf: str
    quantity: int
    note: str


@dataclass(frozen=True)
class Loan:
    id: str
    prop: str
    person: str
    on: str
    due: str
    count: int
    returned: int


def whole(value, minimum, maximum, name):
    if type(value) is not int:
        raise ValueError(name + "必须是整数。")
    return number(value, minimum, maximum, name)


def calendar(value, name):
    stamp = label(value, 10, name)
    if date.fromisoformat(stamp).isoformat() != stamp:
        raise ValueError(name + "需为 YYYY-MM-DD。")
    return stamp


def prop_from(row):
    fields(row, ("id", "name", "shelf", "quantity", "note"), "道具记录")
    return Prop(key(row["id"], "道具编号"), label(row["name"], 65, "道具名称"), label(row["shelf"], 42, "储物位置"),
                whole(row["quantity"], 1, 120, "库存"), label(row["note"], 125, "备注", optional=True))


def loan_from(row):
    fields(row, ("id", "prop", "person", "on", "due", "count", "returned"), "借用登记")
    identity = label(row["id"], 36, "借用登记号")
    if len(identity) != 32 or any(char not in "0123456789abcdef" for char in identity):
        raise ValueError("借用登记号无效。")
    start, stop = calendar(row["on"], "领取日期"), calendar(row["due"], "约定日期")
    if start > stop:
        raise ValueError("约定归还不得早于领取日。")
    count = whole(row["count"], 1, 120, "领取件数")
    return Loan(identity, key(row["prop"], "道具编号"), label(row["person"], 65, "领取人"), start, stop,
                count, whole(row["returned"], 0, count, "归还件数"))


def parse_ledger(raw):
    fields(raw, ("props", "loans"), "道具册")
    props = {}
    for item in items(raw["props"], 80, "道具记录"):
        value = prop_from(item)
        if value.id in props:
            raise ValueError("道具编号重复。")
        props[value.id] = value
    loans = {}
    balances = {identity: prop.quantity for identity, prop in props.items()}
    for item in items(raw["loans"], 300, "领取记录"):
        value = loan_from(item)
        if value.id in loans or value.prop not in props:
            raise ValueError("领取登记重复或关联到未知道具。")
        balances[value.prop] -= value.count - value.returned
        if balances[value.prop] < 0:
            raise ValueError(props[value.prop].name + " 的实际持有件数不足。")
        loans[value.id] = value
    return props, loans, balances


def ledger_report(props, loans, balances, today):
    catalog = [
        {**asdict(item), "available": balances[item.id], "out": item.quantity - balances[item.id]}
        for item in sorted(props.values(), key=lambda prop: prop.id)
    ]
    if today is None:
        today = date.today().isoformat()
    checked = calendar(today, "核对日期")
    issued = [
        {**asdict(item), "name": props[item.prop].name, "ongoing": item.count > item.returned,
         "late": checked > item.due and item.count > item.returned}
        for item in sorted(loans.values(), key=lambda row: (row.on, row.id), reverse=True)
    ]
    return {"props": catalog, "loans": issued, "checked": checked}


def change_ledger(raw, operation, request):
    props, loans, balances = parse_ledger(raw)
    if operation == "add":
        value = prop_from(request)
        if value.id in props:
            raise ValueError("道具编号已存在。")
        props[value.id] = value
    elif operation == "loan":
        fields(request, ("prop", "person", "on", "due", "count"), "道具领取")
        value = loan_from({**request, "id": uuid4().hex, "returned": 0})
        if value.prop not in props or value.count > balances[value.prop]:
            raise ValueError("当前可领取数不足。")
        loans[value.id] = value
    elif operation == "return":
        fields(request, ("id", "count"), "道具归还")
        if not isinstance(request["id"], str) or request["id"] not in loans:
            raise ValueError("这个领取单不存在。")
        before = loans[request["id"]]
        count = whole(request["count"], 1, before.count - before.returned, "本次归还件数")
        loans[before.id] = loan_from({**asdict(before), "returned": before.returned + count})
    elif operation == "revise":
        value = prop_from(request)
        if value.id not in props:
            raise ValueError("没有对应的道具。")
        old = props[value.id]
        if value.quantity < old.quantity - balances[old.id]:
            raise ValueError("总数不能少于已借出去的件数。")
        props[value.id] = value
    else:
        raise ValueError("未知道具操作。")
    return {"props": [asdict(row) for row in props.values()], "loans": [asdict(row) for row in loans.values()]}
