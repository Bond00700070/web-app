"""Translator providers."""
from .base import Translator, TranslationError, build_prompt
from .openai import OpenAITranslator
from .gemini import GeminiTranslator
from .mistral import MistralTranslator
from .ollama import OllamaTranslator
from .xai import XaiTranslator
from .stub import StubTranslator, EchoTranslator

__all__ = [
    "Translator", "TranslationError", "build_prompt",
    "OpenAITranslator", "GeminiTranslator", "MistralTranslator",
    "OllamaTranslator",
    "XaiTranslator",
    "StubTranslator", "EchoTranslator",
]


def make_translator(provider: str, *, model: str,
                    api_key: str | None = None,
                    base_url: str | None = None,
                    client=None) -> Translator:
    """Factory: name → Translator instance."""
    p = provider.lower()
    if p == "openai":
        return OpenAITranslator(model=model, api_key=api_key,
                                 base_url=base_url, client=client)
    if p == "gemini":
        return GeminiTranslator(model=model, api_key=api_key, client=client)
    if p == "mistral":
        return MistralTranslator(model=model, api_key=api_key, client=client)
    if p == "ollama":
        return OllamaTranslator(model=model, base_url=base_url, client=client)
    if p == "xai":
        return XaiTranslator(model=model, api_key=api_key,
                             base_url=base_url, client=client)
    if p == "echo":
        return EchoTranslator()
    if p == "stub":
        return StubTranslator()
    raise ValueError(f"unknown provider: {provider}")
