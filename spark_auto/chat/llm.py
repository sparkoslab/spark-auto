"""Talks to any server that speaks the OpenAI chat API on your own machine (llama.cpp, Ollama, vLLM and others)."""
from __future__ import annotations

import httpx


class LlmUnavailable(Exception):
    """No model server answered at the configured address."""


class LlmClient:
    def __init__(self, base_url: str, model: str = "", api_key: str = "", timeout: float = 120.0, transport=None):
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.timeout = timeout
        headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
        self._http = httpx.Client(headers=headers, timeout=timeout, transport=transport)

    def models(self) -> list[str]:
        try:
            r = self._http.get(f"{self.base_url}/models", timeout=3.0)
            r.raise_for_status()
            return [m.get("id", "") for m in r.json().get("data", [])]
        except (httpx.HTTPError, ValueError) as e:
            raise LlmUnavailable(str(e) or type(e).__name__) from e

    def chat(self, messages: list[dict], temperature: float = 0.2, max_tokens: int = 700) -> str:
        model = self.model
        if not model:  # no model named: use the first one the server offers
            available = self.models()
            model = available[0] if available else "local"
        try:
            r = self._http.post(f"{self.base_url}/chat/completions", json={
                "model": model, "messages": messages, "temperature": temperature, "max_tokens": max_tokens, "stream": False})
            r.raise_for_status()
            return (r.json()["choices"][0]["message"].get("content") or "").strip()
        except (httpx.HTTPError, ValueError, KeyError, IndexError) as e:
            raise LlmUnavailable(str(e) or type(e).__name__) from e
