"""HTTP routes for local preparation and production paperwork."""

from dataclasses import asdict
from urllib.parse import parse_qs, urlsplit

from practiceturn.rehearsal.calls import call_views, edit_book
from practiceturn.rehearsal.session import Conflict
from practiceturn.rehearsal.loadin import empty_scene, load_in_plan, load_in_record, read_load_in
from practiceturn.review.camera_sheet import camera_handoff
from practiceturn.review.calendar import calendar_calls, load_in_sheet
from practiceturn.review.handouts import blocking_sheet, call_sheet, props_sheet, script_sides
from practiceturn.review.reading import reading_sheet, reading_view, take_notes
from practiceturn.review.replay import review
from practiceturn.scriptbook.blocking import fields, members, read_blocking, stage_track
from practiceturn.scriptbook.cameras import camera_plan
from practiceturn.scriptbook.props import calendar, change_ledger, ledger_report, parse_ledger


def _empty_stage(scene):
    return {"name": scene.title + "走位", "width": 9, "depth": 6, "audience": "观众在图的下方", "marks": [], "cues": []}


def _empty_props():
    return {"props": [], "loans": []}


def sheets(handler, report):
    handler.send_bytes(200, report.encode("utf-8"), "text/html; charset=utf-8")


def query_for(handler, name):
    all_fields = parse_qs(urlsplit(handler.path).query, keep_blank_values=True)
    values = all_fields.get(name)
    if values is None:
        return None
    if len(values) != 1:
        raise ValueError("检索条件不能重复。")
    return values[0] or None


