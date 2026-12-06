"""Rehearsal call-sheet planning, separate from playing a take."""

from dataclasses import asdict, dataclass
from uuid import uuid4

from practiceturn.scriptbook.blocking import fields, items, label, members
from practiceturn.scriptbook.props import calendar, whole


@dataclass(frozen=True)
class Call:
    id: str
    scene: str
    on: str
    start: int
    length: int
    place: str
    roles: tuple[str, ...]
    focus: str

    @property
    def end(self):
        return self.start + self.length


def from_input(script, raw):
    fields(raw, ("id", "scene", "on", "start", "length", "place", "roles", "focus"), "集合安排")
    identity = label(raw["id"], 32, "集合单编号")
    if len(identity) != 32 or any(char not in "0123456789abcdef" for char in identity):
        raise ValueError("集合单编号无效。")
    chosen = label(raw["scene"], 45, "场次编号")
    scene = script.scene(chosen)
    on = calendar(raw["on"], "排练日期")
    start = whole(raw["start"], 0, 1439, "开始分钟")
    length = whole(raw["length"], 5, 480, "排练时长")
    if start + length > 1440:
        raise ValueError("一场集合用当天的开始和结束时间。")
    return Call(identity, chosen, on, start, length, label(raw["place"], 55, "集合场地"),
                tuple(members(scene, raw["roles"])), label(raw["focus"], 140, "本次要练的点", optional=True))


def call_list(script, raw):
    for raw_value in items(raw, 130, "集合安排"):
        value = from_input(script, raw_value)
        yield value


def clashes(script, previous, trial):
    person = {script.roles[name] for name in trial.roles}
    blockers = []
    for old in previous:
        if trial.id == old.id or old.on != trial.on or old.start >= trial.end or trial.start >= old.end:
            continue
        the_crew = {script.roles[name] for name in old.roles}
        overlap = sorted(person & the_crew)
        shared_room = trial.place.casefold() == old.place.casefold()
        if not overlap and not shared_room:
            continue
        blockers.append({
            "id": old.id, "scene": script.scene(old.scene).title, "cast": overlap,
            "room": old.place if shared_room else None, "from": max(old.start, trial.start),
            "to": min(old.end, trial.end),
        })
    return sorted(blockers, key=lambda row: (row["from"], row["id"]))


def new_call(script, attributes):
    return from_input(script, {"id": uuid4().hex, **attributes})


def payloads(rows):
    return [{**asdict(row), "roles": list(row.roles)} for row in rows]


def edit_book(script, raw, operation, payload):
    current = list(call_list(script, raw))
    if operation == "new":
        fields(payload, ("scene", "on", "start", "length", "place", "roles", "focus"), "集合安排")
        result = new_call(script, payload)
    elif operation == "edit":
        result = from_input(script, payload)
        if not any(old.id == result.id for old in current):
            raise ValueError("找不到要修改的集合安排。")
        current = [value for value in current if value.id != result.id]
    elif operation == "remove":
        identity = label(payload.get("id"), 32, "集合单编号")
        remaining = [row for row in current if row.id != identity]
        if len(remaining) == len(current):
            raise ValueError("找不到要移除的集合安排。")
        return payloads(remaining)
    else:
        raise ValueError("未知集合单操作。")
    conflicts = clashes(script, current, result)
    if conflicts:
        problems = []
        for row in conflicts:
            persons = "/".join(row["cast"])
            place = row["room"] or ""
            problems.append(row["scene"] + "（" + "、".join(filter(None, (persons, place))) + "）")
        raise ValueError("与以下同时段集合冲突：" + "；".join(problems))
    current.append(result)
    return payloads(sorted(current, key=lambda row: (row.on, row.start, row.id)))


def call_views(script, data, on=None):
    if on is not None:
        on = calendar(on, "排练日期")
    return [
        {**asdict(row), "scene_name": script.scene(row.scene).title, "end": row.end,
         "cast": sorted({script.roles[name] for name in row.roles})}
        for row in call_list(script, data) if not on or row.on == on
    ]
