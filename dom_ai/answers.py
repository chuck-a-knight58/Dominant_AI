"""Record the SUB's interview answers in her KINK_SPACE.

In interview mode Kubla Khan ends a reply with hidden lines for each answer she
gave in her latest message:

    <<topic name="Aftercare & Affection" answer="yes">>
    <<rate item="Praise" receiving="like" giving="indifferent">>
    <<profile field="aftercare" value="cuddles and a check-in the next day">>

The app removes every such line before the reply is checked or shown, then
applies them here. Ratings and topic answers go through the same merge as the
rating form (kink_space/build.py import_answers), so statuses, deferrals and
the revision log behave the same way. Anything unclear is skipped and logged,
never guessed.
"""
from __future__ import annotations

import re
from zoneinfo import available_timezones

from .space import build

TAG = re.compile(r"[ \t]*<<\s*(topic|rate|profile)\b([^<>]*)>>[ \t]*\n?", re.IGNORECASE)
FIELD = re.compile(r'\b(\w+)\s*=\s*["“”]([^"“”]{0,400})["“”]')
LEFTOVER = re.compile(r"[ \t]*<<[^<>\n]{0,400}>>[ \t]*")  # any other tag-like line: never shown

SOURCE = "the interview with Kubla Khan"


def extract(text: str) -> tuple[str, list[dict]]:
    """Remove the recording lines (and any other <<...>> line) from a reply.
    Returns (clean_text, records), each record {"kind": ..., field: value, ...}."""
    records = []
    for m in TAG.finditer(text):
        rec = {k.lower(): v.strip() for k, v in FIELD.findall(m.group(2))}
        rec["kind"] = m.group(1).lower()
        records.append(rec)
    clean = LEFTOVER.sub("", TAG.sub("\n", text))
    return re.sub(r"\n{3,}", "\n\n", clean).strip(), records


# --- matching what the model wrote to the catalog ---------------------------------

def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


def rating_words(catalog: dict) -> dict[str, str]:
    words = {}
    for r in catalog["rating_scale"]:
        words[_norm(r["key"])] = r["key"]
        words[_norm(r["label"])] = r["key"]
    words.update({_norm(w): k for w, k in (
        ("must", "must_have"), ("essential", "must_have"), ("love", "like"), ("likes", "like"),
        ("curious", "interested"), ("interested in", "interested"), ("neutral", "indifferent"),
        ("soft", "soft_limit"), ("hard", "hard_limit"), ("never", "hard_limit"), ("limit", "hard_limit"))})
    for w in ("later", "skip", "skipped", "not sure", "unsure", "pass"):
        words[_norm(w)] = "later"
    return words


def find_item(catalog: dict, text: str, prefer: list[str]) -> dict | None:
    """Exact id or name first; otherwise a unique partial match, looking in the
    topics being asked about (`prefer`) before the whole catalog."""
    key = _norm(text)
    if not key:
        return None
    every = [(c["id"], i) for c in catalog["categories"] for i in c["items"]]
    for _, i in every:
        if text == i["id"] or key == _norm(i["name"]):
            return i
    for pool in ([i for cid, i in every if cid in prefer], [i for _, i in every]):
        hits = [i for i in pool if len(key) >= 4 and (key in _norm(i["name"]) or _norm(i["name"]) in key)]
        if len(hits) == 1:
            return hits[0]
    return None


def find_topic(catalog: dict, text: str) -> dict | None:
    key = _norm(text)
    if not key:
        return None
    for c in catalog["categories"]:
        if text == c["id"] or key == _norm(c["name"]):
            return c
    hits = [c for c in catalog["categories"] if len(key) >= 4 and (key in _norm(c["name"]) or key == _norm(c["id"]))]
    return hits[0] if len(hits) == 1 else None


# --- profile fields --------------------------------------------------------------

