"""Provider clients — tests via httpx.MockTransport."""
from __future__ import annotations

import httpx
import pytest

from booktrans.translators import (GeminiTranslator, MistralTranslator,
                                    OllamaTranslator, OpenAITranslator,
                                    TranslationError)
from booktrans.translators.base import SEG_DELIM


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def _ok_chat_response(parts):
    body = f"\n{SEG_DELIM}\n".join(parts)
    return {"choices": [{"message": {"content": body}}]}


# ---- OpenAI -----------------------------------------------------------

def test_openai_sends_bearer_and_model():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = req.read()
        return httpx.Response(200, json=_ok_chat_response(["bonjour", "monde"]))

    t = OpenAITranslator(model="gpt-4o-mini", api_key="sk-x",
                         client=_client(handler))
    out = t.translate(["hello", "world"], target_lang="French")
    assert out == ["bonjour", "monde"]
    assert "/v1/chat/completions" in seen["url"]
    assert seen["auth"] == "Bearer sk-x"
    assert b"gpt-4o-mini" in seen["body"]


def test_openai_compatible_base_url():
    def handler(req):
        assert "ollama.example" in str(req.url)
        return httpx.Response(200, json=_ok_chat_response(["x"]))
    t = OpenAITranslator(model="m", api_key=None,
                         base_url="http://ollama.example/v1",
                         client=_client(handler))
    assert t.translate(["a"], target_lang="French") == ["x"]


def test_openai_raises_on_http_error():
    def handler(req):
        return httpx.Response(500, text="boom")
    t = OpenAITranslator(model="m", api_key="k", client=_client(handler))
    with pytest.raises(TranslationError):
        t.translate(["a"], target_lang="French")


def test_openai_raises_on_segment_count_mismatch():
    def handler(req):
        return httpx.Response(200, json=_ok_chat_response(["only-one"]))
    t = OpenAITranslator(model="m", api_key="k", client=_client(handler))
    with pytest.raises(TranslationError):
        t.translate(["a", "b"], target_lang="French")


# ---- Gemini -----------------------------------------------------------

def test_gemini_sends_key_as_query_param():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["body"] = req.read()
        body_text = f"\n{SEG_DELIM}\n".join(["bonjour"])
        return httpx.Response(200, json={
            "candidates": [{"content": {"parts": [{"text": body_text}]}}]
        })

    t = GeminiTranslator(model="gemini-1.5-flash", api_key="g-key",
                          client=_client(handler))
    out = t.translate(["hello"], target_lang="French")
    assert out == ["bonjour"]
    assert "key=g-key" in seen["url"]
    assert "/models/gemini-1.5-flash:generateContent" in seen["url"]


# ---- Mistral ----------------------------------------------------------

def test_mistral_uses_chat_completions():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        seen["auth"] = req.headers.get("authorization")
        return httpx.Response(200,
                               json=_ok_chat_response(["bonjour", "monde"]))

    t = MistralTranslator(model="mistral-large-latest", api_key="m-key",
                           client=_client(handler))
    out = t.translate(["hello", "world"], target_lang="French")
    assert out == ["bonjour", "monde"]
    assert "api.mistral.ai" in seen["url"]
    assert seen["auth"] == "Bearer m-key"


# ---- Ollama -----------------------------------------------------------

def test_ollama_uses_local_chat_endpoint():
    seen = {}

    def handler(req):
        seen["url"] = str(req.url)
        body_text = f"\n{SEG_DELIM}\n".join(["bonjour", "monde"])
        return httpx.Response(200, json={
            "message": {"content": body_text}
        })

    t = OllamaTranslator(model="llama3.1:8b", client=_client(handler))
    assert t.translate(["hello", "world"],
                       target_lang="French") == ["bonjour", "monde"]
    assert "/api/chat" in seen["url"]


def test_ollama_handles_missing_message():
    def handler(req):
        return httpx.Response(200, json={"unexpected": True})
    t = OllamaTranslator(model="m", client=_client(handler))
    with pytest.raises(TranslationError):
        t.translate(["a"], target_lang="French")


# ---- factory ----------------------------------------------------------

def test_make_translator_dispatches_by_name():
    from booktrans.translators import make_translator
    t = make_translator("openai", model="m", api_key="x")
    assert t.name == "openai"
    t = make_translator("ollama", model="m")
    assert t.name == "ollama"
    with pytest.raises(ValueError):
        make_translator("nope", model="m")
