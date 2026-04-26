"""SRT round-trip tests."""
from __future__ import annotations

from pathlib import Path

from booktrans.formats.srt import SrtDocument

from .conftest import SRT_SAMPLE


def test_srt_extracts_each_cue_body(tmp_path):
    src = tmp_path / "in.srt"
    src.write_text(SRT_SAMPLE, encoding="utf-8")
    doc = SrtDocument(src)
    leaves = doc.leaves()
    assert len(leaves) == 3
    assert leaves[0].text == "Hello world."
    assert leaves[1].text == "Second cue.\nThis is a continuation."
    assert leaves[2].text == "Third one!"


def test_srt_round_trip_preserves_timings(tmp_path):
    src = tmp_path / "in.srt"
    src.write_text(SRT_SAMPLE, encoding="utf-8")
    doc = SrtDocument(src)
    out = tmp_path / "out.srt"
    doc.write(out, replacements={
        "cue::0": "Bonjour le monde.",
        "cue::1": "Deuxième cue.\nCeci est une suite.",
    })
    written = out.read_text(encoding="utf-8")
    # Timings preserved.
    assert "00:00:01,000 --> 00:00:03,000" in written
    assert "00:00:04,000 --> 00:00:06,000" in written
    assert "00:00:07,500 --> 00:00:09,500" in written
    # Translated text in.
    assert "Bonjour le monde." in written
    assert "Deuxième cue." in written
    # Untranslated cue keeps source.
    assert "Third one!" in written
    # Cue numbers preserved.
    assert written.startswith("1\n")


def test_srt_handles_bom(tmp_path):
    src = tmp_path / "bom.srt"
    src.write_text("\ufeff" + SRT_SAMPLE, encoding="utf-8")
    doc = SrtDocument(src)
    assert len(doc.leaves()) == 3


def test_srt_partial_replacement_keeps_originals(tmp_path):
    src = tmp_path / "in.srt"
    src.write_text(SRT_SAMPLE, encoding="utf-8")
    doc = SrtDocument(src)
    out = tmp_path / "out.srt"
    doc.write(out, replacements={})
    assert "Hello world." in out.read_text(encoding="utf-8")
