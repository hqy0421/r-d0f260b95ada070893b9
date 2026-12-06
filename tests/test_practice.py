from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
import io
import json
from pathlib import Path
import tempfile
from threading import Thread
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
import wave

from practiceturn.adapter import LocalAdapter, Suggestion
from practiceturn.script import Script
from practiceturn.server import PACKAGE, make_server
from practiceturn.session import Conflict, Rehearsal


class RehearsalTests(unittest.TestCase):
    def setUp(self):
        self.script = Script(PACKAGE / "data/show.json")

    def test_pauses_do_not_add_time_and_takes_start_again(self):
        tick = [1000]
        engine = Rehearsal(self.script, LocalAdapter(), clock=lambda: tick[0])
        room = engine.start("jetty", "灯塔员")
        tick[0] = 1300
        engine.apply(room, "pause", {})
        self.assertEqual(engine.suggest(room, "灯还亮吗"), [])
        tick[0] = 3300
        engine.apply(room, "resume", {})
        tick[0] = 3500
        event = engine.apply(room, "confirm", {"line_id": "lamp-in", "reading": "灯还亮吗"})
        self.assertEqual(event["at_ms"], 500)
        engine.apply(room, "restart", {})
        self.assertEqual([take["status"] for take in room["takes"]], ["archived", "active"])
        self.assertEqual(engine.view(room)["completed"], [])
        self.assertEqual(engine.view(room)["available"][0]["id"], "lamp-in")

    def test_adapter_cannot_suggest_a_locked_line(self):
        class NoisyAdapter:
            def suggest(self, reading, lines):
                return [Suggestion("rope-heard", 1, reading), Suggestion("lamp-in", 1, reading)]

        engine = Rehearsal(self.script, NoisyAdapter())
        room = engine.start("jetty", "灯塔员")
        self.assertEqual([row["line_id"] for row in engine.suggest(room, "灯还亮吗")], ["lamp-in"])

    def test_rejects_a_cycle_in_script(self):
        raw = self.script.public
        raw["scenes"][0]["lines"][0]["after"] = ["step"]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "cycle.json"
            path.write_text(json.dumps(raw), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "成环"):
                Script(path)

    def test_manual_pick_skips_adapter_but_marks_the_event(self):
        class SlowAdapter:
            def suggest(self, reading, lines):
                raise AssertionError("手选不应等待或调用候选适配器。")

        engine = Rehearsal(self.script, SlowAdapter())
        room = engine.start("jetty", "灯塔员")
        choices = [line["id"] for line in engine.view(room)["available"]
                   if line["role"] == room["role"]]
        self.assertEqual(choices, ["lamp-in"])
        event = engine.apply(room, "manual", {"line_id": "lamp-in", "reading": "灯还亮吗"})
        self.assertEqual(event["source"], "manual")
        self.assertIsNone(event["matched"])
        self.assertEqual(event["reading"], "灯还亮吗")
        self.assertEqual(engine.view(room)["completed"], ["lamp-in"])

    def test_manual_pick_rechecks_eligibility_at_confirm_time(self):
        engine = Rehearsal(self.script, LocalAdapter())
        room = engine.start("jetty", "灯塔员")
        engine.apply(room, "confirm", {"line_id": "lamp-in", "reading": "灯还亮吗"})
        # rope-heard 依赖 rope-down，对手还没接话，手选一个尚不可接的台词必须被拒。
        with self.assertRaises(Conflict):
            engine.apply(room, "manual", {"line_id": "rope-heard", "reading": "我听见了"})
        engine.apply(room, "partner", {"line_id": "rope-down"})
        event = engine.apply(room, "manual", {"line_id": "rope-heard", "reading": "我听见了"})
        self.assertEqual(event["line_id"], "rope-heard")
        self.assertEqual(event["source"], "manual")
        # 已确认的台词不能再被手选覆盖。
        with self.assertRaises(Conflict):
            engine.apply(room, "manual", {"line_id": "rope-heard", "reading": "我听见了"})

    def test_manual_pick_cannot_cross_into_another_take(self):
        engine = Rehearsal(self.script, LocalAdapter())
        room = engine.start("jetty", "灯塔员")
        engine.apply(room, "manual", {"line_id": "lamp-in", "reading": "灯还亮吗"})
        engine.apply(room, "restart", {})
        # 新一遍里 lamp-in 重新可接，但旧遍已封存；迟到手选只能落在当前遍并重新过资格。
        self.assertEqual(engine.view(room)["completed"], [])
        event = engine.apply(room, "manual", {"line_id": "lamp-in", "reading": "灯还亮吗"})
        self.assertEqual(room["takes"][-1]["number"], 2)
        self.assertEqual(event["source"], "manual")
        archived = room["takes"][0]
        self.assertEqual(archived["status"], "archived")
        self.assertEqual(len(archived["events"]), 1)

    def test_manual_requires_a_reading_and_an_actor_line(self):
        engine = Rehearsal(self.script, LocalAdapter())
        room = engine.start("jetty", "灯塔员")
        with self.assertRaises(ValueError):
            engine.apply(room, "manual", {"line_id": "lamp-in", "reading": "  "})
        # 对手句不能通过手选确认。
        with self.assertRaises(ValueError):
            engine.apply(room, "manual", {"line_id": "rope-down", "reading": "绳子放下了"})

    def test_normal_suggestions_still_work_after_a_manual_pick(self):
        engine = Rehearsal(self.script, LocalAdapter())
        room = engine.start("jetty", "灯塔员")
        engine.apply(room, "manual", {"line_id": "lamp-in", "reading": "灯还亮吗"})
        engine.apply(room, "partner", {"line_id": "rope-down"})
        suggestions = engine.suggest(room, "我听见了")
        self.assertEqual([row["line_id"] for row in suggestions], ["rope-heard"])
        event = engine.apply(room, "confirm", {"line_id": "rope-heard", "reading": "我听见了"})
        self.assertEqual(event["source"], "auto")
        self.assertIsNotNone(event["matched"])


class HttpTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.db = Path(directory.name) / "test.sqlite"
        logging = redirect_stderr(io.StringIO())
        logging.__enter__()
        self.addCleanup(logging.__exit__, None, None, None)
        server = make_server("127.0.0.1", 0, self.db)
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.base = f"http://127.0.0.1:{server.server_port}"
        status, self.room = self.call("/api/rooms", {"scene": "jetty", "role": "灯塔员"})
        self.assertEqual(status, 201)
        self.path = "/api/rooms/" + self.room["id"]

    def call(self, path, payload=None, mime="application/json"):
        if isinstance(payload, dict):
            payload = json.dumps(payload).encode()
        request = Request(self.base + path, payload, {"Content-Type": mime})
        try:
            response = urlopen(request, timeout=5)
        except HTTPError as error:
            response = error
        with response:
            body = response.read()
            if response.headers.get_content_type() == "application/json":
                body = json.loads(body)
            return response.status, body

    def action(self, name, **fields):
        status, result = self.call(self.path + "/" + name, {"revision": self.room["revision"], **fields})
        self.assertEqual(status, 200, result)
        if name == "suggest":
            return result
        self.room = result["room"]
        return result["event"]

    def test_duplicate_lines_unlock_independently_and_merge(self):
        self.assertIn(b"PracticeTurn", self.call("/")[1])
        first = self.action("suggest", reading="灯还亮吗")
        self.assertEqual([(item["line_id"], item["score"]) for item in first], [("lamp-in", 1.0)])
        self.action("confirm", line_id="lamp-in", reading="灯还亮吗")
        self.action("partner", line_id="clock-start")
        self.assertEqual([item["line_id"] for item in self.action("suggest", reading="我听见了")], ["clock-heard"])
        self.action("partner", line_id="rope-down")
        self.assertEqual([item["line_id"] for item in self.action("suggest", reading="我听见了")],
                         ["rope-heard", "clock-heard"])
        self.action("confirm", line_id="clock-heard", reading="我听见了")
        blocked, _ = self.call(self.path + "/partner", {"revision": self.room["revision"], "line_id": "cross"})
        self.assertEqual(blocked, 409)
        self.action("confirm", line_id="rope-heard", reading="我听见了")
        self.action("partner", line_id="cross")
        self.action("confirm", line_id="step", reading="我过来了")
        self.assertEqual(self.room["status"], "finished")

    def test_revised_cues_and_recordings_are_bound_to_events(self):
        actor = self.action("confirm", line_id="lamp-in", reading="灯还亮吗")
        original = self.action("partner", line_id="rope-down")
        original_path = self.path + "/audio/" + original["id"]
        _, original_audio = self.call(original_path)
        with wave.open(io.BytesIO(original_audio)) as sound:
            self.assertEqual(sound.getframerate(), 8000)
            self.assertGreater(sound.getnframes(), 0)
        self.action("hint", line_id="rope-down", hint="松绳")
        self.action("restart")
        self.action("confirm", line_id="lamp-in", reading="灯还亮吗")
        new = self.action("partner", line_id="rope-down")
        self.assertNotEqual(self.call(self.path + "/audio/" + new["id"])[1], original_audio)
        self.assertEqual(self.call(original_path)[1], original_audio)
        actor_audio = self.path + "/audio/" + actor["id"]
        self.assertEqual(self.call(actor_audio, original_audio, "audio/wav")[0], 200)
        self.assertEqual(self.call(actor_audio), (200, original_audio))
        review = self.call(self.path + "/review")[1]
        self.assertEqual([take["status"] for take in review], ["archived", "active"])
        self.assertEqual([take["entries"][1]["hint"] for take in review], ["绳子已经放下了。", "松绳"])
        self.assertEqual(review[0]["entries"][0]["audio"], "recording")
        self.assertIsNone(review[1]["entries"][0]["audio"])
        self.assertEqual(self.call(original_path, original_audio, "audio/wav")[0], 400)

    def test_two_clients_cannot_commit_the_same_rehearsal_revision(self):
        payload = {"line_id": "lamp-in", "reading": "灯还亮吗", "revision": self.room["revision"]}
        with ThreadPoolExecutor(max_workers=2) as clients:
            statuses = sorted(clients.map(lambda _: self.call(self.path + "/confirm", payload)[0], range(2)))
        self.assertEqual(statuses, [200, 409])
        self.assertEqual(len(self.call(self.path + "/review")[1][0]["entries"]), 1)

    def test_manual_pick_is_marked_and_late_pick_is_rejected(self):
        event = self.action("manual", line_id="lamp-in", reading="灯还亮吗")
        self.assertEqual(event["source"], "manual")
        self.assertIsNone(event["matched"])
        review = self.call(self.path + "/review")[1]
        entry = review[0]["entries"][0]
        self.assertEqual(entry["source"], "manual")
        # 进度已推进：拿旧 revision 对一个尚未解锁的台词手选，先撞 revision 再撞资格。
        blocked, body = self.call(self.path + "/manual",
                                  {"revision": 0, "line_id": "rope-heard", "reading": "我听见了"})
        self.assertEqual(blocked, 409)
        self.assertIn("变化", body["error"])
        # 用最新 revision 手选仍不可接的台词（对手 rope-down 还没播放）。
        blocked, body = self.call(self.path + "/manual",
                                  {"revision": self.room["revision"],
                                   "line_id": "rope-heard", "reading": "我听见了"})
        self.assertEqual(blocked, 409)
        self.assertIn("不能接", body["error"])
        # 已确认的 lamp-in 不能被迟到手选覆盖。
        blocked, _ = self.call(self.path + "/manual",
                               {"revision": self.room["revision"],
                                "line_id": "lamp-in", "reading": "灯还亮吗"})
        self.assertEqual(blocked, 409)

    def test_manual_then_normal_confirm_coexist_in_review(self):
        self.action("manual", line_id="lamp-in", reading="灯还亮吗")
        self.action("partner", line_id="rope-down")
        event = self.action("confirm", line_id="rope-heard", reading="我听见了")
        self.assertEqual(event["source"], "auto")
        entries = self.call(self.path + "/review")[1][0]["entries"]
        self.assertEqual([row["source"] for row in entries if row["kind"] == "actor"],
                         ["manual", "auto"])

    def test_manual_pick_stays_in_the_active_take_after_restart(self):
        self.action("manual", line_id="lamp-in", reading="灯还亮吗")
        self.action("restart")
        # 旧遍已封存；新一遍从场首开始，迟到手选只能写进当前遍。
        self.assertEqual(self.room["take"], 2)
        self.action("manual", line_id="lamp-in", reading="灯还亮吗")
        takes = self.call(self.path + "/review")[1]
        self.assertEqual([take["status"] for take in takes], ["archived", "active"])
        self.assertEqual(len(takes[0]["entries"]), 1)
        self.assertEqual(takes[0]["entries"][0]["source"], "manual")
        self.assertEqual(len(takes[1]["entries"]), 1)
        self.assertEqual(takes[1]["entries"][0]["source"], "manual")


if __name__ == "__main__":
    unittest.main()
