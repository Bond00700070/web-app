"""Gemini (generativelanguage.googleapis.com) translator."""
from __future__ import annotations

from typing import List, Optional

import httpx

from .base import (Translator, TranslationError, build_prompt, parse_delimited)


class GeminiTranslator:
    name = "gemini"

    def __init__(self, *, model: str, api_key: Optional[str] = None,
                 base_url: Optional[str] = None,
                 client: Optional[httpx.Client] = None,
                 timeout: float = 120.0):
        self.model = model
        self.api_key = api_key
        self.base_url = (base_url or
                         "https://generativelanguage.googleapis.com/v1beta"
                         ).rstrip("/")
        self.client = client or httpx.Client(timeout=timeout)

    def translate(self, texts: List[str], *, target_lang: str,
                  source_lang: str | None = None) -> List[str]:
        if not texts:
            return []
        sys, user = build_prompt(texts, target_lang=target_lang,
                                  source_lang=source_lang)
        params = {}
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            params["key"] = self.api_key
        body = {
            "system_instruction": {"parts": [{"text": sys}]},
            "contents": [{"role": "user", "parts": [{"text": user}]}],
            "generationConfig": {"temperature": 0.0},
        }
        url = f"{self.base_url}/models/{self.model}:generateContent"
        try:
            resp = self.client.post(url, headers=headers, params=params,
                                     json=body)
        except httpx.HTTPError as exc:
            raise TranslationError(f"gemini request failed: {exc}") from exc
        if resp.status_code >= 400:
            raise TranslationError(
                f"gemini HTTP {resp.status_code}: {resp.text[:300]}")
        data = resp.json()
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"]
        except (KeyError, IndexError, TypeError) as exc:
            raise TranslationError(
                f"gemini response missing text: {data!r}") from exc
        return parse_delimited(text, expected=len(texts))
