"""Document format handlers (EPUB / DOCX / SRT).

Each handler exposes a `Document` with:
  - `leaves()`     → ordered list of `TextLeaf` (translatable text units)
  - `write(out, replacements)` → writes a new file with leaves replaced

`replacements` maps `leaf.id → translated text`. Leaves not present in
the mapping keep their original text — that's what makes partial / failed
runs still produce a readable output file.
"""
from __future__ import annotations

from pathlib import Path

from .base import Document, TextLeaf
from .epub import EpubDocument
from .docx import DocxDocument
from .srt import SrtDocument


__all__ = ["Document", "TextLeaf", "open_document",
           "EpubDocument", "DocxDocument", "SrtDocument"]


def open_document(path: Path) -> Document:
    p = Path(path)
    suf = p.suffix.lower()
    if suf == ".epub":
        return EpubDocument(p)
    if suf == ".docx":
        return DocxDocument(p)
    if suf == ".srt":
        return SrtDocument(p)
    raise ValueError(f"unsupported file type: {suf}")
