"""The user's own settings, changed on the web app's Settings page.

Kept in config/settings.local.json, which git ignores. Anything not set there comes from
the defaults in config/. Voice choices are kept per engine, so running on the fallback
engine for a while doesn't disturb the choices made for the main one.
"""
from __future__ import annotations

import json
import os
import threading
from pathlib import Path

from .speech import SpeechEngine

PATH = Path(__file__).resolve().parent / "config" / "settings.local.json"
SPEED_RANGE = (0.7, 1.3)
_LOCK = threading.Lock()


def _load() -> dict:
    try:
        data = json.loads(PATH.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    tmp = PATH.with_name(PATH.name + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, PATH)


VOICE_KEY = {"male": "voice", "female": "voice_female"}   # a male and a female DOM each keep their own voice


def speech_settings(engine: SpeechEngine, gender: str = "male") -> dict:
    """Everything the pages need: choices merged with defaults, limited to installed voices."""
    saved = _load().get("speech", {})
    mine = saved.get("engines", {}).get(engine.key, {})
    voices = engine.voices()
    ids = [v.id for v in voices]
    same = [v.id for v in voices if v.gender == gender]
    voice = next((v for v in (mine.get(VOICE_KEY[gender]), engine.default_voices[gender], *same, *ids) if v in ids), None)
    return {"engine": engine.label, "notice": engine.notice, "on": bool(saved.get("on", False)),
            "speed": saved.get("speed", 1.0), "speed_range": list(SPEED_RANGE), "voice": voice,
            "voices": [{"id": v.id, "name": v.name, "gender": v.gender, "accent": v.accent}
                       for v in voices]}


def check_speed(speed) -> float:
    if isinstance(speed, bool) or not isinstance(speed, (int, float)) or not SPEED_RANGE[0] <= speed <= SPEED_RANGE[1]:
        raise ValueError(f"speed must be between {SPEED_RANGE[0]} and {SPEED_RANGE[1]}")
    return round(float(speed), 2)


def update_speech(engine: SpeechEngine, change: dict, gender: str = "male") -> dict:
    """Apply any of {"on", "speed", "voice"}. Raises ValueError and saves nothing if one is invalid."""
    if not isinstance(change, dict) or not change or set(change) - {"on", "speed", "voice"}:
        raise ValueError("unknown setting")
    with _LOCK:
        now = speech_settings(engine, gender)
        ids = {v["id"] for v in now["voices"]}
        data = _load()
        speech = data.setdefault("speech", {})
        mine = speech.setdefault("engines", {}).setdefault(engine.key, {})
        if "on" in change:
            if not isinstance(change["on"], bool):
                raise ValueError("on must be true or false")
            speech["on"] = change["on"]
        if "speed" in change:
            speech["speed"] = check_speed(change["speed"])
        if "voice" in change:
            voice = change["voice"]
            if not isinstance(voice, str) or voice not in ids:
                raise ValueError("that voice isn't installed")
            mine[VOICE_KEY[gender]] = voice
        _save(data)
        return speech_settings(engine, gender)
