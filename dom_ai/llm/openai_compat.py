"""Backend for any server that speaks the OpenAI-style /v1/chat/completions API.

That covers llama.cpp's llama-server (the default local runtime), Ollama,
LM Studio, vLLM, and hosted gateways such as OpenRouter. Standard library only.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Iterator

from .base import ChatModel, GenerationOptions, Message, ModelError, Reply


class OpenAICompatibleModel(ChatModel):
    def __init__(self, *, base_url: str, model: str, api_key_env: str | None = None,
                 context_tokens: int = 8192, timeout_s: float = 300, extra_body: dict | None = None,
                 headers: dict | None = None, **_ignored):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.api_key_env = api_key_env
        self.context_tokens = context_tokens
        self.timeout_s = timeout_s
        self.extra_body = extra_body or {}
        self.headers = headers or {}

    # -- HTTP helpers -------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Content-Type": "application/json", **self.headers}
        if self.api_key_env:
            key = os.environ.get(self.api_key_env)
            if not key:
                raise ModelError(f"environment variable {self.api_key_env} is not set")
            h["Authorization"] = f"Bearer {key}"
        return h

    def _request(self, path: str, body: dict | None = None, timeout: float | None = None):
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self.base_url + path, data=data, headers=self._headers(),
                                     method="GET" if body is None else "POST")
        try:
            return urllib.request.urlopen(req, timeout=timeout or self.timeout_s)
        except urllib.error.HTTPError as e:
            detail = e.read().decode(errors="replace")[:500]
            raise ModelError(f"HTTP {e.code} from {self.base_url}{path}: {detail}") from e
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            raise ModelError(f"can't reach {self.base_url}: {e}") from e

    def _body(self, messages: list[Message], options: GenerationOptions, stream: bool) -> dict:
        body = {
            "model": self.model,
            "messages": [{"role": m.role, "content": m.content} for m in messages],
            "max_tokens": options.max_tokens,
            "temperature": options.temperature,
            "top_p": options.top_p,
            "stream": stream,
        }
        if options.stop:
            body["stop"] = options.stop
        body.update(self.extra_body)
        return body

    # -- ChatModel ----------------------------------------------------------
    def chat(self, messages: list[Message], options: GenerationOptions) -> Reply:
        with self._request("/chat/completions", self._body(messages, options, stream=False)) as r:
            try:
                data = json.load(r)
                choice = data["choices"][0]
                text = choice["message"].get("content") or ""
            except (ValueError, KeyError, IndexError) as e:
                raise ModelError(f"unexpected response from {self.base_url}: {e}") from e
        return Reply(text=text.strip(), finish_reason=choice.get("finish_reason") or "stop",
                     usage=data.get("usage") or {})

    def stream(self, messages: list[Message], options: GenerationOptions) -> Iterator[str]:
        with self._request("/chat/completions", self._body(messages, options, stream=True)) as r:
            for raw in r:
                line = raw.decode(errors="replace").strip()
                if not line.startswith("data:"):
                    continue
                payload = line[5:].strip()
                if payload == "[DONE]":
                    return
                try:
                    delta = json.loads(payload)["choices"][0].get("delta", {})
                except (ValueError, KeyError, IndexError):
                    continue
                if delta.get("content"):
                    yield delta["content"]

    def health(self) -> tuple[bool, str]:
        try:
            with self._request("/models", timeout=5) as r:
                ids = [m.get("id") for m in json.load(r).get("data", [])]
        except ModelError as e:
            return False, str(e)
        except ValueError:
            return False, "server answered /models with something that isn't JSON"
        return True, f"server up; models: {', '.join(map(str, ids)) or '(none listed)'}"
