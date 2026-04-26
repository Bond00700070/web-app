"""Ollama (local) translator."""
from __future__ import annotations

from typing import List, Optional

import httpx

from .base import (Translator, TranslationError, build_prompt, parse_delimited)


class OllamaTranslator:
    name = "ollama"

    def __init__(self, *, model: str, base_url: Optional[str] = None,
                 client: Optional[httpx.Client] = None,
                 timeout: float = 600.0):
        self.model = model
        self.base_url = (base_url or "http://localhost:11434").rstrip("/")
        self.client = client or httpx.Client(timeout=timeout)

    def translate(self, texts: List[str], *, target_lang: str,
                  source_lang: str | None = None) -> List[str]:
        if not texts:
            return []
        sys, user = build_prompt(texts, target_lang=target_lang,
                                  source_lang=source_lang)
        body = {
            "model": self.model,
            "stream": False,
            "options": {"temperature": 0.0},
            "messages": [
                {"role": "system", "content": sys},
                {"role": "user", "content": user},
            ],
        }
        try:
            resp = self.client.post(f"{self.base_url}/api/chat", json=body)
        except httpx.HTTPError as exc:
            raise TranslationError(f"ollama request failed: {exc}") from exc
        if resp.status_code >= 400:
            raise TranslationError(
                f"ollama HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        try:
            content = data["message"]["content"]
        except (KeyError, TypeError) as exc:
            raise TranslationError(
                f"ollama response missing message.content: {data!r}") from exc
        return parse_delimited(content, expected=len(texts))
