"""State transitions for a single rehearsal and its takes."""

from dataclasses import asdict
import time
from uuid import uuid4


class Conflict(ValueError):
    pass


class Rehearsal:
    def __init__(self, script, adapter, clock=None):
        self.script = script
        self.adapter = adapter
        self.clock = clock or (lambda: time.time_ns() // 1_000_000)

    def start(self, scene_id, role):
        scene = self.script.scene(scene_id)
        if not any(line.role == role for line in scene.lines):
            raise ValueError("该场没有这个角色。")
        return {
            "id": uuid4().hex,
            "scene": scene_id,
            "role": role,
            "revision": 0,
            "hints": {},
            "takes": [self.new_take(1)],
        }

    def new_take(self, number):
        return {"number": number, "status": "active", "started": self.clock(),
                "paused_at": None, "paused_total": 0, "events": []}

    def available(self, room):
        take = room["takes"][-1]
        scene = self.script.scene(room["scene"])
        if take["status"] != "active":
            return ()
        return scene.available({event["line_id"] for event in take["events"]})

    def view(self, room):
        current = room["takes"][-1]
        return {
            "id": room["id"], "revision": room["revision"], "scene": room["scene"],
            "role": room["role"], "status": current["status"], "take": current["number"],
            "available": [
                {"id": line.id, "role": line.role, "text": line.text,
                 "hint": room["hints"].get(line.id, line.hint)}
                for line in self.available(room)
            ],
            "completed": [event["line_id"] for event in current["events"]],
            "hint_overrides": room["hints"],
        }

    def suggest(self, room, reading):
        if not isinstance(reading, str) or not reading.strip() or len(reading) > 500:
            raise ValueError("请输入 1 到 500 个字符的选读片段。")
        lines = [line for line in self.available(room) if line.role == room["role"]]
        eligible = {line.id for line in lines}
        return [asdict(candidate) for candidate in self.adapter.suggest(reading, lines)
                if candidate.line_id in eligible]

    def _reading(self, data):
        reading = data.get("reading")
        if not isinstance(reading, str) or not reading.strip() or len(reading) > 500:
            raise ValueError("请输入 1 到 500 个字符的选读片段。")
        return reading

    def append(self, room, line, reading=None, matched=None, source="auto"):
        take = room["takes"][-1]
        events = take["events"]
        elapsed = max(0, self.clock() - take["started"] - take["paused_total"],
                      events[-1]["at_ms"] if events else 0)
        event = {
            "id": uuid4().hex, "line_id": line.id, "role": line.role, "text": line.text,
            "at_ms": elapsed, "kind": "actor" if reading is not None else "partner",
            "reading": reading, "matched": matched, "source": source,
            "hint": room["hints"].get(line.id, line.hint) if reading is None else None,
        }
        events.append(event)
        if len(events) == len(self.script.scene(room["scene"]).lines):
            take["status"] = "finished"
        return event

    def apply(self, room, action, data):
        current = room["takes"][-1]
        if action == "pause" and current["status"] == "active":
            current.update(status="paused", paused_at=self.clock())
        elif action == "resume" and current["status"] == "paused":
            current["paused_total"] += max(0, self.clock() - current["paused_at"])
            current.update(status="active", paused_at=None)
        elif action == "restart":
            if current["status"] != "finished":
                current["status"] = "archived"
            room["takes"].append(self.new_take(current["number"] + 1))
        elif action == "hint":
            line = self.script.scene(room["scene"]).line(data.get("line_id"))
            hint = data.get("hint")
            if line.role == room["role"] or not isinstance(hint, str) or len(hint) > 180:
                raise ValueError("仅可修订对手提示，长度最多 180 字。")
            room["hints"][line.id] = hint.strip()
        elif action in {"confirm", "partner", "manual"}:
            key = data.get("line_id")
            # 每次确认都按此刻实际进度重算可接集合：迟到的建议或手选若已被
            # 新的对手接话、已确认台词或换遍排练超越，会在这里被拒绝。
            ready = {line.id: line for line in self.available(room)}
            if key not in ready:
                raise Conflict("这句台词目前不能接。")
            line = ready[key]
            if action == "partner" and line.role != room["role"]:
                return self.append(room, line)
            if action == "confirm" and line.role == room["role"]:
                reading = self._reading(data)
                matches = {item["line_id"]: item for item in self.suggest(room, reading)}
                if key in matches:
                    return self.append(room, line, reading, matches[key])
                raise ValueError("请确认一个与选读片段相符的本角色候选，或改用手选。")
            if action == "manual" and line.role == room["role"]:
                # 手选不依赖适配器结果，但仍记录实际选读并标注来源。
                return self.append(room, line, self._reading(data), None, source="manual")
            raise ValueError("请确认一个与选读片段相符的本角色候选，或播放当前的对手句。")
        else:
            raise Conflict("当前状态下不能执行此操作。")
        return None
