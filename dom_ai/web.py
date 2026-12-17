"""One-page web app for talking to Kubla Khan.

    python3 -m dom_ai web [--port 8765] [--model PROFILE] [--space NAME]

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
from urllib.parse import parse_qs, urlsplit

from . import profile, settings, store
from .llm import ModelError, get_profile, load_model
from .session import MODES, Session
from .space import KINK_SPACE_DIR, build, catalog_items, rating_values, sub_display_name
from .speech import SpeechError, load_speech, spoken_text

WEB_DIR = Path(__file__).resolve().parent / "web"
PAGES = {"/": "index.html", "/index.html": "index.html", "/settings": "settings.html"}
ASSETS = {"/theme.css": "text/css", "/player.js": "text/javascript", "/ratings.js": "text/javascript",
          "/about.js": "text/javascript"}
MAX_NOTE = 1000   # characters in a note on the rating form
PREVIEW_TEXT = "Good evening. I've been looking forward to this. Take a slow breath, and tell me about your day."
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


def _opened(sess: Session) -> bool:
    """The DOM has said something (the first message can fail if the model isn't running)."""
    return any(m.get("kind") == "dom" for m in sess.display)


class App:
    def __init__(self, profile: str | None, default_space: str | None = None):
        self.profile = profile
        self.default_space = default_space   # KINK_SPACE selected when the page opens
        self.token = secrets.token_urlsafe(24)
        self.sessions: dict[str, Session] = {}
        self.model_lock = threading.Lock()  # one model call at a time
        self.model = load_model(profile)
        self.speech = load_speech()
        self.backed_up: set[Path] = set()   # KINK_SPACEs the Settings page has already backed up

    def space_path(self, space_id: str) -> Path:
        if space_id == NEW_SUB:
            return TEMPLATE
        names = {s["id"] for s in list_spaces()}
        if space_id not in names:
            raise ValueError("unknown KINK_SPACE")
        return SPACES_DIR / space_id

    def start(self, space_id: str, mode: str, auto: bool = False) -> dict:
        """A new conversation. auto: the page opened by itself and found no conversation to show.
        If it was reloaded during the opening message, use that conversation, not a second one."""
        path = self.space_path(space_id)
        if auto:
            with self.model_lock:   # wait for an opening message that's still being written
                live = [s for s in self.sessions.values() if s.space_path == path and _opened(s)]
            if live:
                return self.resume(max(live, key=lambda s: store.when(s.updated_at)).id)
        sess = Session(path, model=self.model, profile=self.profile, mode=mode)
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
        out = self._run(sess, lambda: [])   # waits for a reply still being written, then includes it
        out["display"] = list(sess.display)
        out["greet"] = self._should_greet(sess)
        out["events"] = [{"event": "resumed", "messages": len(sess.display)}] + out["events"]
        return out

    def welcome(self, sid: str) -> dict:
        """The welcome-back message after a long break. Separate from resume, so the page can show
        the conversation at once. Says nothing if it was already said (a second tab, a reload)."""
        sess = self._get(sid)
        return self._run(sess, lambda: sess.welcome_back() if self._should_greet(sess) else [])

    @staticmethod
    def _should_greet(sess: Session) -> bool:
        try:
            idle = time.time() - datetime.fromisoformat(sess.updated_at).timestamp()
        except ValueError:
            return False
        return idle > WELCOME_BACK_AFTER_S and _opened(sess)

    # -- the Settings page: names and the DOM's gender belong to a SUB, the voice to this machine --

    def _target(self, sid: str, space_id: str) -> Session | None:
        """Whose names and DOM the Settings page is showing: the open conversation, else the
        KINK_SPACE chosen on the main page. None for a new SUB who hasn't started yet."""
        if sid in self.sessions:
            return self.sessions[sid]
        if not space_id or space_id == NEW_SUB:
            return None
        path = self.space_path(space_id)
        live = [s for s in self.sessions.values() if s.space_path == path]
        if live:    # has the latest names and answers
            return max(live, key=lambda s: store.when(s.updated_at))
        return Session(path, model=self.model, profile=self.profile)

    def settings(self, sid: str = "", space_id: str = "") -> dict:
        sess = self._target(sid, space_id)
        gender = sess.dom_gender if sess else "male"
        about = {"sub": sess.sub_name, "dom": sess.dom_name, "dom_gender": gender,
                 "answers_to": sess.space.get("dom", {}).get("honorifics", {}).get("accepted", []),
                 "space_file": None if store.is_template(sess.space_path) else sess.space_path.name} if sess else None
        return {"speech": settings.speech_settings(self.speech, gender), "about": about}

    def change_settings(self, body: dict) -> dict:
        """One change: {"speech": {..}}, {"sub": name}, {"dom": name} or {"dom_gender": "male"|"female"},
        plus "session" and "space" saying whose."""
        sid, space_id = str(body.pop("session", "")), str(body.pop("space", ""))
        if len(body) != 1:
            raise ValueError("unknown setting")
        (key, value), = body.items()
        if key == "speech":
            sess = self._target(sid, space_id)
            settings.update_speech(self.speech, value, sess.dom_gender if sess else "male")
            return self.settings(sid, space_id)
        if key not in ("sub", "dom", "dom_gender") or not isinstance(value, str):
            raise ValueError("unknown setting")
        self._edit(sid, space_id, lambda sess: self._apply(sess, key, value))
        return self.settings(sid, space_id)

    def _edit(self, sid: str, space_id: str, change) -> None:
        """Make a change from the Settings page to a SUB's KINK_SPACE, and save it."""
        with self.model_lock:
            sess = self._target(sid, space_id)
            if sess is None:
                raise ValueError("start a session first")
            path = sess.space_path
            change(sess)
            if sess.id in self.sessions:
                failed = [e["detail"] for e in self._save(sess) if e["event"] == "save_error"]
            else:
                # A new Session for every change: back the file up once, not once per click.
                sess._backed_up = path in self.backed_up
                ev = store.save_space(sess)
                if ev and ev["event"] == "space_saved":
                    self.backed_up.add(path)
                failed = [ev["detail"]] if ev and ev["event"] == "save_error" else []
            # Other open conversations with the same SUB must not write the old values back later.
            for other in self.sessions.values():
                if other is not sess and other.space_path == path and not store.is_template(path):
                    dirty = other.space_dirty
                    try:
                        change(other)
                    except ValueError:
                        pass
                    other.space_dirty = dirty
        if failed:
            raise ValueError(failed[0])

    def about(self, sid: str = "", space_id: str = "") -> dict:
        """"About you and safety": her answers, which are blank, and kinks flagged for her health."""
        sess = self._target(sid, space_id)
        if sess is None:
            return {"fields": None}
        return {"fields": [{"key": k, "label": label, "kind": kind, "can_be_none": none} for k, label, kind, none in profile.FIELDS],
                "values": profile.read(sess.space), "none": [k for k in profile.NONE_ABLE if profile.is_none(sess.space, k)],
                "blank": profile.blank(sess.space), "name": sess.sub_name, "review": profile.review(sess.space),
                **self._readiness(sess)}

    def change_about(self, body: dict) -> dict:
        """{"key": question, "value": answer, or null for none} or {"review": {kink: aside|keep|undecided}},
        plus "session" and "space" saying whose."""
        sid, space_id = str(body.get("session", "")), str(body.get("space", ""))
        if "review" in body:
            if not isinstance(body["review"], dict):
                raise ValueError("bad choices")
            change = lambda space: profile.decide(space, body["review"])
        else:
            change = lambda space: profile.update(space, str(body.get("key", "")), body.get("value"))
        self._edit(sid, space_id, lambda s: s.apply_about(change))
        return self.about(sid, space_id)

    def ratings(self, sid: str = "", space_id: str = "") -> dict:
        """The rating form: topics, kinks and the answers so far. None for a new SUB who hasn't started yet."""
        sess = self._target(sid, space_id)
        if sess is None:
            return {"form": None}
        return {"form": build.form_data(sess.catalog, sess.space, sess.space_path), **self._readiness(sess)}

    @staticmethod
    def _readiness(sess: Session) -> dict:
        return {"ready": sess.scope.scene_ready, "missing": sess.scope.missing_for_scene}

    def change_ratings(self, body: dict) -> dict:
        """Answers that changed: {"gates": {topic: yes|no|later},
        "items": {kink: {receiving, giving, later, note}}}, plus "session" and "space" saying whose."""
        sid, space_id = str(body.get("session", "")), str(body.get("space", ""))
        sess = self._target(sid, space_id)
        if sess is None:
            raise ValueError("start a session first")
        gates, items = self._check_answers(sess.catalog, body.get("gates", {}), body.get("items", {}))
        self._edit(sid, space_id, lambda s: s.apply_ratings(gates, items, "the rating form"))
        sess = self._target(sid, space_id)
        return {"state": build.form_state(sess.space), "about": self.settings(sid, space_id)["about"], **self._readiness(sess)}

    @staticmethod
    def _check_answers(catalog: dict, gates, items) -> tuple[dict, dict]:
        topics, kinks, ratings = {c["id"] for c in catalog["categories"]}, catalog_items(catalog), list(rating_values(catalog))
        if not isinstance(gates, dict) or not isinstance(items, dict):
            raise ValueError("bad answers")
        for cid, answer in gates.items():
            if cid not in topics or answer not in ("yes", "no", "later"):
                raise ValueError("unknown topic or answer")
        for iid, a in items.items():
            if iid not in kinks or not isinstance(a, dict) or set(a) - {"receiving", "giving", "later", "note"}:
                raise ValueError("unknown kink or answer")
            if any(k in a and a[k] not in ratings for k in ("receiving", "giving")) or type(a.get("later", False)) is not bool:
                raise ValueError("unknown rating")
            if not isinstance(a.get("note", ""), str) or len(a.get("note", "")) > MAX_NOTE:
                raise ValueError(f"a note can be at most {MAX_NOTE} characters")
        return gates, items

    @staticmethod
    def _apply(sess: Session, key: str, value: str) -> None:
        if key == "dom_gender":
            sess.set_dom_gender(value, "settings")
        elif not sess.set_name(key, value, "settings"):
            raise ValueError("that name can't be used (empty, too long, or a forbidden word)")

    def preview(self, voice: str, speed) -> bytes:
        return self.speech.synthesize(PREVIEW_TEXT, voice, settings.check_speed(speed))

    def speak(self, sid: str, n) -> bytes | None:
        """Audio for message number n of the conversation, or None if it has nothing to read aloud.
        Takes a number, not text: only messages that passed the safety checks can be spoken."""
        sess = self._get(sid)
        shown = sess.display
        if type(n) is not int or not 0 <= n < len(shown) or shown[n]["kind"] not in ("dom", "safety"):
            raise ValueError("no such message to speak")
        text = spoken_text(shown[n]["text"])
        if not text:
            return None
        cfg = settings.speech_settings(self.speech, sess.dom_gender)
        return self.speech.synthesize(text, cfg["voice"], cfg["speed"])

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
        # Each output's number in the conversation (app notices aren't part of it).
        first = len(sess.display) - sum(o.kind != "notice" for o in outs)
        numbered = []
        for o in outs:
            numbered.append({"kind": o.kind, "text": o.text, "n": None if o.kind == "notice" else first})
            first += o.kind != "notice"
        return {
            "session": sess.id,
            "mode": sess.mode,
            "outputs": numbered,
            "events": events,
            "seconds": secs,
            "scene_ready": sess.scope.scene_ready,
            "sub": sess.sub_name,
            "dom": sess.dom_name,
            "dom_gender": sess.dom_gender,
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
            try:
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass   # the page stopped waiting: a reload, or speech that was cut off

        def _json(self, code: int, obj):
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json; charset=utf-8")

        def _authorized(self) -> bool:
            return secrets.compare_digest(self.headers.get("X-DomAI-Token", ""), app.token)

        def do_GET(self):
            if self.path in ASSETS:
                return self._send(200, (WEB_DIR / self.path[1:]).read_bytes(), ASSETS[self.path] + "; charset=utf-8")
            url = urlsplit(self.path)
            if url.path in PAGES:
                html = (WEB_DIR / PAGES[url.path]).read_text().replace("__TOKEN__", app.token)
                return self._send(200, html.encode(), "text/html; charset=utf-8")
            if not self._authorized():
                return self._json(403, {"error": "forbidden"})
            if self.path == "/api/spaces":
                return self._json(200, {"spaces": list_spaces(), "modes": list(MODES),
                                        "default": app.default_space})
            if self.path == "/api/status":
                return self._json(200, app.status())
            if url.path in ("/api/settings", "/api/ratings", "/api/about"):
                q = parse_qs(url.query)
                read = {"/api/settings": app.settings, "/api/ratings": app.ratings, "/api/about": app.about}[url.path]
                try:
                    return self._json(200, read(q.get("session", [""])[0], q.get("space", [""])[0]))
                except ValueError as e:
                    return self._json(400, {"error": str(e)})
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
                    return self._json(200, app.start(body.get("space", ""), mode, body.get("auto") is True))
                if self.path == "/api/settings":
                    return self._json(200, app.change_settings(body))
                if self.path == "/api/ratings":
                    return self._json(200, app.change_ratings(body))
                if self.path == "/api/about":
                    return self._json(200, app.change_about(body))
                if self.path == "/api/preview":
                    return self._send(200, app.preview(str(body.get("voice", "")), body.get("speed", 1.0)), "audio/wav")
                if self.path == "/api/speak":
                    audio = app.speak(str(body.get("session", "")), body.get("n"))
                    return self._send(200, audio, "audio/wav") if audio else self._send(204, b"", "audio/wav")
                if self.path == "/api/resume":
                    return self._json(200, app.resume(str(body.get("session", ""))))
                if self.path == "/api/welcome":
                    return self._json(200, app.welcome(str(body.get("session", ""))))
                if self.path == "/api/message":
                    return self._json(200, app.message(body.get("session", ""), str(body.get("text", ""))))
                return self._json(404, {"error": "not found"})
            except (ValueError, KeyError) as e:
                return self._json(400, {"error": str(e)})
            except SpeechError as e:
                return self._json(503, {"error": f"speech: {e}"})
            except ModelError as e:
                return self._json(503, {"error": f"model: {e}"})

    return Handler


def find_space(name: str) -> str | None:
    """'grasshopper' or 'grasshopper.json' -> the id of that KINK_SPACE, or None if there isn't one."""
    wanted = name.lower().removesuffix(".json") + ".json"
    return next((s["id"] for s in list_spaces() if s["id"].lower() == wanted), None)


def run(port: int = 8765, profile: str | None = None, space: str | None = None) -> int:
    default = find_space(space) if space else None
    if space and not default:
        print(f"No KINK_SPACE named {space!r} in {SPACES_DIR}; choose one on the page.", flush=True)
    app = App(profile, default)
    server = ThreadingHTTPServer(("127.0.0.1", port), make_handler(app))
    print(f"Dominant AI web app: http://127.0.0.1:{port}/  (Ctrl-C to stop)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0
