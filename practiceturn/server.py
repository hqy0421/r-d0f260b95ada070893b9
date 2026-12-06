"""Local HTTP entry point for the rehearsal desk."""

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from urllib.parse import urlsplit

from .adapter import LocalAdapter
from .replay import cue_audio, find_event, review
from .script import Script
from .session import Conflict, Rehearsal
from .store import Store
from .persistence.production import ProductionStore
from .review.production import ProductionAPI


PACKAGE = Path(__file__).parent
ASSETS = {
    "/": ("index.html", "text/html"),
    "/app.js": ("app.js", "text/javascript"),
    "/style.css": ("style.css", "text/css"),
    "/production.js": ("production.js", "text/javascript"),
    "/stage.js": ("stage.js", "text/javascript"),
    "/props.js": ("props.js", "text/javascript"),
    "/calls.js": ("calls.js", "text/javascript"),
    "/reading.js": ("reading.js", "text/javascript"),
    "/loadin.js": ("loadin.js", "text/javascript"),
    "/camera.js": ("camera.js", "text/javascript"),
    "/production.css": ("production.css", "text/css"),
}
RECORDING_TYPES = {"audio/webm", "audio/ogg", "audio/mp4", "audio/wav"}
MAX_AUDIO = 2_000_000


def make_server(host, port, db_path, script_path=None, adapter=None):
    script = Script(Path(script_path) if script_path else PACKAGE / "data" / "show.json")
    rehearsal = Rehearsal(script, adapter if adapter is not None else LocalAdapter())
    store = Store(db_path)
    production = ProductionAPI(ProductionStore(store), script)

    class Handler(BaseHTTPRequestHandler):
        def send_bytes(self, status, body, mime):
            self.send_response(status)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", len(body))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def send_json(self, status, data):
            self.send_bytes(status, json.dumps(data, ensure_ascii=False).encode("utf-8"),
                            "application/json; charset=utf-8")

        def read_body(self, limit):
            count = int(self.headers.get("Content-Length", 0))
            if not 0 < count <= limit:
                raise ValueError("请求为空或体积超限。")
            return self.rfile.read(count)

        def read_json(self, limit=32_768):
            if self.headers.get_content_type() != "application/json":
                raise ValueError("需要 JSON 请求。")
            payload = json.loads(self.read_body(limit))
            if not isinstance(payload, dict):
                raise ValueError("需要 JSON 对象。")
            return payload

        def run_request(self, callback):
            try:
                callback(urlsplit(self.path).path)
            except Conflict as exc:
                self.send_json(409, {"error": str(exc)})
            except KeyError:
                self.send_json(404, {"error": "找不到该排练或录音。"})
            except (ValueError, TypeError) as exc:
                self.send_json(400, {"error": str(exc)})

        def do_GET(self):
            self.run_request(self.get_route)

        def do_POST(self):
            self.run_request(self.post_route)

        def get_route(self, path):
            if path in ASSETS:
                filename, mime = ASSETS[path]
                self.send_bytes(200, (PACKAGE / "web" / filename).read_bytes(), mime + "; charset=utf-8")
                return
            if path == "/api/script":
                self.send_json(200, script.public)
                return
            if production.dispatch(self, "GET", path):
                return
            parts = path.strip("/").split("/")
            if parts[:2] != ["api", "rooms"] or len(parts) < 3:
                raise KeyError(path)
            room_id = parts[2]
            if len(parts) == 3:
                self.send_json(200, rehearsal.view(store.get(room_id)))
            elif len(parts) == 4 and parts[3] == "review":
                room, audio_events = store.review_data(room_id)
                self.send_json(200, review(room, audio_events))
            elif len(parts) == 5 and parts[3] == "audio":
                event = find_event(store.get(room_id), parts[4])
                if event["kind"] == "partner":
                    self.send_bytes(200, cue_audio(event), "audio/wav")
                else:
                    mime, body = store.audio(room_id, parts[4])
                    self.send_bytes(200, body, mime)
            else:
                raise KeyError(path)

        def post_route(self, path):
            if production.dispatch(self, "POST", path):
                return
            parts = path.strip("/").split("/")
            if parts == ["api", "rooms"]:
                data = self.read_json()
                room = rehearsal.start(data.get("scene"), data.get("role"))
                store.add(room)
                self.send_json(201, rehearsal.view(room))
                return
            if parts[:2] != ["api", "rooms"] or len(parts) not in (4, 5):
                raise KeyError(path)
            room_id, action = parts[2:4]
            if len(parts) == 5:
                if action != "audio":
                    raise KeyError(path)
                mime = self.headers.get_content_type()
                if mime not in RECORDING_TYPES:
                    raise ValueError("录音格式需为 WebM、Ogg、MP4 或 WAV。")
                store.save_audio(room_id, parts[4], mime, self.read_body(MAX_AUDIO))
                self.send_json(200, {"saved": True})
                return
            data = self.read_json()
            if action == "suggest":
                room = store.get(room_id)
                if data.get("revision") != room["revision"]:
                    raise Conflict("排练已发生变化，请刷新当前状态。")
                self.send_json(200, rehearsal.suggest(room, data.get("reading")))
                return
            room, event = store.change(room_id, data.get("revision"),
                                       lambda room: rehearsal.apply(room, action, data))
            self.send_json(200, {"room": rehearsal.view(room), "event": event})

    return ThreadingHTTPServer((host, port), Handler)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--db", default="var/rehearsals.sqlite")
    args = parser.parse_args()
    with make_server(args.host, args.port, args.db) as server:
        print(f"PracticeTurn: http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
