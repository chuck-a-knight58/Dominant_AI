"""What the SUB has said about herself and her safety, and what follows from it.

The Settings page ("About you and safety") reads and changes these answers here;
the interview and ordinary conversation record them through dom_ai.answers.
"Nothing to report" is recorded too (safety.none_reported), because a blank
only means nobody has asked yet.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from zoneinfo import available_timezones

HEALTH_RISKS = Path(__file__).resolve().parent / "config" / "health_risks.json"

# key, label, kind, can she answer "none"?
FIELDS = [
    ("nonverbal_signal", "Silent stop signal", "text", False),
    ("aftercare_preferences", "Aftercare", "long", False),
    ("allergies", "Allergies", "list", True),
    ("medical_conditions", "Medical conditions", "long", True),
    ("medications", "Medications", "long", True),
    ("mental_health_notes", "Mental health notes", "long", True),
    ("phobias", "Phobias", "list", True),
    ("emotional_triggers", "Triggers", "list", True),
    ("forbidden_words", "Words the Dom must never use", "list", True),
    ("stop", "Stop word", "text", False),
    ("slow_down", "Slow-down word", "text", False),
    ("all_good", "All-good word", "text", False),
    ("pronouns", "Pronouns", "text", False),
    ("timezone", "Timezone", "timezone", False),
    ("experience_level", "Experience", "choice", False),
    ("body_part_words", "Words for body parts", "long", False),
    ("privacy_constraints", "Privacy", "long", False),
    ("name_use", "The name the Dom calls you", "choice", False),
]
KIND = {key: kind for key, _, kind, _ in FIELDS}
LABEL = {key: label for key, label, _, _ in FIELDS}
NONE_ABLE = {key for key, _, _, none in FIELDS if none}
HEALTH_KEYS = ("allergies", "medical_conditions", "medications", "mental_health_notes", "phobias", "emotional_triggers")
CHOICES = {"experience_level": ["new", "some", "experienced"], "name_use": ["public", "private"]}
SAFEWORDS = ("stop", "slow_down", "all_good")
MAX_TEXT, MAX_LINES = 600, 40

US_ZONES = {"eastern": "America/New_York", "est": "America/New_York", "edt": "America/New_York", "et": "America/New_York",
            "central": "America/Chicago", "cst": "America/Chicago", "cdt": "America/Chicago",
            "mountain": "America/Denver", "mst": "America/Denver", "mdt": "America/Denver",
            "pacific": "America/Los_Angeles", "pst": "America/Los_Angeles", "pdt": "America/Los_Angeles"}


def timezone(value: str) -> str | None:
    """'Denver', 'Eastern (EST)' or 'america/denver' -> a zone name, or None if it isn't clear."""
    squash = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    zones = available_timezones()
    us = {US_ZONES[w] for w in re.findall(r"[a-z]+", value.lower()) if w in US_ZONES}
    if value in zones and "/" in value:
        return value
    if len(us) == 1:
        return us.pop()
    hits = sorted(z for z in zones if squash(value) in (squash(z), squash(z.split("/")[-1])))
    return hits[0] if hits and len({h.split("/")[-1] for h in hits}) == 1 else None


def signal(value: str) -> str:
    """The app looks for the signal in what she types, so "a stop sign emoji" has to become the emoji."""
    return "🛑" if "🛑" in value or re.search(r"\bstop[- ]?sign\b", value, re.IGNORECASE) else value.strip()


def _where(space: dict, key: str) -> tuple[dict, str]:
    safety = space.setdefault("safety", {})
    if key in SAFEWORDS:
        return safety.setdefault("safewords", {}), key
    return (space.setdefault("sub", {}) if key in ("pronouns", "timezone") else safety), key


def is_none(space: dict, key: str) -> bool:
    return key in space.get("safety", {}).get("none_reported", [])


def mark_none(space: dict, key: str, none: bool) -> None:
    marked = [k for k in space.setdefault("safety", {}).get("none_reported", []) if k != key]
    space["safety"]["none_reported"] = [*marked, key] if none else marked


def read(space: dict) -> dict:
    out = {}
    for key, _, kind, _ in FIELDS:
        if key == "name_use":
            addr = space.get("sub", {}).get("address", {})
            name = addr.get("preferred")
            out[key] = next((c for c in CHOICES[key] if name and name in addr.get(c, [])), None)
        else:
            where, k = _where(space, key)
            out[key] = where.get(k) or ([] if kind == "list" else None if kind == "choice" else "")
    return out


def blank(space: dict, keys=tuple(k for k, *_ in FIELDS)) -> list[str]:
    """Questions nobody has answered, not even with "none"."""
    values = read(space)
    return [k for k in keys if not values[k] and not is_none(space, k)]


