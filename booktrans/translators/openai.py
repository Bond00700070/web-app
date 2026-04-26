"""OpenAI / OpenAI-compatible chat completions translator.

Works with api.openai.com but also against any endpoint that speaks the
chat-completions schema (LM Studio, vLLM, OpenRouter, ...). Pass
`base_url` to override.
"""
from __future__ import annotations

from typing import List, Optional

import httpx

from .base import (Translator, TranslationError, build_prompt, parse_delimited)


class OpenAITranslator:
    name = "openai"

    def __init__(self, *, model: str, api_key: Optional[str] = None,
                 base_url: Optional[str] = None,
                 client: Optional[httpx.Client] = None,
                 timeout: float = 120.0):
        self.model = model
        self.api_key = api_key
        self.base_url = (base_url or "https://api.openai.com/v1").rstrip("/")
        self.client = client or httpx.Client(timeout=timeout)

    def translate(self, texts: List[str], *, target_lang: str,
                  source_lang: str | None = None) -> List[str]:
        if not texts:
            return []
        sys, user = build_prompt(texts, target_lang=target_lang,
                                  source_lang=source_lang)
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        body = {
            "model": self.model,
            "temperature": 0.0,
            "messages": [
                {"role": "system", "content": sys},
                {"role": "user", "content": user},
            ],
        }
        try:
            resp = self.client.post(
                f"{self.base_url}/chat/completions",
                headers=headers, json=body,
            )
        except httpx.HTTPError as exc:
            raise TranslationError(f"openai request failed: {exc}") from exc
        if resp.status_code >= 400:
            raise TranslationError(
                f"openai HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise TranslationError(
                f"openai response missing content: {data!r}") from exc
        return parse_delimited(content, expected=len(texts))
