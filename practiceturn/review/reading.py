"""Read-only manuscript work for planning rehearsal time and preparing a table read."""

from collections import Counter
from dataclasses import asdict, dataclass
from html import escape
import re
from unicodedata import category

from practiceturn.review.handouts import _page, _rows
from practiceturn.scriptbook.blocking import label, number


@dataclass(frozen=True)
class LineLoad:
    line: str
    role: str
    words: int
    earliest: int
    next: int
    estimate: float
    text: str


def spoken_units(source):
    groups = re.findall(r"[A-Za-z0-9]+|[^A-Za-z0-9\s]", source)
    return sum(1 for token in groups if token.isalnum() or category(token[0]).startswith("L"))


def levels(scene):
    groups = {}
    completed = set()
    layer = 0
    while allowed := scene.available(completed):
        for row in allowed:
            groups[row.id] = layer
            completed.add(row.id)
        layer += 1
    return groups


def reading_view(scene, scale, lead):
    rate = number(scale, 60, 430, "每分钟字词估算")
    rest = number(lead, 0, 8, "每句间留白秒数")
    groups = levels(scene)
    outgoing = Counter(key for row in scene.lines for key in row.after)
    sizes = []
    for row in scene.lines:
        size = spoken_units(row.text)
        sizes.append(LineLoad(row.id, row.role, size, groups[row.id], outgoing[row.id],
                              round(size * 60 / rate + rest, 2), row.text))
    per_role = {}
    for item in sizes:
        row = per_role.setdefault(item.role, {"role": item.role, "lines": 0, "words": 0, "estimated_seconds": 0})
        row["lines"] += 1
        row["words"] += item.words
        row["estimated_seconds"] += item.estimate
    for role in per_role.values():
        role["estimated_seconds"] = round(role["estimated_seconds"], 2)
    depth = {}
    reference = {row.id: row for row in scene.lines}
    by_id = {item.line: item for item in sizes}
    for item in sorted(sizes, key=lambda row: (row.earliest, row.line)):
        before = max((depth[key] for key in reference[item.line].after), default=0)
        depth[item.line] = round(before + by_id[item.line].estimate, 2)
    grouped = []
    for index in range(max(groups.values(), default=0) + 1):
        record = tuple(row for row in sizes if row.earliest == index)
        grouped.append({"number": index, "count": len(record), "line_ids": [item.line for item in record],
                        "roles": sorted({item.role for item in record})})
    return {
        "scene": scene.id, "title": scene.title,
        "rate": rate, "rest": rest, "total_units": sum(row.words for row in sizes),
        "serial_seconds": round(sum(row.estimate for row in sizes), 2),
        "network_seconds": max(depth.values(), default=0),
        "roles": list(per_role.values()), "groups": grouped, "lines": [asdict(item) for item in sizes],
    }


def reading_sheet(report, requested_role=None):
    name = report["title"]
    roles = [row for row in report["roles"] if not requested_role or row["role"] == requested_role]
    if requested_role and not roles:
        raise ValueError("本场没有这个角色。")
    counts = _rows(("角色", "台词数量", "字词估算", "本角色净估时 s"),
                   ((row["role"], row["lines"], row["words"], row["estimated_seconds"]) for row in roles))
    lines = _rows(("句号", "角色", "内容", "字词", "估算秒数", "下游接话数"), (
        (row["line"], row["role"], row["text"], row["words"], row["estimate"], row["next"])
        for row in report["lines"] if not requested_role or row["role"] == requested_role
    ))
    detail = "<p>" + escape(name) + " · " + str(report["rate"]) + " 字词/分钟 · 每句留白 " + str(report["rest"]) + " 秒</p>"
    return _page("桌读时间估算", detail + "<h2>角色负担</h2>" + counts + "<h2>逐行估计</h2>" + lines)


def take_notes(take, reviewer, heading, comments):
    worker = label(reviewer, 55, "复盘人")
    title = label(heading, 72, "复盘页标题")
    note = label(comments, 200, "复盘摘要", optional=True)
    events = take["entries"]
    with_audio = sum(bool(row.get("audio")) for row in events)
    data = []
    for index, row in enumerate(events, start=1):
        text = row.get("reading") or row.get("hint") or row.get("text") or ""
        if row["kind"] == "partner":
            origin = "对手"
        elif row.get("source") == "manual":
            origin = "演员·手选"
            text = text or "（未走候选匹配）"
        else:
            origin = "演员"
        data.append((index, row.get("line_id"), origin, text,
                     row.get("audio") or "无关联声音"))
    summary = "<p>复盘人 " + escape(worker) + " · 第 " + str(take["number"]) + " 遍 · " + str(with_audio) + " 条可回听</p>"
    return _page(title, summary + "<p>" + escape(note) + "</p>" +
                 _rows(("实际顺序", "关联台词", "交棒来源", "实际记录", "声音"), data) +
                 '<p class="sign">下一次桌读复盘安排</p>')
