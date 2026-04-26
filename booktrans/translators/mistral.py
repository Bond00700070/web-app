"""Mistral La Plateforme translator."""
from __future__ import annotations

from typing import List, Optional

import httpx

from .base import (Translator, TranslationError, build_prompt, parse_delimited)


class MistralTranslator:
    name = "mistral"

    def __init__(self, *, model: str, api_key: Optional[str] = None,
                 base_url: Optional[str] = None,
                 client: Optional[httpx.Client] = None,
                 timeout: float = 120.0):
        self.model = model
        self.api_key = api_key
        self.base_url = (base_url or "https://api.mistral.ai/v1").rstrip("/")
        self.client = client or httpx.Client(timeout=timeout)

    def translate(self, texts: List[str], *, target_lang: str,
                  source_lang: str | None = None) -> List[str]:
        if not texts:
            return []
        sys, user = build_prompt(texts, target_lang=target_lang,
                                  source_lang=source_lang)
        headers = {"Content-Type": "application/json",
                   "Accept": "application/json"}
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
            raise TranslationError(f"mistral request failed: {exc}") from exc
        if resp.status_code >= 400:
            raise TranslationError(
                f"mistral HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise TranslationError(
                f"mistral response missing content: {data!r}") from exc
        return parse_delimited(content, expected=len(texts))
