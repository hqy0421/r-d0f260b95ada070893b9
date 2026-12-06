"""Block a rehearsal camera on the same physical floor plan."""

from dataclasses import asdict, dataclass
import math

from practiceturn.scriptbook.blocking import fields, label, number


@dataclass(frozen=True)
class Camera:
    name: str
    x: float
    y: float
    heading: float
    span: float
    reach: float
    near: float


def settings(raw, stage):
    fields(raw, ("name", "x", "y", "heading", "span", "reach", "near"), "试拍机位")
    far = number(raw["reach"], 1, 60, "最远取景距离")
    near = number(raw["near"], 0, far, "最近取景距离")
    if near >= far:
        raise ValueError("最近取景距离必须小于最远取景距离。")
    return Camera(
        label(raw["name"], 55, "机位名称"),
        number(raw["x"], -8, stage.width + 8, "相机横向 X"), number(raw["y"], -8, stage.depth + 8, "相机纵向 Y"),
        number(raw["heading"], -360, 360, "指向角度"), number(raw["span"], 10, 145, "水平扇面角"),
        far, near,
    )


def _angle(delta):
    return (delta + 180) % 360 - 180


def _geometry(camera, station):
    dx, dy = station.x - camera.x, station.y - camera.y
    distance = math.hypot(dx, dy)
    bearing = math.degrees(math.atan2(dy, dx))
    delta = _angle(bearing - camera.heading)
    valid = "可入镜"
    if distance < max(.001, camera.near):
        valid = "太近"
    elif distance > camera.reach:
        valid = "太远"
    elif abs(delta) > camera.span / 2 + 1e-9:
        valid = "角度外"
    return {"mark": station.name, "id": station.id, "kind": station.kind, "x": station.x, "y": station.y,
            "distance": round(distance, 3), "bearing": round(delta, 2), "result": valid}


def _outline(cam, steps=24):
    left = cam.heading - cam.span / 2
    angles = [math.radians(left + cam.span * index / steps) for index in range(steps + 1)]
    def at(distance, angle):
        return (round(cam.x + distance * math.cos(angle), 3), round(cam.y + distance * math.sin(angle), 3))

    outer = [at(cam.reach, angle) for angle in angles]
    inner = [at(cam.near, angle) for angle in reversed(angles)] if cam.near else [(cam.x, cam.y)]
    return outer + inner


def camera_plan(scene, stage, inputs):
    camera = settings(inputs, stage)
    visible = [_geometry(camera, mark) for mark in stage.marks]
    index = {row["id"]: row for row in visible}
    cues = {row.line: row.mark for row in stage.cues}
    groups = {}
    for step in scene.lines:
        if step.id not in cues:
            continue
        mark = index[cues[step.id]]
        group = groups.setdefault(step.role, {"role": step.role, "count": 0, "visible": 0, "misses": []})
        group["count"] += 1
        if mark["result"] == "可入镜":
            group["visible"] += 1
        else:
            group["misses"].append({"cue": step.id, "spot": mark["mark"], "reason": mark["result"]})
    outline = _outline(camera)
    right = max(stage.width, *(x for x, _ in outline))
    bottom = max(stage.depth, *(y for _, y in outline))
    left = min(0, *(x for x, _ in outline))
    top = min(0, *(y for _, y in outline))
    return {"camera": asdict(camera), "floor": [stage.width, stage.depth], "cover": outline,
            "bounds": [left - .7, top - .7, right - left + 1.4, bottom - top + 1.4],
            "marks": visible, "roles": list(groups.values())}
