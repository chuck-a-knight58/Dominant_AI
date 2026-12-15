"""Notice when the SUB gives a new name for herself or for the DOM.

Two sources, so neither has to be perfect:
1. Her own message, for explicit phrasings: "call me X", "my name is X" (her name);
   "I'll call you X", "can I call you X" (his name).
2. A hidden tag the model adds when it accepts a new name, for anything
   phrased less directly ("Let's use Daddy K"):  <<names sub="X" dom="Y">>
   The tag is always removed before the reply is checked or shown.
"""
from __future__ import annotations

import re

TAG = re.compile(r"\s*<<\s*names?\b([^>]*)>>\s*", re.IGNORECASE)
TAG_FIELD = re.compile(r'\b(sub|dom)\s*=\s*["“”\']([^"“”\']{1,60})["“”\']', re.IGNORECASE)

# Name: starts with a capital letter (so "call me when you're free" isn't a name), up to 4 words.
_NAME = r"[\"“']?([A-Z][\w'’-]*(?:\s+[A-Z0-9][\w'’-]*){0,3})[\"”']?"
SUB_PATTERNS = [re.compile(r"(?i:\b(?:you can |please |just )?call me|\bmy name is|\bi go by)\s+" + _NAME)]
DOM_PATTERNS = [re.compile(r"(?i:\b(?:i'?ll|i will|can i|could i|may i|let me|i'?d like to|i want to|i'?m going to) call you)\s+" + _NAME)]


def extract_tag(text: str) -> tuple[str, dict[str, str]]:
    """Remove every names tag from a model reply. Returns (clean_text, {"sub": .., "dom": ..})."""
    found: dict[str, str] = {}
    for m in TAG.finditer(text):
        for field, value in TAG_FIELD.findall(m.group(1)):
            found[field.lower()] = value.strip()
    return TAG.sub("\n", text).strip(), found


def detect_in_sub_message(text: str) -> dict[str, str]:
    found = {}
    for who, patterns in (("sub", SUB_PATTERNS), ("dom", DOM_PATTERNS)):
        for pat in patterns:
            m = pat.search(text)
            if m:
                found[who] = m.group(1).strip(" .'’")
                break
    return found


def valid_name(name: str, forbidden: list[str]) -> bool:
    name = name.strip()
    if not (1 <= len(name) <= 40) or len(name.split()) > 4:
        return False
    if any(c in name for c in "<>{}[]\n"):
        return False
    lowered = name.lower()
    return not any(w.strip() and re.search(r"(?<!\w)" + re.escape(w.lower()) + r"(?!\w)", lowered) for w in forbidden)
