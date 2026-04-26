"""DOCX handler — replace runs of <w:t> text inside the OOXML payload.

We translate every `<w:t>` (text) element in `word/document.xml`,
`word/header*.xml`, `word/footer*.xml`, and `word/footnotes.xml` if
present. Everything else (styles, runs, images, tables, fields) is
preserved byte-identical via re-zipping the original archive entries.
"""
from __future__ import annotations

import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from lxml import etree

from .base import TextLeaf


W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
W_T = f"{{{W_NS}}}t"

# Files in a docx zip whose <w:t> elements we should translate.
_TARGET_PARTS = (
    "word/document.xml",
    "word/footnotes.xml",
    "word/endnotes.xml",
    "word/comments.xml",
)
_TARGET_PREFIXES = ("word/header", "word/footer")


@dataclass
class _Part:
    name: str
    tree: etree._ElementTree
    elements: List[etree._Element]  # in document order


def _is_target(name: str) -> bool:
    if name in _TARGET_PARTS:
        return True
    base = Path(name).name
    return any(name.startswith(p) for p in _TARGET_PREFIXES) and base.endswith(".xml")


class DocxDocument:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._parts: list[_Part] = []
        with zipfile.ZipFile(self.path, "r") as z:
            self._names = z.namelist()
            for name in self._names:
                if not _is_target(name):
                    continue
                with z.open(name) as fh:
                    tree = etree.parse(fh)
                elements = tree.getroot().iter(W_T)
                self._parts.append(_Part(name=name, tree=tree,
                                         elements=list(elements)))

    def leaves(self) -> List[TextLeaf]:
        leaves: list[TextLeaf] = []
        for part in self._parts:
            for i, el in enumerate(part.elements):
                if el.text and el.text.strip():
                    leaves.append(TextLeaf(
                        id=f"{part.name}::t[{i}]",
                        text=el.text,
                    ))
        return leaves

    def write(self, out_path: Path, replacements: Dict[str, str]) -> None:
        # Apply replacements in-memory.
        new_parts: dict[str, bytes] = {}
        for part in self._parts:
            changed = False
            for i, el in enumerate(part.elements):
                key = f"{part.name}::t[{i}]"
                if key in replacements:
                    el.text = replacements[key]
                    changed = True
            if changed:
                new_parts[part.name] = etree.tostring(
                    part.tree, xml_declaration=True, encoding="UTF-8",
                    standalone=True,
                )

        # Re-zip: preserve every original entry except the replaced ones.
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(self.path, "r") as zin, \
                zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = (new_parts[item.filename]
                        if item.filename in new_parts
                        else zin.read(item.filename))
                zout.writestr(item, data)
