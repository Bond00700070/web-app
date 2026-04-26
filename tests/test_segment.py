"""Segmenter tests."""
from __future__ import annotations

import pytest

from booktrans.segment import (pack_sentences, segment_text, split_sentences)


def test_split_sentences_basic():
    assert split_sentences("Hi there. How are you? I am well!") == [
        "Hi there.", "How are you?", "I am well!",
    ]


def test_split_sentences_abbreviations():
    out = split_sentences("Dr. Smith met Mr. Jones at 5 p.m. Then he left.")
    # All of "Dr.", "Mr.", and "p.m." are abbreviation guards, so we do
    # NOT split inside the first clause. The split only happens after
    # "Then he left."
    assert out == ["Dr. Smith met Mr. Jones at 5 p.m. Then he left."]


def test_split_sentences_unicode_ellipsis():
    assert split_sentences("First… Second.") == ["First…", "Second."]


def test_pack_sentences_respects_max():
    sents = ["A " * 5, "B " * 5, "C " * 5]
    chunks = pack_sentences(sents, max_chars=20)
    for c in chunks:
        assert len(c) <= 20


def test_pack_sentences_force_breaks_long_sentence():
    long = "x" * 1000
    chunks = pack_sentences([long], max_chars=300)
    assert all(len(c) <= 300 for c in chunks)
    assert "".join(chunks) == long


def test_segment_text_assigns_stable_ids():
    segs = segment_text("Hello world. Second sentence.",
                        node_path="ch::1", max_chars=100)
    assert [s.id for s in segs] == ["ch::1#0"]
    # If we re-call, IDs are deterministic.
    again = segment_text("Hello world. Second sentence.",
                         node_path="ch::1", max_chars=100)
    assert [s.id for s in again] == ["ch::1#0"]


def test_segment_text_packs_into_multiple_when_long():
    para = ("Sentence one is short. " * 60).strip()
    segs = segment_text(para, node_path="x::0", max_chars=200)
    assert len(segs) > 1
    assert all(len(s.text) <= 200 for s in segs)


def test_segment_text_collapses_whitespace():
    segs = segment_text("Line one.\n\n  Line two.", node_path="x::0")
    assert len(segs) == 1
    assert "\n" not in segs[0].text


def test_segment_text_ignores_empty():
    assert segment_text("   ", node_path="x::0") == []
