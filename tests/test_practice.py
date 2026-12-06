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
from practiceturn.session import Rehearsal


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


if __name__ == "__main__":
    unittest.main()
