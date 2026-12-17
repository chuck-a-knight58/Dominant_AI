"""What the app needs from a speech engine, and how a reply is prepared for reading aloud."""
from __future__ import annotations

import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

MAX_SPOKEN_LIST = 3   # longer lists (rating batches, the rating scale) stay on screen only

_ITEM = re.compile(r"^\s*(?:\d+[.)]|[-*•])\s+")
_TABLE = re.compile(r"^\s*\|.*\|\s*$")
_SYMBOLS = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")


class SpeechError(Exception):
    """The engine couldn't produce audio. The conversation carries on without it."""


@dataclass(frozen=True)
class Voice:
    id: str        # what synthesize() takes
    name: str      # what people see
    gender: str    # "male", "female" or "other"
    accent: str    # "US", "UK", ...


class SpeechEngine(ABC):
    """Turns text into WAV audio. Must run on this machine: the text is private."""
    label = ""          # shown on the Settings page
    key = ""            # profile name, set by load_speech
    notice = ""         # set when this engine is standing in for another one
    setup_hint = ""     # what to do when the engine isn't installed

    def __init__(self, voice: str | None = None, voice_female: str | None = None):
        self.default_voices = {"male": voice, "female": voice_female}   # by the DOM's gender

    @abstractmethod
    def voices(self) -> list[Voice]:
        """Installed voices. Empty: this engine isn't available."""

    @abstractmethod
    def synthesize(self, text: str, voice: str, speed: float = 1.0) -> bytes:
        """WAV audio for the text; speed 1.0 is the engine's normal pace. Raises SpeechError."""


def spoken_text(text: str) -> str:
    """The part of a reply to read aloud: no tables, long lists, markdown or emoji."""
    out: list[str] = []
    items: list[str] = []

    def flush():
        if len(items) <= MAX_SPOKEN_LIST:
            out.extend(items)
        items.clear()

    for line in text.splitlines():
        if _ITEM.match(line):
            items.append(_ITEM.sub("", line))
        elif line.strip():      # a blank line between items doesn't end the list
            flush()
            if not _TABLE.match(line):
                out.append(line)
    flush()
    joined = "\n".join(out)
    joined = re.sub(r"^\s*#+\s*", "", joined, flags=re.MULTILINE)
    joined = re.sub(r"[*_`]+", "", joined.replace("[[", "").replace("]]", ""))  # [[..]] are commands to the Mac voice
    joined = _SYMBOLS.sub("", joined)
    lines = [re.sub(r"\s+", " ", ln).strip() for ln in joined.splitlines()]
    lines = [ln for ln in lines if re.search(r"\w", ln)]
    return "\n".join(ln if ln[-1] in ".!?…:;,\"”" else ln + "." for ln in lines)
