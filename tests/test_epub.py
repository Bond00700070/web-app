"""EPUB round-trip tests."""
from __future__ import annotations

import zipfile
from pathlib import Path

from booktrans.formats.epub import EpubDocument

from .conftest import make_minimal_epub


def test_epub_extracts_text_nodes(tmp_path):
    src = tmp_path / "in.epub"
    make_minimal_epub(src, body_html="""
        <p>Hello world.</p>
        <p>Second paragraph <em>with emphasis</em> here.</p>
        <p>Third.</p>
    """)
    doc = EpubDocument(src)
    leaves = doc.leaves()
    texts = [l.text.strip() for l in leaves]
    # We get separate leaves for top-level text, the <em>'s text, and the
    # tail after the </em>.
    assert "Chapter One" in texts
    assert "Hello world." in texts
    assert any("Second paragraph" in t for t in texts)
    assert "with emphasis" in texts


def test_epub_round_trip_preserves_other_zip_entries(tmp_path):
    src = tmp_path / "in.epub"
    make_minimal_epub(src, body_html="<p>Hello world.</p>")
    doc = EpubDocument(src)
    leaves = doc.leaves()
    target = next(l for l in leaves if l.text.strip() == "Hello world.")

    out = tmp_path / "out.epub"
    doc.write(out, replacements={target.id: "Bonjour le monde."})

    with zipfile.ZipFile(out) as z:
        names = sorted(z.namelist())
        assert "META-INF/container.xml" in names
        assert "OEBPS/content.opf" in names
        assert "mimetype" in names
        chapter = z.read("OEBPS/ch01.xhtml").decode("utf-8")
    assert "Bonjour le monde." in chapter
    assert "Hello world." not in chapter


def test_epub_skips_script_and_style(tmp_path):
    src = tmp_path / "in.epub"
    make_minimal_epub(src, body_html="""
        <script>var x = 1;</script>
        <style>.x{color:red;}</style>
        <p>Visible body.</p>
    """)
    doc = EpubDocument(src)
    texts = [l.text for l in doc.leaves()]
    assert "Visible body." in texts
    assert not any("var x" in t for t in texts)
    assert not any("color:red" in t for t in texts)


def test_epub_partial_replacement_preserves_source(tmp_path):
    src = tmp_path / "in.epub"
    make_minimal_epub(src,
                       body_html="<p>One.</p><p>Two.</p><p>Three.</p>")
    doc = EpubDocument(src)
    out = tmp_path / "out.epub"
    doc.write(out, replacements={})  # nothing to translate
    with zipfile.ZipFile(out) as z:
        chapter = z.read("OEBPS/ch01.xhtml").decode("utf-8")
    assert "One." in chapter and "Two." in chapter and "Three." in chapter
