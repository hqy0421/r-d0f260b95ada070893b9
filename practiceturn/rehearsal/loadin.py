"""Prepare actual props and checks for a scene before any performance starts."""

from dataclasses import asdict, dataclass

from practiceturn.scriptbook.blocking import fields, items, key, label
from practiceturn.scriptbook.props import whole


CHECKS = ("通道畅通", "桌面清空", "值班签收", "站位贴已放", "电源已点检", "离场复位")


@dataclass(frozen=True)
class Task:
    id: str
    check: str
    location: str
    owner: str
    completed: bool


@dataclass(frozen=True)
class Pick:
    prop: str
    count: int
    station: str
    pack: str


@dataclass(frozen=True)
class LoadIn:
    name: str
    lead: str
    note: str
    picks: tuple[Pick, ...]
    checks: tuple[Task, ...]


def empty_scene(scene):
    return {"name": scene.title + " · 进场准备", "lead": "", "note": "", "picks": [], "checks": []}


def read_load_in(raw):
    fields(raw, ("name", "lead", "note", "picks", "checks"), "进场清单")
    materials = []
    seen = set()
    for entry in items(raw["picks"], 80, "需用道具"):
        fields(entry, ("prop", "count", "station", "pack"), "需用道具")
        item = key(entry["prop"], "道具编号")
        if item in seen:
            raise ValueError("同一种道具应合成一条需用记录。")
        seen.add(item)
        materials.append(Pick(item, whole(entry["count"], 1, 120, "需用件数"),
                              label(entry["station"], 60, "台上用在何处"),
                              label(entry["pack"], 55, "打包人或分箱名", optional=True)))
    tasks = []
    task_ids = set()
    for row in items(raw["checks"], 30, "进场核对项"):
        fields(row, ("id", "check", "location", "owner", "completed"), "进场核对项")
        identity = key(row["id"], "核对项编号")
        if identity in task_ids or row["check"] not in CHECKS or type(row["completed"]) is not bool:
            raise ValueError("核对项重复、状态不明或类型无效。")
        task_ids.add(identity)
        tasks.append(Task(identity, row["check"], label(row["location"], 55, "核对位置"),
                          label(row["owner"], 60, "负责人员", optional=not row["completed"]), row["completed"]))
    return LoadIn(label(raw["name"], 73, "清单名称"), label(raw["lead"], 58, "领班", optional=True),
                  label(raw["note"], 200, "准备事项说明", optional=True), tuple(materials), tuple(tasks))


def load_in_plan(record, catalog, balances, marks):
    seen = {item.id for item in marks}
    props = []
    for row in record.picks:
        prop = catalog.get(row.prop)
        needed = row.count
        available = balances.get(row.prop, 0)
        if prop:
            positive = available >= needed
            on_position = row.station in seen
            props.append({**asdict(row), "name": prop.name, "shelf": prop.shelf, "available": available,
                          "missing": max(0, needed - available), "ready": positive, "marked": on_position})
        else:
            props.append({**asdict(row), "name": row.prop, "shelf": "未登记", "available": 0,
                          "missing": needed, "ready": False, "marked": False})
    tasks = [asdict(row) for row in record.checks]
    summary = {
        "items": len(props), "piece_total": sum(row["count"] for row in props),
        "missing": sum(row["missing"] for row in props), "checks": len(tasks),
        "done": sum(task["completed"] for task in tasks),
    }
    return {"plan": asdict(record), "demand": props, "steps": tasks, "summary": summary,
            "inventory": [{"id": row.id, "name": row.name} for row in catalog.values()],
            "marks": [{"id": mark.id, "name": mark.name} for mark in marks]}


def load_in_record(raw):
    serialized = asdict(read_load_in(raw))
    return {**serialized, "checks": list(serialized["checks"]), "picks": list(serialized["picks"])}