# field -> (where, key, how). how: "set" replaces, "add" appends to a list, "text" appends to free text.
PROFILE = {
    "pronouns": ("sub", "pronouns", "set"),
    "timezone": ("sub", "timezone", "set"),
    "stop_word": ("safewords", "stop", "set"),
    "slow_word": ("safewords", "slow_down", "set"),
    "go_word": ("safewords", "all_good", "set"),
    "silent_signal": ("safety", "nonverbal_signal", "set"),
    "forbidden_word": ("safety", "forbidden_words", "add"),
    "allergy": ("safety", "allergies", "add"),
    "phobia": ("safety", "phobias", "add"),
    "trigger": ("safety", "emotional_triggers", "add"),
    "medical": ("safety", "medical_conditions", "text"),
    "medication": ("safety", "medications", "text"),
    "mental_health": ("safety", "mental_health_notes", "text"),
    "aftercare": ("safety", "aftercare_preferences", "text"),
    "privacy": ("safety", "privacy_constraints", "text"),
    "body_words": ("safety", "body_part_words", "text"),
    "experience": ("safety", "experience_level", "experience"),
    "note": ("space", "general_notes", "text"),
}
ALIASES = {"safeword": "stop_word", "stop": "stop_word", "red": "stop_word", "slow": "slow_word", "slow_down": "slow_word",
           "yellow": "slow_word", "all_good": "go_word", "green": "go_word", "nonverbal_signal": "silent_signal",
           "signal": "silent_signal", "forbidden": "forbidden_word", "forbidden_words": "forbidden_word",
           "allergies": "allergy", "phobias": "phobia", "fear": "phobia", "triggers": "trigger",
           "emotional_trigger": "trigger", "medical_conditions": "medical", "condition": "medical",
           "medications": "medication", "aftercare_preferences": "aftercare", "experience_level": "experience",
           "privacy_constraints": "privacy", "general_notes": "note", "pronoun": "pronouns", "time_zone": "timezone"}
LABEL = {"stop_word": "Stop safeword", "slow_word": "Slow-down safeword", "go_word": "All-good safeword",
         "silent_signal": "Silent stop signal", "forbidden_word": "A forbidden word", "body_words": "Body-part words",
         "mental_health": "Mental-health notes", "note": "General note"}


PLACEHOLDERS = {"thatword", "theword", "thisword", "it", "that", "none", "na", "nothing", "no", "forbiddenword", "word"}


def _timezone(value: str) -> str:
    """'Denver' or 'america/denver' -> 'America/Denver'; anything else is kept as she said it."""
    zones = available_timezones()
    if value in zones:
        return value
    key = _norm(value)
    hits = [z for z in zones if _norm(z) == key or _norm(z.split("/")[-1]) == key]
    return sorted(hits)[0] if len(hits) >= 1 and len({h.split("/")[-1] for h in hits}) == 1 else value


def _similar(a: str, b: str) -> bool:
    wa, wb = set(re.findall(r"[a-z]{3,}", a.lower())), set(re.findall(r"[a-z]{3,}", b.lower()))
    return bool(wa and wb) and len(wa & wb) / min(len(wa), len(wb)) >= 0.6


def _experience(value: str) -> str | None:
    v = value.lower()
    if any(w in v for w in ("experienced", "a lot", "lots", "veteran", "years")):
        return "experienced"
    if any(w in v for w in ("some", "a little", "bit", "few")):
        return "some"
    if any(w in v for w in ("new", "none", "never", "beginner", "first")):
        return "new"
    return None


def apply_profile(space: dict, field: str, value: str) -> str | None:
    """Apply one profile answer. Returns a log line, or None if nothing changed."""
    field = ALIASES.get(field.lower().strip(), field.lower().strip())
    value = value.strip()[:300]
    if field not in PROFILE or not value:
        return None
    where, key, how = PROFILE[field]
    target = {"sub": space.setdefault("sub", {}), "space": space,
              "safety": space.setdefault("safety", {}),
              "safewords": space.setdefault("safety", {}).setdefault("safewords", {})}[where]
    label = LABEL.get(field, field.replace("_", " ").capitalize())
    if how == "experience":
        level = _experience(value)
        if not level or target.get(key) == level:
            return None
        target[key] = level
        return f"{label}: {level}"
    if field == "timezone":
        value = _timezone(value)
    if field == "forbidden_word" and len(value.split()) > 3:
        return None
    if how == "add" and _norm(value) in PLACEHOLDERS | {"noallergies", "nophobias", "notriggers", "nonethatiknowof"}:
        return None   # "none" isn't an allergy, trigger or forbidden word
    if how == "add":
        lst = target.setdefault(key, [])
        if value.lower() in (str(v).lower() for v in lst):
            return None
        lst.append(value)
        return f"{label} added" if field == "forbidden_word" else f"{label} added: {value}"
    if how == "text":
        old = (target.get(key) or "").strip()
        if value.lower() in old.lower():
            return None
        # The same answer reworded replaces the old one; something new is added to it.
        target[key] = f"{old.rstrip('.')}. {value}" if old and not _similar(old, value) else value
        return f"{label}: {value}"
    if target.get(key) == value:
        return None
    target[key] = value
    return f"{label}: {value}"


