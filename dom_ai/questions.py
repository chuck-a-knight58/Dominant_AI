"""Which unanswered question the DOM should raise next, and when.

The app decides, not the model: every so often in ordinary conversation it adds a
note to her message telling the DOM to ask one thing. If the last few messages read
like a scene, or he holds off himself, the app tries again a few messages later. A question that was
asked isn't raised again in the same conversation for a day.
"""
from __future__ import annotations

import re
import time

from . import profile

FIRST_AFTER = 4          # her messages before the first question in a conversation
EVERY = 8                # her messages between questions
RETRY = 3                # ... after he held off (a scene, say)
ASK_AGAIN_S = 24 * 3600

# In order of importance: (key, field the answer is recorded under, what to ask, how to spot that it came up).
# No field: it can't be answered in the conversation, so he points her to the Settings page.
QUESTIONS = [
    ("nonverbal_signal", "silent_signal", "a silent stop signal, such as 🛑", r"signal"),
    ("aftercare_preferences", "aftercare", "what she needs for aftercare", r"aftercare|after (a|our|the) scene"),
    ("medical_conditions", "medical", "any medical conditions", r"medical|health|condition"),
    ("medications", "medication", "any medication she takes", r"medicat|medicine"),
    ("allergies", "allergy", "any allergies", r"allerg"),
    ("emotional_triggers", "trigger", "any topics that upset her and should be avoided", r"trigger|upset|avoid"),
    ("mental_health_notes", "mental_health", "anything about her mental health you should know", r"mental|emotional"),
    ("phobias", "phobia", "any phobias or strong fears", r"phobia|fear|afraid|scare"),
    ("forbidden_words", "forbidden_word", "any words you must never use", r"\bwords?\b"),
    ("health_review", None, "kinks flagged for her health are waiting for her to choose Set aside or Keep", r"settings|health"),
    ("experience_level", "experience", "how experienced she is", r"experience"),
    ("pronouns", "pronouns", "her pronouns", r"pronoun"),
    ("timezone", "timezone", "which timezone she is in", r"time ?zone|what time|where (do|are) you"),
    ("privacy_constraints", "privacy", "whether anyone else might see her messages", r"priva|anyone|see (your|our|these)"),
    ("body_part_words", "body_words", "which words she likes for parts of her body", r"\bwords?\b|call your"),
    ("name_use", None, "whether the name you call her is fine anywhere or private only", r"settings|name"),
    ("rating_form", None, "topics on her rating form still need answers", r"settings|form"),
]
BY_KEY = {q[0]: q for q in QUESTIONS}


# Signs that a scene is going on. A false alarm only delays a question by a few messages.
SCENE = re.compile(
    r"\b(kneel(s|ing)?|knees|strip|undress|naked|nude|spread your|touch(ing)? (yourself|myself)|strok(e|es|ing)|edg(e|es|ing)|orgasms?|"
    r"cum(ming)?|climax|moan(s|ing)?|aroused|wet for|hard for|restrain(ed|ts)?|tied|bound|cuffs?|blindfold(ed)?|gag(ged)?|collar|leash|"
    r"spank(s|ed|ing)?|paddle|flog(ger)?|punish(ed|ment)?|crawl(ing)?|in position|positioned|don'?t move|hold still|stay still|obey|"
    r"next (command|order|instruction)|scene has (started|begun)|(begin|start|continue) (the|our|this) scene)\b", re.IGNORECASE)


def in_scene(recent: list[str]) -> bool:
    return any(SCENE.search(t) for t in recent)


def unanswered(space: dict) -> list[str]:
    open_ = set(profile.blank(space))
    if profile.undecided(space):
        open_.add("health_review")
    if any(c.get("status") in ("not_started", "in_progress") for c in space["categories"]):
        open_.add("rating_form")
    return [key for key, *_ in QUESTIONS if key in open_]


def came_up(key: str, text: str) -> bool:
    """Is this text about that question?"""
    return re.search(BY_KEY[key][3], text, re.IGNORECASE) is not None


def plain_no(text: str) -> bool:
    """"No", "None, Sir", "No, nothing like that": a clear answer, but not "no, not now" or "no idea"."""
    words = re.findall(r"[a-z']+", text.lower())
    return (0 < len(words) <= 6 and words[0] in ("no", "none", "nope", "nothing")
            and not set(words) & {"but", "except", "now", "later", "yet", "idea", "comment", "rather", "say", "tell", "way", "just", "please"})


class Asker:
    """Keeps the pace for one conversation. Saved with it."""

    def __init__(self, data: dict | None = None):
        data = data if isinstance(data, dict) else {}
        self.wait = int(data.get("wait", FIRST_AFTER))     # her messages still to go before the next question
        self.asked = {k: float(v) for k, v in (data.get("asked") or {}).items() if k in BY_KEY}
        self.pending = data.get("pending") if data.get("pending") in BY_KEY else None   # asked in his last reply

    def to_dict(self) -> dict:
        return {"wait": self.wait, "asked": self.asked, "pending": self.pending}

    def hold(self) -> None:
        """A safeword or a safety break: leave her in peace for a while."""
        self.wait, self.pending = EVERY, None

    def due(self, space: dict) -> str | None:
        """Called once for each of her messages."""
        self.wait -= 1
        if self.wait >= 0:
            return None
        now = time.time()
        return next((k for k in unanswered(space) if now - self.asked.get(k, 0) > ASK_AGAIN_S), None)

    def after_reply(self, key: str | None, reply: str) -> None:
        self.pending = None
        if key is None:
            return
        if came_up(key, reply):
            self.asked[key] = time.time()
            self.pending = key if BY_KEY[key][1] else None
            self.wait = EVERY
        else:
            self.wait = RETRY


def ask_note(key: str) -> str:
    _, field, what, _ = BY_KEY[key]
    calm = ("[App: one thing is still open. If you are in the middle of a scene, or she is upset, ignore this note. Otherwise answer "
            "her message first, then, in your own voice and in one sentence, ")
    if field:
        return calm + f"ask her about {what}. Ask only that. \"None\" or \"later\" are fine answers.]"
    return calm + f"remind her that {what}, and that she can do it on the Settings page. Don't press her.]"


def answer_note(key: str) -> str:
    _, field, what, _ = BY_KEY[key]
    return (f"[App: you just asked her about {what}. If this message answers that, add its <<profile field=\"{field}\" value=\"...\">> "
            "line (value \"none\" if there is nothing). If she would rather not say, accept that and move on.]")
