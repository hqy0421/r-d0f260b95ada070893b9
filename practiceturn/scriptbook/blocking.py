"""Stage marks with real floor coordinates, kept outside the rehearsal cursor."""

from dataclasses import asdict, dataclass
import math
import re


POINT_KEY = re.compile(r"[a-z][a-z0-9-]{0,24}")
ENTRIES = ("站位", "上场口", "下场口", "设备")


def number(value, minimum, maximum, name):
    if type(value) not in (float, int) or not math.isfinite(value) or not minimum <= value <= maximum:
        raise ValueError(f"{name} 需在 {minimum} 到 {maximum} 之间。")
    return round(value, 3)


def label(value, limit, name, optional=False):
    if (not isinstance(value, str) or len(value) > limit or not optional and not value.strip()
            or any(ord(char) < 32 for char in value)):
        raise ValueError(f"{name} 需为不超过 {limit} 个字的一行文字。")
    return value.strip()


def key(value, name):
    if not isinstance(value, str) or not POINT_KEY.fullmatch(value):
        raise ValueError(name + "需用小写英文字母和短横线。")
    return value


def fields(value, expect, name):
    if not isinstance(value, dict) or set(value) != set(expect):
        raise ValueError(name + "的字段不完整或格式不对。")
    return value


def items(value, limit, name):
    if not isinstance(value, list) or len(value) > limit:
        raise ValueError(name + f"不能超过 {limit} 项。")
    return value


@dataclass(frozen=True)
class Mark:
    id: str
    name: str
    x: float
    y: float
    kind: str


@dataclass(frozen=True)
class Cue:
    line: str
    mark: str
    movement: str


@dataclass(frozen=True)
class Blocking:
    name: str
    width: float
    depth: float
    audience: str
    marks: tuple[Mark, ...]
    cues: tuple[Cue, ...]


def read_blocking(scene, raw):
    fields(raw, ("name", "width", "depth", "audience", "marks", "cues"), "走位图")
    profile = label(raw["name"], 70, "走位方案")
    width = number(raw["width"], 1, 40, "舞台横向宽度")
    depth = number(raw["depth"], 1, 32, "舞台纵深")
    audience = label(raw["audience"], 85, "观众方向说明", optional=True)
    marks = {}
    for kept in items(raw["marks"], 24, "舞台位置"):
        fields(kept, ("id", "name", "x", "y", "kind"), "舞台位置")
        identity = key(kept["id"], "地标代号")
        if identity in marks or kept["kind"] not in ENTRIES:
            raise ValueError("地标代号重复或类型无效。")
        marks[identity] = Mark(identity, label(kept["name"], 42, "地标名称"),
                               number(kept["x"], 0, width, "地标 X"),
                               number(kept["y"], 0, depth, "地标 Y"), kept["kind"])
    lines = {line.id: line for line in scene.lines}
    known = set()
    cues = []
    for row in items(raw["cues"], 150, "走位事项"):
        fields(row, ("line", "mark", "movement"), "走位事项")
        if not isinstance(row["line"], str) or row["line"] not in lines or row["line"] in known:
            raise ValueError("走位事项引用未知或重复台词。")
        if not isinstance(row["mark"], str) or row["mark"] not in marks:
            raise ValueError("走位事项引用的地标不存在。")
        known.add(row["line"])
        cues.append(Cue(row["line"], row["mark"], label(row["movement"], 110, "动作备注", optional=True)))
    return Blocking(profile, width, depth, audience, tuple(marks.values()), tuple(cues))


def stage_track(scene, value):
    directions = {item.line: item for item in value.cues}
    by_mark = {item.id: item for item in value.marks}
    previous = {}
    totals = {}
    entries = []
    for step in scene.lines:
        cue = directions.get(step.id)
        if cue is None:
            continue
        mark = by_mark[cue.mark]
        before = previous.get(step.role)
        previous[step.role] = mark
        advance = round(math.hypot(mark.x - before.x, mark.y - before.y), 3) if before else 0
        role = totals.setdefault(step.role, {"role": step.role, "marks": 0, "distance": 0.0, "moves": 0})
        role["marks"] += 1
        role["distance"] = round(role["distance"] + advance, 3)
        role["moves"] += bool(advance)
        entries.append({
            "line": cue.line, "mark": mark.name, "mark_id": mark.id, "kind": mark.kind, "role": step.role,
            "cue": step.text, "movement": cue.movement, "distance": advance, "previous": before.id if before else None,
        })
    return {"lines": entries, "roles": list(totals.values()), "blocking": asdict(value)}


def members(scene, names):
    options = {line.role for line in scene.lines}
    selected = items(names, len(options), "待出页角色")
    if not selected or any(not isinstance(name, str) or name not in options for name in selected):
        raise ValueError("请从本场角色中勾选要印的角色。")
    if len(set(selected)) != len(selected):
        raise ValueError("待出页角色重复。")
    return selected
