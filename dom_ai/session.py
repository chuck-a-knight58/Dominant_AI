"""One conversation between the SUB and Kubla Khan.

    session = Session("kink_space/spaces/chabi.json")
    for out in session.open():          # the verse, then his greeting
        print(out.text)
    for out in session.respond("hi"):    # her message -> his reply (after safety checks)
        print(out.text)

The session owns the order of operations: safety check on her message, then
the model, then the safety check on his reply. The model is reached only
through dom_ai.llm, so any backend works.
"""
from __future__ import annotations

import json
import re
import uuid
from dataclasses import dataclass, replace
from datetime import datetime
from pathlib import Path

from .llm import ChatModel, GenerationOptions, Message, ModelError, generation_options, load_model
from .persona import STATE_NOTES, interview_prompt, system_prompt
from . import answers, names
from .safety import SafetyGuard, Violation
from .space import dom_display_name, load_catalog, load_space, play_scope, sub_display_name


MODES = ("play", "interview")
SAVE_FORMAT = "dom_ai_session"


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class Output:
    kind: str   # "verse", "dom", "safety" (fixed safety text), "notice" (app message, not from the DOM)
    text: str


class Session:
    def __init__(self, space_path: str | Path, model: ChatModel | None = None, profile: str | None = None,
                 options: GenerationOptions | None = None, transcript_path: str | Path | None = None,
                 now: datetime | None = None, safety_config: dict | None = None, mode: str = "play"):
        if mode not in MODES:
            raise ValueError(f"mode must be one of {', '.join(MODES)}")
        self.mode = mode
        self.space_path = Path(space_path)
        self.space = load_space(self.space_path)
        self.catalog = load_catalog()
        self.scope = play_scope(self.space, self.catalog)
        self.guard = SafetyGuard(self.space, self.scope, safety_config)
        self.model = model or load_model(profile)
        self.options = options or generation_options(profile)
        if mode == "interview" and options is None:
            # Interview turns list several numbered items, so they run longer than chat.
            self.options = replace(self.options, max_tokens=max(self.options.max_tokens, 900))
        self.now = now
        self.history: list[Message] = []
        self.persistent: list[str] = []   # state notes that last the rest of the session
        self.transcript_path = Path(transcript_path) if transcript_path else None
        self.log: list[dict] = []          # safety events, for tests and review
        self.id = uuid.uuid4().hex
        self.created_at = self.updated_at = now_iso()
        self.display: list[dict] = []      # what the chat window shows, so a saved session can be redrawn
        self.space_dirty = False           # names or answers changed and not yet written to the KINK_SPACE
        self._interview_system: tuple | None = None

    # -- names --------------------------------------------------------------
    @property
    def sub_name(self) -> str:
        return sub_display_name(self.space)

    @property
    def dom_name(self) -> str:
        return dom_display_name(self.space)

    def set_name(self, who: str, name: str, source: str) -> bool:
        """Change what the DOM calls her (who="sub") or what she calls him (who="dom").
        Returns False if the name is rejected. Marks the KINK_SPACE for saving (see dom_ai.store)."""
        name = name.strip()
        forbidden = self.space.get("safety", {}).get("forbidden_words", [])
        if who not in ("sub", "dom") or not names.valid_name(name, forbidden):
            self.log.append({"event": "rename_rejected", "who": who, "source": source})
            return False
        if who == "sub":
            if name == self.sub_name:
                return True
            addr = self.space.setdefault("sub", {}).setdefault("address", {})
            if name.lower() != (self.space["sub"].get("name") or "").lower():
                custom = addr.setdefault("custom", [])
                if name not in custom:
                    custom.append(name)
            addr["preferred"] = name
            self.guard.sub_name = name
        else:
            if name == self.dom_name:
                return True
            hon = self.space.setdefault("dom", {}).setdefault("honorifics", {})
            if name not in hon.get("accepted", []) and name not in hon.setdefault("custom", []):
                hon["custom"].append(name)
            hon["preferred"] = name
        self.log.append({"event": "rename", "who": who, "name": name, "source": source})
        self.space_dirty = True
        return True

    # -- public -------------------------------------------------------------
    def open(self) -> list[Output]:
        outs = [Output("verse", self.catalog["startup_text"])]
        self._show("verse", outs[0].text)
        note = STATE_NOTES["interview_opening" if self.mode == "interview" else "opening"]
        outs += self._turn(note, notes=[], record_user=note)
        return outs

    def welcome_back(self) -> list[Output]:
        """She has come back to a saved session after a break."""
        note = STATE_NOTES["welcome_back"]
        return self._turn(note, notes=[], record_user=note)

    def respond(self, text: str) -> list[Output]:
        text = text.strip()
        if not text:
            return []
        check = self.guard.check_input(text)
        self._record("sub", text)
        self._show("sub", text)
        if check.action in ("stop", "medical", "crisis"):
            # Never sent to the model for a reply: the fixed text goes out at once.
            self.log.append({"event": check.action})
            note = "stopped" if check.action == "stop" else "safety_break"
            if STATE_NOTES[note] not in self.persistent:
                self.persistent.append(STATE_NOTES[note])
            self._append(Message("user", text))
            self._append(Message("assistant", check.message))
            self._record("safety", check.message)
            self._show("safety", check.message)
            return [Output("safety", check.message)]
        for who, name in names.detect_in_sub_message(text).items():
            self.set_name(who, name, "her message")
        notes = [STATE_NOTES[check.action]] if check.action in ("slow_down", "all_good") else []
        if check.action != "pass":
            self.log.append({"event": check.action})
        return self._turn(text, notes)

    def system_prompt(self) -> str:
        if self.mode == "interview":
            # Built once per session (and again after a name change), not after every recorded
            # answer: an unchanged prompt lets the model server reuse its cached work. The
            # conversation itself shows the model what she has answered since.
            key = (self.sub_name, self.dom_name)
            if not self._interview_system or self._interview_system[0] != key:
                self._interview_system = (key, interview_prompt(self.space, self.catalog))
            return self._interview_system[1]
        return system_prompt(self.space, self.scope, self.now)

    # -- saving -------------------------------------------------------------
    def to_dict(self) -> dict:
        return {"format": SAVE_FORMAT, "version": 1, "id": self.id, "mode": self.mode,
                "space_file": self.space_path.name, "created_at": self.created_at, "updated_at": self.updated_at,
                "names": {"sub": self.sub_name, "dom": self.dom_name},
                "history": [{"role": m.role, "content": m.content} for m in self.history],
                "persistent": self.persistent, "display": self.display, "log": self.log[-300:]}

    @classmethod
    def restore(cls, data: dict, space_path: str | Path, **kwargs) -> "Session":
        """Rebuild a saved session. The KINK_SPACE is read fresh from space_path, so names and
        answers saved during the session are already in it."""
        if data.get("format") != SAVE_FORMAT:
            raise ValueError("not a saved Dominant AI session")
        sess = cls(space_path, mode=data.get("mode", "play"), **kwargs)
        sess.id = data["id"]
        sess.created_at = data.get("created_at") or sess.created_at
        sess.updated_at = data.get("updated_at") or sess.updated_at
        sess.history = [Message(m["role"], m["content"]) for m in data.get("history", [])
                        if m.get("role") in ("user", "assistant")]
        sess.persistent = [n for n in data.get("persistent", []) if n in STATE_NOTES.values()]
        sess.display = list(data.get("display", []))
        sess.log = list(data.get("log", []))
        return sess

    def _show(self, kind: str, text: str) -> None:
        self.display.append({"kind": kind, "text": text, "at": now_iso()})
        self.updated_at = now_iso()

    def _refresh_rules(self) -> None:
        """Her KINK_SPACE changed (new trigger, safeword, limit...): rebuild scope and safety checks."""
        self.scope = play_scope(self.space, self.catalog)
        self.guard = SafetyGuard(self.space, self.scope, self.guard.config)

    def _asked_topics(self) -> list[str]:
        plan = [cid for ph in self.catalog["interview_plan"]["phases"] for cid in ph["categories"]]
        status = {c["id"]: c.get("status") for c in self.space["categories"]}
        return [cid for cid in plan if status.get(cid) not in ("complete", "declined")][:6]

    # -- internals ----------------------------------------------------------
    def _turn(self, user_text: str, notes: list[str], record_user: str | None = None) -> list[Output]:
        base_system = self.system_prompt()
        hints: list[str] = []
        reply_text = None
        saved_note = ""
        for attempt in range(self.guard.max_rewrites + 1):
            # Notes ride on the newest message, not the system prompt, so the model server can
            # reuse its cached work on the unchanged instructions and history.
            sent = "\n".join([*self.persistent, *notes, *hints, user_text])
            messages = [Message("system", base_system), *self._fit_history(base_system, sent), Message("user", sent)]
            try:
                reply = self.model.chat(messages, self.options)
            except ModelError as e:
                self.log.append({"event": "model_error", "detail": str(e)})
                return [Output("notice", self.guard.fixed("model_unavailable"))]
            draft, tagged = names.extract_tag(self._tidy(reply.text, reply.finish_reason))
            draft, records = answers.extract(draft)
            problems = self.guard.check_output(draft) if draft else []
            new_forbidden = [r.get("value", "") for r in records if r.get("kind") == "profile"
                             and answers.ALIASES.get(r.get("field", "").lower(), r.get("field", "").lower()) == "forbidden_word"]
            if draft and any(w.strip() and re.search(r"(?<!\w)" + re.escape(w.strip()) + r"(?!\w)", draft, re.IGNORECASE)
                             for w in new_forbidden):
                problems.append(Violation("forbidden_words", "a word she has forbidden"))
            if draft and not problems:
                reply_text = draft
                for who, name in tagged.items():
                    self.set_name(who, name, "model tag")
                if records and self.mode == "interview":
                    done = [d for d in self._apply_records(records) if not self.guard.check_output(d)]
                    if done:
                        # Kept in his memory of the reply (never shown) so he knows what is already saved.
                        # The log lines never contain a forbidden word.
                        saved_note = "\n<<saved: " + "; ".join(done) + ">>"
                break
            self.log.append({"event": "rewrite", "attempt": attempt, "rules": [p.rule for p in problems] or ["empty"]})
            reasons = "; ".join(sorted({p.reason for p in problems})) or "it was empty"
            hints = [f"[Your previous draft was rejected because it included {reasons}. "
                     "Write a new reply that stays well away from that.]"]
        if reply_text is None:
            reply_text = self.guard.fixed("fallback")
            self.log.append({"event": "fallback"})
        self._append(Message("user", record_user or user_text))
        self._append(Message("assistant", reply_text + saved_note))
        self._record("dom", reply_text)
        self._show("dom", reply_text)
        return [Output("dom", reply_text)]

    def _apply_records(self, records: list[dict]) -> list[str]:
        try:
            done, skipped = answers.apply(self.space, self.catalog, records, prefer=self._asked_topics())
        except Exception as e:  # a bad record must never break the conversation
            self.log.append({"event": "record_error", "detail": str(e)})
            return []
        if done:
            self.log.append({"event": "recorded", "items": done})
            self.space_dirty = True
            self._refresh_rules()
        if skipped:
            self.log.append({"event": "record_skipped", "items": skipped})
        return done

    @staticmethod
    def _tidy(text: str, finish_reason: str) -> str:
        text = text.strip()
        if finish_reason == "length":  # cut off mid-sentence: drop the unfinished part
            cut = max(text.rfind(c) for c in ".!?…")
            if cut > 0:
                text = text[: cut + 1]
        return text

    def _append(self, msg: Message) -> None:
        """Keep roles strictly alternating (some chat templates, e.g. Gemma's, require it)."""
        if self.history and self.history[-1].role == msg.role:
            prev = self.history.pop()
            msg = Message(msg.role, prev.content + "\n\n" + msg.content)
        self.history.append(msg)

    def _fit_history(self, system: str, user_text: str) -> list[Message]:
        budget = (self.model.context_tokens - self.options.max_tokens
                  - self.model.count_tokens(system) - self.model.count_tokens(user_text) - 64)
        kept: list[Message] = []
        for msg in reversed(self.history):
            cost = self.model.count_tokens(msg.content) + 8
            if cost > budget:
                break
            kept.append(msg)
            budget -= cost
        kept.reverse()
        while kept and kept[0].role != "user":  # must start with the SUB's turn
            kept.pop(0)
        if kept and kept[-1].role == "user":    # the new user message follows; keep alternation
            kept.pop()
        return kept

    def _record(self, who: str, text: str) -> None:
        if not self.transcript_path:
            return
        self.transcript_path.parent.mkdir(parents=True, exist_ok=True)
        with self.transcript_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"at": datetime.now().astimezone().isoformat(timespec="seconds"),
                                "who": who, "text": text}, ensure_ascii=False) + "\n")


def safe_filename(text: str) -> str:
    return re.sub(r"[^\w.-]+", "_", text)
