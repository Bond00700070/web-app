"""Test-only translators (no network)."""
from __future__ import annotations

from typing import List


class StubTranslator:
    """Returns 'TR(<lang>):<text>' so tests can assert content flowed through."""
    name = "stub"

    def translate(self, texts: List[str], *, target_lang: str,
                  source_lang: str | None = None) -> List[str]:
        return [f"TR({target_lang}):{t}" for t in texts]


class EchoTranslator:
    """Returns the input unchanged. Useful as a 'no-op' provider."""
    name = "echo"

    def translate(self, texts: List[str], *, target_lang: str,
                  source_lang: str | None = None) -> List[str]:
        return list(texts)