class ProductionAPI:
    def __init__(self, store, script):
        self.store = store
        self.script = script

    def _stage(self, handler, method, tail):
        if len(tail) < 2 or len(tail) > 3:
            raise KeyError("stage")
        identity = tail[1]
        scene = self.script.scene(identity)
        blank = _empty_stage(scene)
        if tail[2:] in (["camera"], ["camera-sheet"]) and method == "POST":
            record = self.store.read("stage", identity, blank)
            if tail[-1] == "camera-sheet":
                project = handler.read_json()
                fields(project, ("revision", "camera"), "试拍交接单")
                if type(project["revision"]) is not int or project["revision"] != record["revision"]:
                    raise Conflict("舞台走位已变更，请重新检查机位。")
                view = camera_plan(scene, read_blocking(scene, record["data"]), project["camera"])
                sheets(handler, camera_handoff(scene, view, record["revision"]))
            else:
                view = camera_plan(scene, read_blocking(scene, record["data"]), handler.read_json())
                handler.send_json(200, {**view, "revision": record["revision"]})
            return
        if len(tail) == 3:
            if method != "GET":
                raise KeyError("stage-print")
            role = query_for(handler, "role")
            if role:
                members(scene, [role])
            if tail[2] == "sides":
                if not role:
                    raise ValueError("选择一个要出页的角色。")
                sheets(handler, script_sides(scene, role, query_for(handler, "before") == "yes"))
            elif tail[2] == "sheet":
                record = self.store.read("stage", identity, blank)
                model = read_blocking(scene, record["data"])
                sheets(handler, blocking_sheet(scene, stage_track(scene, model), role))
            else:
                raise KeyError(tail[2])
            return
        if method == "POST":
            raw = handler.read_json(116_000)
            fields(raw, ("revision", "data"), "走位保存")
            def convert(_):
                data = asdict(read_blocking(scene, raw["data"]))
                return {**data, "marks": list(data["marks"]), "cues": list(data["cues"])}

            record = self.store.update("stage", identity, raw["revision"], blank, convert)
        else:
            record = self.store.read("stage", identity, blank)
        view = stage_track(scene, read_blocking(scene, record["data"]))
        handler.send_json(200, {"revision": record["revision"], "updated": record["updated"], **view})

    def _props(self, handler, method, tail):
        blank = _empty_props()
        day = query_for(handler, "day")
        if day is not None:
            calendar(day, "核对日期")
        if method == "POST" and len(tail) == 2 and tail[1] in ("add", "loan", "return", "revise"):
            raw = handler.read_json()
            fields(raw, ("revision", "data"), "道具修改")
            record = self.store.update("props", "main", raw["revision"], blank,
                                       lambda before: change_ledger(before, tail[1], raw["data"]))
        elif method == "GET" and (len(tail) == 1 or tail[1:] == ["sheet"]):
            record = self.store.read("props", "main", blank)
        else:
            raise KeyError(tail)
        view = ledger_report(*parse_ledger(record["data"]), day)
        if tail[1:] == ["sheet"]:
            sheets(handler, props_sheet(view))
        else:
            handler.send_json(200, {"revision": record["revision"], "updated": record["updated"], **view})

    def _calls(self, handler, method, tail):
        day = query_for(handler, "day")
        if day is not None:
            calendar(day, "排练日期")
        if method == "POST" and len(tail) == 2 and tail[1] in ("new", "edit", "remove"):
            raw = handler.read_json()
            fields(raw, ("revision", "data"), "集合单修改")
            record = self.store.update("calls", "main", raw["revision"], [],
                                       lambda before: edit_book(self.script, before, tail[1], raw["data"]))
        elif method == "GET" and (len(tail) == 1 or tail[1:] in (["sheet"], ["calendar"])):
            record = self.store.read("calls", "main", [])
        else:
            raise KeyError(tail)
        view = call_views(self.script, record["data"], day)
        if tail[1:] == ["sheet"]:
            sheets(handler, call_sheet(self.script, view, day))
        elif tail[1:] == ["calendar"]:
            handler.send_bytes(200, calendar_calls(self.script, view).encode("utf-8"), "text/calendar; charset=utf-8")
        else:
            handler.send_json(200, {"revision": record["revision"], "updated": record["updated"], "entries": view})

    def _reading(self, handler, method, tail):
        if method != "POST" or len(tail) not in (2, 3):
            raise KeyError(tail)
        scene = self.script.scene(tail[1])
        value = fields(handler.read_json(), ("rate", "rest", "role"), "桌读估时")
        view = reading_view(scene, value["rate"], value["rest"])
        if len(tail) == 3 and tail[2] == "sheet":
            sheets(handler, reading_sheet(view, value["role"]))
        elif len(tail) == 2:
            handler.send_json(200, view)
        else:
            raise KeyError(tail[2])

    def _review(self, handler, method, tail):
        if method != "POST" or len(tail) != 3 or tail[2] != "sheet":
            raise KeyError(tail)
        value = fields(handler.read_json(), ("number", "reviewer", "title", "note"), "复盘页")
        room, sources = self.store.existing.review_data(tail[1])
        takes = review(room, sources)
        found = next((item for item in takes if item["number"] == value["number"]), None)
        if not found:
            raise ValueError("选定的回听不存在。")
        sheets(handler, take_notes(found, value["reviewer"], value["title"], value["note"]))

    def _loadin(self, handler, method, tail):
        if len(tail) not in (2, 3):
            raise KeyError(tail)
        scene = self.script.scene(tail[1])
        blank = empty_scene(scene)
        if method == "POST" and len(tail) == 2:
            raw = fields(handler.read_json(116_000), ("revision", "data"), "进场保存")
            record = self.store.update("loadin", scene.id, raw["revision"], blank, lambda _: load_in_record(raw["data"]))
        elif method == "GET":
            record = self.store.read("loadin", scene.id, blank)
        else:
            raise KeyError(tail)
        stage = self.store.read("stage", scene.id, _empty_stage(scene))
        inventory = self.store.read("props", "main", _empty_props())
        catalog, _, totals = parse_ledger(inventory["data"])
        report = load_in_plan(read_load_in(record["data"]), catalog, totals, read_blocking(scene, stage["data"]).marks)
        if len(tail) == 3 and tail[2] == "sheet":
            sheets(handler, load_in_sheet(scene, report))
        elif len(tail) == 2:
            handler.send_json(200, {"revision": record["revision"], **report})
        else:
            raise KeyError(tail[2])

    def dispatch(self, handler, method, path):
        parts = path.strip("/").split("/")
        if parts[:2] != ["api", "production"] or len(parts) < 3:
            return False
        service = getattr(self, "_" + parts[2], None) if parts[2] in ("stage", "props", "calls", "reading", "review", "loadin") else None
        if service is None:
            raise KeyError(parts[2])
        service(handler, method, parts[2:])
        return True
