"""xAI (Grok) translator.

Grok exposes an OpenAI-compatible chat-completions API, so this is the OpenAI
translator pointed at https://api.x.ai/v1. Create a key at console.x.ai and
put it in XAI_API_KEY.
"""
from __future__ import annotations

from typing import Optional

import httpx

from .openai import OpenAITranslator

XAI_BASE_URL = "https://api.x.ai/v1"


class XaiTranslator(OpenAITranslator):
    """Grok via the xAI API (chat-completions compatible)."""

    name = "xai"

    def __init__(self, *, model: str = "grok-4.7",
                 api_key: Optional[str] = None,
                 base_url: Optional[str] = None,
                 client: Optional[httpx.Client] = None,
                 timeout: float = 120.0):
        super().__init__(model=model,
                         api_key=api_key,
                         base_url=base_url or XAI_BASE_URL,
                         client=client,
                         timeout=timeout)
