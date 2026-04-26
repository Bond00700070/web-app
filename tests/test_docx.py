"""DOCX round-trip tests."""
from __future__ import annotations

import zipfile
from pathlib import Path

from booktrans.formats.docx import DocxDocument

from .conftest import make_minimal_docx


def test_docx_extracts_paragraph_runs(tmp_path):
    src = tmp_path / "in.docx"
    make_minimal_docx(src, paragraphs=["Hello.", "World.", "Third one."])
    doc = DocxDocument(src)
    leaves = doc.leaves()
    assert [l.text for l in leaves] == ["Hello.", "World.", "Third one."]


def test_docx_round_trip_preserves_other_parts(tmp_path):
    src = tmp_path / "in.docx"
    make_minimal_docx(src, paragraphs=["Hello.", "World."])
    doc = DocxDocument(src)
    leaves = doc.leaves()
    out = tmp_path / "out.docx"
    doc.write(out, replacements={
        leaves[0].id: "Bonjour.",
        leaves[1].id: "Monde.",
    })

    with zipfile.ZipFile(out) as z:
        # Same set of parts.
        assert sorted(z.namelist()) == sorted([
            "[Content_Types].xml", "_rels/.rels", "word/document.xml",
        ])
        document = z.read("word/document.xml").decode("utf-8")
    # Both translations made it in.
    assert "Bonjour." in document
    assert "Monde." in document
    # Original gone.
    assert "Hello." not in document
    assert "World." not in document


def test_docx_partial_replacement_leaves_unchanged_text(tmp_path):
    src = tmp_path / "in.docx"
    make_minimal_docx(src, paragraphs=["Alpha.", "Beta.", "Gamma."])
    doc = DocxDocument(src)
    leaves = doc.leaves()
    out = tmp_path / "out.docx"
    doc.write(out, replacements={leaves[1].id: "Beta-fr."})
    with zipfile.ZipFile(out) as z:
        document = z.read("word/document.xml").decode("utf-8")
    assert "Alpha." in document
    assert "Gamma." in document
    assert "Beta-fr." in document
    assert ">Beta.<" not in document  # replaced
