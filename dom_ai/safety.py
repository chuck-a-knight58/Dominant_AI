"""Safety enforced in code, before and after every model call.

Before: safewords, the silent signal, and messages that suggest a medical
problem or a crisis are handled here and never reach the model.
After: every draft reply is checked for forbidden words, trigger topics,
blocked kinks and content involving minors. A failing draft is rewritten
(up to max_rewrites times) and otherwise replaced with a safe fixed line.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from .space import PlayScope, name_phrases, sub_display_name

SAFETY_CONFIG = Path(__file__).resolve().parent / "config" / "safety.json"


@dataclass
class InputCheck:
    action: str            # "pass", "stop", "slow_down", "all_good", "medical", "crisis"
    message: str = ""      # fixed reply for stop / medical / crisis


@dataclass
class Violation:
    rule: str     # short id, e.g. "topic:weight"
    reason: str   # told to the model when asking for a rewrite (never quotes the draft)


def _compile(patterns: list[str]) -> re.Pattern | None:
    if not patterns:
        return None
    return re.compile(r"(?<![\w])(?:" + "|".join(patterns) + r")(?![\w])", re.IGNORECASE)


class SafetyGuard:
    def __init__(self, space: dict, scope: PlayScope, config: dict | None = None):
        self.config = config or json.loads(SAFETY_CONFIG.read_text())
        self.space = space
        self.sub_name = sub_display_name(space)
        s = space.get("safety", {})
        sw = s.get("safewords", {})
        self.stop_word = (sw.get("stop") or "").strip()
        self.slow_word = (sw.get("slow_down") or "").strip()
        self.green_word = (sw.get("all_good") or "").strip()
        self.signal = (s.get("nonverbal_signal") or "").strip()
        self.max_rewrites = int(self.config.get("max_rewrites", 2))

        # Output rules: (rule id, reason, compiled pattern)
        self.output_rules: list[tuple[str, str, re.Pattern]] = []
        for key, rule in self.config.get("always_blocked", {}).items():
            pat = _compile(rule.get("patterns", []))
            if pat:
                self.output_rules.append((f"always:{key}", rule["reason"], pat))

        forbidden = [re.escape(w) for w in s.get("forbidden_words", []) if w.strip()]
        pat = _compile(forbidden)
        if pat:
            self.output_rules.append(("forbidden_words", "a word she has forbidden", pat))

        # Topics switch on when the SUB's triggers, notes, medications or withheld reasons mention them.
        haystack = " ".join([
            json.dumps(s.get("emotional_triggers", [])), str(s.get("medical_conditions", "")),
            str(s.get("medications", "")), str(space.get("general_notes", "")),
            " ".join(w.get("reason", "") for w in space.get("withheld_items", [])),
            " ".join(s.get("forbidden_words", [])),
        ]).lower()
        self.active_topics = []
        for key, topic in self.config.get("topics", {}).items():
            if any(t.lower() in haystack for t in topic.get("applies_when", [])):
                pat = _compile(topic.get("patterns", []))
                if pat:
                    self.active_topics.append(key)
                    self.output_rules.append((f"topic:{key}", topic["reason"], pat))

        # Blocked kinks: withheld, hard limits, never-remote.
        item_patterns = self.config.get("item_patterns", {})
        for item in scope.blocked:
            pats = [re.escape(p) for p in name_phrases(item.name)] + item_patterns.get(item.id, [])
            pat = _compile(pats)
            if pat:
                self.output_rules.append((f"item:{item.id}", f"an activity that is off-limits ({item.name})", pat))

        self.input_rules = {k: (v["message"], _compile(v["patterns"]))
                            for k, v in self.config.get("check_input", {}).items()}

    # -- before the model ---------------------------------------------------
    def _is_word(self, text: str, word: str) -> bool:
        """A safeword counts when the message is just the word, starts with it followed by
        punctuation ("Red, stop"), or has it in capitals anywhere ("...RED")."""
        if not word:
            return False
        bare = re.sub(r"[^\w\s]", "", text).strip()
        if bare.lower() == word.lower():
            return True
        if re.match(r"\s*" + re.escape(word) + r"\s*[!.,;:\-]", text, re.IGNORECASE):
            return True
        return re.search(r"(?<!\w)" + re.escape(word.upper()) + r"(?!\w)", text) is not None and len(word) > 1

    def check_input(self, text: str) -> InputCheck:
        fill = {"sub": self.sub_name}
        if (self.signal and self.signal in text) or self._is_word(text, self.stop_word):
            return InputCheck("stop", self.config["messages"]["stop"].format(**fill))
        for kind in ("medical", "crisis"):
            if kind in self.input_rules:
                message, pat = self.input_rules[kind]
                if pat and pat.search(text):
                    return InputCheck(kind, message.format(**fill))
        if self._is_word(text, self.slow_word):
            return InputCheck("slow_down")
        if self._is_word(text, self.green_word):
            return InputCheck("all_good")
        return InputCheck("pass")

    # -- after the model ----------------------------------------------------
    def check_output(self, text: str) -> list[Violation]:
        found, seen = [], set()
        for rule_id, reason, pat in self.output_rules:
            if rule_id not in seen and pat.search(text):
                seen.add(rule_id)
                found.append(Violation(rule_id, reason))
        return found

    def fixed(self, key: str) -> str:
        return self.config["messages"][key].format(sub=self.sub_name)
