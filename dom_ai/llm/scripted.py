"""A stand-in model that returns scripted replies. Used by tests and for
exercising the app without a model running."""
from __future__ import annotations

from .base import ChatModel, GenerationOptions, Message, Reply


class ScriptedModel(ChatModel):
    def __init__(self, replies: list[str] | None = None, context_tokens: int = 8192, **_ignored):
        self.replies = list(replies or ["(scripted model) I hear you."])
        self.context_tokens = context_tokens
        self.calls: list[list[Message]] = []

    def chat(self, messages: list[Message], options: GenerationOptions) -> Reply:
        self.calls.append(list(messages))
        text = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        return Reply(text=text)

    def health(self) -> tuple[bool, str]:
        return True, "scripted model (no real model)"
