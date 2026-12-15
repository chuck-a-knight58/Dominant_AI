"""The one interface between Dominant AI and any language model.

Everything outside ``dom_ai.llm`` talks to a model only through ``ChatModel``.
To use a different model, add or change a profile in ``dom_ai/config/models.json``.
To use a different *kind* of model server, write a new backend class that
implements ``ChatModel`` and register it in ``dom_ai/llm/__init__.py``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Iterator, Literal

Role = Literal["system", "user", "assistant"]


@dataclass(frozen=True)
class Message:
    role: Role
    content: str


@dataclass
class Reply:
    text: str
    finish_reason: str = "stop"  # "stop", "length", or backend-specific
    usage: dict = field(default_factory=dict)  # prompt_tokens / completion_tokens when known


@dataclass
class GenerationOptions:
    max_tokens: int = 400
    temperature: float = 0.8
    top_p: float = 0.95
    stop: list[str] = field(default_factory=list)


class ModelError(RuntimeError):
    """The model could not be reached or returned something unusable."""


class ChatModel(ABC):
    """A chat model. Implementations must be safe to call repeatedly."""

    #: Profile name this instance was built from (set by the factory).
    profile: str = ""
    #: Context window in tokens that callers should budget for.
    context_tokens: int = 8192

    @abstractmethod
    def chat(self, messages: list[Message], options: GenerationOptions) -> Reply:
        """Return one complete reply to ``messages``."""

    def stream(self, messages: list[Message], options: GenerationOptions) -> Iterator[str]:
        """Yield the reply in pieces. Backends that can't stream yield it whole."""
        yield self.chat(messages, options).text

    @abstractmethod
    def health(self) -> tuple[bool, str]:
        """(ok, detail): whether the model is ready to answer right now."""

    def count_tokens(self, text: str) -> int:
        """Rough token estimate. Backends with a real tokenizer may override."""
        return max(1, len(text) // 3)