def update(space: dict, key: str, value) -> None:
    """One change from the Settings page. value None means "nothing to report". Raises ValueError."""
    if key not in KIND:
        raise ValueError("unknown question")
    if value is None:
        if key not in NONE_ABLE:
            raise ValueError(f"{LABEL[key]}: needs an answer")
        where, k = _where(space, key)
        where[k] = [] if KIND[key] == "list" else ""
        return mark_none(space, key, True)
    if KIND[key] == "list":
        if not isinstance(value, list) or len(value) > MAX_LINES or any(not isinstance(v, str) or len(v) > MAX_TEXT for v in value):
            raise ValueError(f"{LABEL[key]}: too long")
        value = list(dict.fromkeys(v.strip() for v in value if v.strip()))
    elif not isinstance(value, str) or len(value) > MAX_TEXT:
        raise ValueError(f"{LABEL[key]}: too long")
    else:
        value = value.strip()
    if key in CHOICES and value not in CHOICES[key]:
        raise ValueError("unknown choice")
    if key == "name_use":
        addr = space["sub"]["address"]
        name = addr.get("preferred")
        if not name:
            raise ValueError("choose what the Dom calls you first")
        for c in CHOICES[key]:
            addr[c] = [n for n in addr.get(c, []) if n != name] + ([name] if c == value else [])
        return
    if key == "timezone" and value:
        zone = timezone(value)
        if not zone:
            raise ValueError("timezone not recognised; try a city, like Chicago, or Eastern")
        value = zone
    if key == "nonverbal_signal":
        value = signal(value)
        if len(value) > 20 or re.fullmatch(r"[\w\s]{1,3}", value):
            raise ValueError("choose an emoji, or a short unusual word of at least 4 letters: the app stops whenever it appears in a message")
    if key in SAFEWORDS:
        others = {(_where(space, k)[0].get(k) or "").lower() for k in SAFEWORDS if k != key}
        if not re.fullmatch(r"\w[\w' -]{1,28}", value) or value.lower() in others:
            raise ValueError("a safeword needs 2 to 29 letters and must differ from the other two")
    if key == "forbidden_words":
        name = (space.get("sub", {}).get("address", {}).get("preferred") or "").lower()
        if any(re.search(r"(?<!\w)" + re.escape(v.lower()) + r"(?!\w)", name) for v in value):
            raise ValueError("that word is part of the name the Dom calls you; change the name first")
    where, k = _where(space, key)
    where[k] = value
    mark_none(space, key, False)


# --- kinks to think twice about ---------------------------------------------------

def rules(space: dict) -> dict[str, dict]:
    """The health rules that apply to her."""
    safety, out = space.get("safety", {}), {}
    for key, rule in json.loads(HEALTH_RISKS.read_text())["rules"].items():
        text = json.dumps([safety.get(f) or "" for f in rule["looks_in"]], ensure_ascii=False).lower()
        if any(w in text for w in rule["applies_when"]):
            out[key] = rule
    return out


def flags(space: dict) -> dict[str, list[str]]:
    """Kink id -> the rules that flag it."""
    out: dict[str, list[str]] = {}
    for key, rule in rules(space).items():
        for iid in rule["items"]:
            out.setdefault(iid, []).append(key)
    return out


def undecided(space: dict) -> dict[str, list[str]]:
    """Flagged kinks she hasn't decided about. A new condition reopens the question for kinks she kept."""
    kept = space.get("safety", {}).get("health_kept", {})
    aside = {w["id"] for w in space.get("withheld_items", [])}
    return {iid: r for iid, r in flags(space).items() if iid not in aside and set(r) - set(kept.get(iid, []))}


def decide(space: dict, choices: dict) -> None:
    """{kink id: "aside" | "keep" | "undecided"}, for flagged kinks only."""
    flagged, applying = flags(space), rules(space)
    for iid, choice in choices.items():
        if iid not in flagged or choice not in ("aside", "keep", "undecided"):
            raise ValueError("unknown kink or choice")
    kept = space.setdefault("safety", {}).setdefault("health_kept", {})
    aside = space.setdefault("withheld_items", [])
    for iid, choice in choices.items():
        kept.pop(iid, None)
        if choice == "aside":
            if not any(w["id"] == iid for w in aside):
                aside.append({"id": iid, "reason": " ".join(applying[r]["reason"] for r in flagged[iid])})
            continue
        aside[:] = [w for w in aside if w["id"] != iid]
        if choice == "keep":
            kept[iid] = flagged[iid]


def review(space: dict) -> list[dict]:
    """For the Settings page: flagged kinks by rule, each listed once, with her rating and decision."""
    items = {i["id"]: i for c in space["categories"] for i in c["items"]}
    waiting, aside = undecided(space), {w["id"] for w in space.get("withheld_items", [])}
    seen, out = set(), []
    for rule in rules(space).values():
        group = []
        for iid in rule["items"]:
            if iid in seen or iid not in items:
                continue
            seen.add(iid)
            i = items[iid]
            group.append({"id": iid, "name": i["name"], "mode": i["mode"], "rating": i.get("receiving"),
                          "choice": "aside" if iid in aside else "undecided" if iid in waiting else "keep"})
        if group:
            out.append({"title": rule["title"], "reason": rule["reason"], "items": group})
    return out