# --- applying a reply's records ------------------------------------------------

def apply(space: dict, catalog: dict, records: list[dict], prefer: list[str] | None = None) -> tuple[list[str], list[str]]:
    """Apply the records from one accepted reply. Returns (log lines, skipped lines)."""
    prefer = prefer or []
    words = rating_words(catalog)
    log, skipped = [], []
    gates: dict[str, str] = {}
    items: dict[str, dict] = {}
    status = {c["id"]: c.get("status") for c in space["categories"]}
    names = {}

    for rec in records:
        kind = rec.get("kind")
        if kind == "profile":
            field = rec.get("field", "").lower().strip()
            if ALIASES.get(field, field) not in PROFILE:
                skipped.append(f"unknown profile field '{field}'")
                continue
            line = apply_profile(space, field, rec.get("value", ""))
            if line:
                log.append(line)
        elif kind == "topic":
            c = find_topic(catalog, rec.get("name", ""))
            answer = (rec.get("answer") or "").lower().strip()
            answer = {"curious": "yes", "maybe": "yes", "skip": "no", "not now": "later"}.get(answer, answer)
            if c is None or answer not in ("yes", "no", "later"):
                skipped.append(f"topic '{rec.get('name', '')}' ({rec.get('answer', '')})")
                continue
            gates[c["id"]] = answer
        elif kind == "rate":
            i = find_item(catalog, rec.get("item", ""), prefer)
            if i is None:
                skipped.append(f"unknown kink '{rec.get('item', '')}'")
                continue
            r = words.get(_norm(rec.get("receiving", "")))
            g = words.get(_norm(rec.get("giving", "")))
            if i["ask"] == "once":
                r = r or g
            if r is None and g is None:
                skipped.append(f"no rating understood for '{i['name']}'")
                continue
            a = items.setdefault(i["id"], {})
            if r == "later" or (r is None and g == "later"):
                a["later"] = True
            else:
                if r:
                    a["receiving"] = r
                if g and g != "later" and i["ask"] == "both":
                    a["giving"] = g
            names[i["id"]] = (i["name"], a)
            cid = i["id"].split(".")[0]
            if status.get(cid) not in ("in_progress", "complete") and cid not in gates:
                gates[cid] = "yes"  # rating its kinks means she agreed to the topic

    if gates or items:
        before = {it["id"]: (it.get("receiving"), it.get("giving")) for c in space["categories"] for it in c["items"]}
        merge = build.import_answers(catalog, space, {"format": "kink_space_answers", "gates": gates, "items": items},
                                     source=SOURCE)
        log += [m for m in merge if not m.endswith("kinks rated or changed")]
        after = {it["id"]: it for c in space["categories"] for it in c["items"]}
        labels = {r["key"]: r["label"] for r in catalog["rating_scale"]}
        for iid, (name, a) in names.items():
            it = after[iid]
            if a.get("later"):
                log.append(f"{name}: later")
            elif (it.get("receiving"), it.get("giving")) != before.get(iid):
                parts = [f"receiving {labels[it['receiving']]}"] if it.get("receiving") else []
                if it.get("ask") == "both" and it.get("giving"):
                    parts.append(f"giving {labels[it['giving']]}")
                log.append(f"{name}: {', '.join(parts)}")
            elif (it.get("receiving"), it.get("giving")) == before.get(iid) and not it.get("receiving"):
                skipped.append(f"'{name}' (its topic isn't open)")
    return log, skipped
