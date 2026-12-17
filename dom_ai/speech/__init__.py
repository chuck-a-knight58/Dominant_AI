"""Kubla Khan's voice. The rest of the app uses only load_speech() and SpeechEngine, so an
engine is swapped the same way as a model: add a class to BACKENDS and a profile to
config/speech.json. $DOM_AI_SPEECH overrides the active profile."""
from __future__ import annotations

import json
import os
from pathlib import Path

from .base import SpeechEngine, SpeechError, Voice, spoken_text
from .kokoro import KokoroEngine
from .mac_say import MacSayEngine

CONFIG = Path(__file__).resolve().parent.parent / "config" / "speech.json"


class NoSpeech(SpeechEngine):
    label = "Off"

    def voices(self) -> list[Voice]:
        return []

    def synthesize(self, text: str, voice: str, speed: float = 1.0) -> bytes:
        raise SpeechError("speech is turned off")


BACKENDS = {"kokoro": KokoroEngine, "mac_say": MacSayEngine, "none": NoSpeech}


def load_speech(name: str | None = None) -> SpeechEngine:
    """The engine for a profile, or its fallback profile if the engine isn't installed."""
    cfg = json.loads(CONFIG.read_text())
    name = name or os.environ.get("DOM_AI_SPEECH") or cfg["active"]
    if name not in cfg["profiles"]:
        raise SpeechError(f"unknown speech profile {name!r}; choose from {', '.join(cfg['profiles'])}")
    profile = dict(cfg["profiles"][name])
    profile.pop("notes", None)
    fallback = profile.pop("fallback", None)
    engine = BACKENDS[profile.pop("backend")](**profile)
    engine.key = name
    if fallback and not engine.voices():
        stand_in = load_speech(fallback)
        stand_in.notice = engine.setup_hint
        return stand_in
    return engine


__all__ = ["SpeechEngine", "SpeechError", "Voice", "BACKENDS", "load_speech", "spoken_text"]
