"""Pluggable chat LLM. Any OpenAI-compatible endpoint works: Ollama (default), Azure OpenAI,
an Anthropic OpenAI-compatible endpoint, vLLM, and so on.

Env:
  GTM_LLM_BASE_URL  default http://localhost:11434/v1  (Ollama)
  GTM_LLM_MODEL     default qwen2.5:3b-instruct
  GTM_LLM_API_KEY   optional; read from the environment only, never from files, never logged
"""
from __future__ import annotations

import os
from typing import Protocol

import httpx


class ChatLLM(Protocol):
    def chat(self, messages: list[dict], temperature: float = 0.0) -> str: ...


class OpenAICompatLLM:
    def __init__(self, base_url: str | None = None, model: str | None = None, timeout: float = 120):
        self.base_url = (base_url or os.environ.get("GTM_LLM_BASE_URL", "http://localhost:11434/v1")).rstrip("/")
        self.model = model or os.environ.get("GTM_LLM_MODEL", "qwen2.5:3b-instruct")
        key = os.environ.get("GTM_LLM_API_KEY")
        headers = {"Authorization": f"Bearer {key}"} if key else {}
        self._http = httpx.Client(timeout=timeout, headers=headers)

    def chat(self, messages: list[dict], temperature: float = 0.0) -> str:
        r = self._http.post(f"{self.base_url}/chat/completions",
                            json={"model": self.model, "messages": messages, "temperature": temperature})
        r.raise_for_status()
        return r.json()["choices"][0]["message"]["content"]

    def __repr__(self) -> str:  # never show the key
        return f"OpenAICompatLLM(base_url={self.base_url!r}, model={self.model!r})"


class MockLLM:
    """Returns scripted replies in order. Used by tests so they run with no model and no network."""

    def __init__(self, replies: list[str]):
        self.replies = list(replies)
        self.calls: list[list[dict]] = []

    def chat(self, messages: list[dict], temperature: float = 0.0) -> str:
        self.calls.append(messages)
        return self.replies.pop(0) if self.replies else "SELECT 1"
