"""Translator interface + shared prompt builder."""
from __future__ import annotations

from typing import List, Protocol


class TranslationError(RuntimeError):
    """Raised when a provider call cannot be completed."""


class Translator(Protocol):
    """Translates a list of strings to a target language.

    The output list is the same length as the input list, in the same
    order. Implementations must preserve segment boundaries — i.e. they
    must not concatenate or drop entries.
    """

    name: str

    def translate(self, texts: List[str], *, target_lang: str,
                  source_lang: str | None = None) -> List[str]: ...


SYSTEM_PROMPT = (
    "You are a professional translator. Translate every numbered segment "
    "below into {target_lang}. Preserve the meaning, tone, and any inline "
    "punctuation. Do not add commentary, do not merge or split segments, "
    "and do not number your output. Return one translated segment per "
    "input line, in the same order, separated by the exact delimiter "
    "'<<<SEG>>>' on its own line. If a segment is already in "
    "{target_lang}, return it unchanged."
)


SEG_DELIM = "<<<SEG>>>"


def build_prompt(texts: List[str], *, target_lang: str,
                 source_lang: str | None = None) -> tuple[str, str]:
    """Return (system_prompt, user_prompt)."""
    sys = SYSTEM_PROMPT.format(target_lang=target_lang)
    if source_lang:
        sys += f"\nThe source language is {source_lang}."
    user = f"\n{SEG_DELIM}\n".join(texts)
    return sys, user


def parse_delimited(reply: str, expected: int) -> List[str]:
    """Split a provider reply on the segment delimiter and validate count."""
    out = [chunk.strip() for chunk in reply.split(SEG_DELIM)]
    # Some providers like to add a trailing empty line; strip those.
    while out and not out[-1]:
        out.pop()
    if len(out) != expected:
        raise TranslationError(
            f"provider returned {len(out)} segments, expected {expected}"
        )
    return out
