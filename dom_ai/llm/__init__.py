"""Model access for Dominant AI.

    from dom_ai.llm import load_model
    model = load_model()            # the profile named by "active" in models.json
    model = load_model("scripted")  # or a named profile

The active profile can also be chosen with the DOM_AI_MODEL environment variable.
"""
from __future__ import annotations

import json
import os
from pathlib import Path

from .base import ChatModel, GenerationOptions, Message, ModelError, Reply
from .openai_compat import OpenAICompatibleModel
from .scripted import ScriptedModel

CONFIG_PATH = Path(__file__).resolve().parent.parent / "config" / "models.json"

#: backend name in models.json -> class. Add new backends here.
BACKENDS: dict[str, type[ChatModel]] = {
    "openai_compatible": OpenAICompatibleModel,
    "scripted": ScriptedModel,
}

__all__ = ["ChatModel", "GenerationOptions", "Message", "ModelError", "Reply",
           "BACKENDS", "load_config", "get_profile", "load_model", "generation_options"]


def load_config(path: Path | None = None) -> dict:
    return json.loads(Path(path or CONFIG_PATH).read_text())


def get_profile(name: str | None = None, config: dict | None = None) -> tuple[str, dict]:
    config = config or load_config()
    name = name or os.environ.get("DOM_AI_MODEL") or config["active"]
    try:
        return name, config["profiles"][name]
    except KeyError:
        raise ModelError(f"no model profile {name!r}; known: {', '.join(config['profiles'])}") from None


def load_model(name: str | None = None, config: dict | None = None) -> ChatModel:
    name, profile = get_profile(name, config)
    try:
        cls = BACKENDS[profile["backend"]]
    except KeyError:
        raise ModelError(f"profile {name!r}: unknown backend {profile.get('backend')!r}; "
                         f"known: {', '.join(BACKENDS)}") from None
    settings = {k: v for k, v in profile.items() if k not in ("backend", "generation", "runtime", "notes")}
    model = cls(**settings)
    model.profile = name
    return model


def generation_options(name: str | None = None, config: dict | None = None) -> GenerationOptions:
    _, profile = get_profile(name, config)
    return GenerationOptions(**profile.get("generation", {}))
