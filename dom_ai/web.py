"""One-page web app for talking to Kubla Khan.

    python3 -m dom_ai web [--port 8765] [--model PROFILE]

Serves on 127.0.0.1 only. Every API call must carry a per-run token that is
embedded in the page, so other websites open in the same browser can't use it.
Standard library only.
"""
from __future__ import annotations

import json
import secrets
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from . import store
from .llm import ModelError, get_profile, load_model
from .session import MODES, Session
from .space import KINK_SPACE_DIR, sub_display_name

PAGE = Path(__file__).resolve().parent / "web" / "index.html"
SPACES_DIR = KINK_SPACE_DIR / "spaces"
TEMPLATE = KINK_SPACE_DIR / "kink_space_template.json"
NEW_SUB = "__new__"
WELCOME_BACK_AFTER_S = 30 * 60   # resuming after a longer break: Kubla Khan greets her again


def list_spaces() -> list[dict]:
    out = []
    for p in sorted(SPACES_DIR.glob("*.json")):
        if p.name.startswith(".") or p.name.endswith("_answers.json"):
            continue
        try:
            space = json.loads(p.read_text())
        except ValueError:
            continue
        if "categories" in space:
            out.append({"id": p.name, "label": f"{sub_display_name(space)} ({p.name})"})
    out.append({"id": NEW_SUB, "label": "New SUB (blank KINK_SPACE)"})
    return out


class App:
    def __init__(self, profile: str | None):
        self.profile = profile
        self.token = secrets.token_urlsafe(24)
        self.sessions: dict[str, Session] = {}
        self.model_lock = threading.Lock()  # one model call at a time
        self.model = load_model(profile)

    def space_path(self, space_id: str) -> Path:
        if space_id == NEW_SUB:
            return TEMPLATE
        names = {s["id"] for s in list_spaces()}
        if space_id not in names:
            raise ValueError("unknown KINK_SPACE")
        return SPACES_DIR / space_id

    def start(self, space_id: str, mode: str) -> dict:
        sess = Session(self.space_path(space_id), model=self.model, profile=self.profile, mode=mode)
        self.sessions[sess.id] = sess
        return self._run(sess, sess.open)

    def message(self, sid: str, text: str) -> dict:
        sess = self._get(sid)
        return self._run(sess, lambda: sess.respond(text))

    def resume(self, sid: str) -> dict:
        """Load a saved session (or pick up one still in memory) and redraw it."""
        sess = self.sessions.get(sid)
        if sess is None:
            data = store.load_session(sid)
            sess = Session.restore(data, store.space_path_for(data), model=self.model, profile=self.profile)
            self.sessions[sess.id] = sess
        try:
            idle = time.time() - datetime.fromisoformat(sess.updated_at).timestamp()
        except ValueError:
            idle = 0
        greet = idle > WELCOME_BACK_AFTER_S and any(m.get("kind") == "dom" for m in sess.display)
        shown = len(sess.display)
        out = self._run(sess, sess.welcome_back if greet else (lambda: []))
        out["display"] = sess.display[:shown]
        out["events"] = [{"event": "resumed", "messages": shown, "greeted": greet}] + out["events"]
        return out

    def rename(self, sid: str, who: str, name: str) -> dict:
        sess = self._get(sid)
        with self.model_lock:
            if not sess.set_name(who, name, "manual"):
                raise ValueError("that name can't be used (empty, too long, or a forbidden word)")
            events = sess.log[-1:] + self._save(sess)
        return {"sub": sess.sub_name, "dom": sess.dom_name, "events": events, "saved": self._saved(sess)}

    def _get(self, sid: str) -> Session:
        sess = self.sessions.get(sid)
        if not sess:
            raise ValueError("unknown session; start a new one or resume a saved one")
        return sess

    def _save(self, sess: Session) -> list[dict]:
        """Write the KINK_SPACE (if it changed) and the conversation. Never raises: a failed
        save is reported in the events instead of losing her reply."""
        events = []
        try:
            ev = store.save_space(sess)
            if ev:
                events.append(ev)
        except OSError as e:
            events.append({"event": "save_error", "detail": f"KINK_SPACE: {e}"})
        try:
            store.save_session(sess)
        except OSError as e:
            events.append({"event": "save_error", "detail": f"conversation: {e}"})
        else:
            sess.saved_at = datetime.now().astimezone().isoformat(timespec="seconds")
        return events

    @staticmethod
    def _saved(sess: Session) -> dict:
        return {"at": getattr(sess, "saved_at", None), "space_file": sess.space_path.name,
                "space_written": not store.is_template(sess.space_path)}

    def _run(self, sess: Session, fn) -> dict:
        before = len(sess.log)
        t0 = time.monotonic()
        with self.model_lock:
            outs = fn()
            secs = round(time.monotonic() - t0, 1)
            if outs and sess.display and sess.display[-1]["kind"] == "dom":
                sess.display[-1]["seconds"] = secs
            events = sess.log[before:] + self._save(sess)
        return {
            "session": sess.id,
            "mode": sess.mode,
            "outputs": [{"kind": o.kind, "text": o.text} for o in outs],
            "events": events,
            "seconds": secs,
            "scene_ready": sess.scope.scene_ready,
            "sub": sess.sub_name,
            "dom": sess.dom_name,
            "dom_full": sess.space.get("dom", {}).get("name", "Kubla Khan"),
            "saved": self._saved(sess),
        }

    def status(self) -> dict:
        name, _ = get_profile(self.profile)
        ok, detail = self.model.health()
        return {"model": name, "ok": ok, "detail": detail}


def make_handler(app: App):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):  # keep the console quiet; nothing sensitive in logs
            pass

        def _send(self, code: int, body: bytes, ctype: str):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, code: int, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _authorized(self) -> bool:
            return secrets.compare_digest(self.headers.get("X-DomAI-Token", ""), app.token)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                html = PAGE.read_text().replace("__TOKEN__", app.token)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if not self._authorized():
                return self._json(403, {"error": "forbidden"})
            if self.path == "/api/spaces":
                return self._json(200, {"spaces": list_spaces(), "modes": list(MODES)})
            if self.path == "/api/status":
                return self._json(200, app.status())
            if self.path == "/api/sessions":
                return self._json(200, {"sessions": store.list_sessions()})
            return self._json(404, {"error": "not found"})

        def do_POST(self):
            if not self._authorized():
                return self._json(403, {"error": "forbidden"})
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > 100_000:
                    return self._json(413, {"error": "message too long"})
                body = json.loads(self.rfile.read(length) or b"{}")
                if self.path == "/api/start":
                    mode = body.get("mode", "play")
                    if mode not in MODES:
                        raise ValueError("unknown mode")
                    return self._json(200, app.start(body.get("space", ""), mode))
                if self.path == "/api/rename":
                    return self._json(200, app.rename(body.get("session", ""), str(body.get("who", "")),
                                                      str(body.get("name", ""))))
                if self.path == "/api/resume":
                    return self._json(200, app.resume(str(body.get("session", ""))))
                if self.path == "/api/message":
                    return self._json(200, app.message(body.get("session", ""), str(body.get("text", ""))))
                return self._json(404, {"error": "not found"})
            except (ValueError, KeyError) as e:
                return self._json(400, {"error": str(e)})
            except ModelError as e:
                return self._json(503, {"error": f"model: {e}"})

    return Handler


def run(port: int = 8765, profile: str | None = None) -> int:
    app = App(profile)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    print(f"Dominant AI web app: http://127.0.0.1:{port}/  (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
