"""Validated script, role and cue identities."""

from dataclasses import dataclass
import json
from pathlib import Path


@dataclass(frozen=True)
class Line:
    id: str
    role: str
    text: str
    variants: tuple[str, ...]
    after: tuple[str, ...]
    hint: str


@dataclass(frozen=True)
class Scene:
    id: str
    title: str
    lines: tuple[Line, ...]

    def available(self, completed):
        return tuple(line for line in self.lines
                     if line.id not in completed and all(key in completed for key in line.after))

    def line(self, key):
        for line in self.lines:
            if line.id == key:
                return line
        raise ValueError("这句台词不在当前场次。")


class Script:
    def __init__(self, path: Path):
        self.public = json.loads(path.read_text(encoding="utf-8"))
        self.roles = self.public["roles"]
        self.scenes = {}
        if not self.roles or not self.public["scenes"]:
            raise ValueError("剧本必须含角色和场次。")
        for scene in self.public["scenes"]:
            lines = tuple(Line(row["id"], row["role"], row["text"], tuple(row["variants"]),
                               tuple(row["after"]), row["hint"]) for row in scene["lines"])
            if scene["id"] in self.scenes or not lines:
                raise ValueError("场次必须唯一且含有台词。")
            keys = {line.id for line in lines}
            if len(keys) != len(lines):
                raise ValueError("场次内有重复台词编号。")
            for line in lines:
                if line.role not in self.roles or set(line.after) - keys:
                    raise ValueError("剧本引用了未知角色或台词。")
            result = Scene(scene["id"], scene["title"], lines)
            completed = set()
            while available := result.available(completed):
                completed.update(line.id for line in available)
            if completed != keys:
                raise ValueError("剧本接话条件成环。")
            self.scenes[result.id] = result

    def scene(self, key):
        if key not in self.scenes:
            raise ValueError("请选择一个场次。")
        return self.scenes[key]
