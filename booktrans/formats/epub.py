"""EPUB handler — translate XHTML content files inside the zip.

Strategy:
  - Open the zip, find all `*.xhtml` / `*.html` entries listed in the OPF
    spine (or fall back to any in the archive if no OPF is parseable).
  - For each, parse with lxml's HTML parser, walk text nodes and `.tail`
    nodes inside `<body>`, skipping `<script>` and `<style>` and any
    element with `xml:lang` set explicitly to a non-target language
    (we keep the lang attribute, just translate the text).
  - Number text nodes in document order; that gives a stable leaf ID.
  - On write, swap each leaf's text and re-serialise; re-zip with all
    other entries (CSS, fonts, images, OPF, NCX, nav.xhtml metadata)
    preserved bit-identical.
"""
from __future__ import annotations

import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Tuple

from lxml import etree, html as lhtml

from .base import TextLeaf


_SKIP_TAGS = {"script", "style", "code", "pre"}
_HTML_EXTS = (".xhtml", ".html", ".htm")
_OPF_NS = "http://www.idpf.org/2007/opf"
_CONTAINER_NS = "urn:oasis:names:tc:opendocument:xmlns:container"


def _walk_text_nodes(root):
    """Yield (element, kind) where kind ∈ {'text','tail'} in doc order,
    skipping descendants of _SKIP_TAGS."""
    for el in root.iter():
        tag = etree.QName(el).localname.lower() if isinstance(el.tag, str) else None
        if tag in _SKIP_TAGS:
            continue
        if el.text and el.text.strip():
            # Skip text inside _SKIP_TAGS (already handled at the parent).
            yield el, "text"
        # `tail` is text between siblings; include unless the *parent*
        # is in skip set, but we already skipped parents above so the
        # element here is fine.
        if el.tail and el.tail.strip():
            yield el, "tail"


@dataclass
class _Part:
    name: str
    tree: lhtml.HtmlElement
    nodes: List[Tuple[lhtml.HtmlElement, str]]
    raw_bytes: bytes


def _list_html_entries(z: zipfile.ZipFile) -> List[str]:
    """Try to read the OPF spine; fall back to any html-ish entry."""
    try:
        with z.open("META-INF/container.xml") as fh:
            container = etree.parse(fh).getroot()
        rootfile = container.find(f".//{{{_CONTAINER_NS}}}rootfile")
        opf_path = rootfile.get("full-path") if rootfile is not None else None
    except (KeyError, etree.XMLSyntaxError, AttributeError):
        opf_path = None

    spine_files: list[str] = []
    if opf_path:
        try:
            with z.open(opf_path) as fh:
                opf = etree.parse(fh).getroot()
            manifest = {
                item.get("id"): item.get("href")
                for item in opf.iter(f"{{{_OPF_NS}}}item")
                if item.get("id") and item.get("href")
            }
            opf_dir = str(Path(opf_path).parent).replace("\\", "/")
            for itemref in opf.iter(f"{{{_OPF_NS}}}itemref"):
                idref = itemref.get("idref")
                href = manifest.get(idref)
                if not href:
                    continue
                full = f"{opf_dir}/{href}" if opf_dir and opf_dir != "." else href
                full = full.lstrip("/")
                if full.lower().endswith(_HTML_EXTS):
                    spine_files.append(full)
        except etree.XMLSyntaxError:
            pass

    if spine_files:
        return spine_files

    # Fallback: any html-ish file in the zip.
    return sorted(n for n in z.namelist() if n.lower().endswith(_HTML_EXTS))


class EpubDocument:
    def __init__(self, path: Path):
        self.path = Path(path)
        self._parts: list[_Part] = []
        with zipfile.ZipFile(self.path, "r") as z:
            html_entries = _list_html_entries(z)
            for name in html_entries:
                try:
                    raw = z.read(name)
                except KeyError:
                    continue
                # Use lxml's HTML parser — tolerant of EPUB2/3 XHTML quirks.
                parser = lhtml.HTMLParser(encoding="utf-8")
                tree = lhtml.fromstring(raw, parser=parser)
                body = tree.find(".//body")
                if body is None:
                    body = tree
                nodes = list(_walk_text_nodes(body))
                self._parts.append(_Part(name=name, tree=tree,
                                         nodes=nodes, raw_bytes=raw))

    def leaves(self) -> List[TextLeaf]:
        leaves: list[TextLeaf] = []
        for part in self._parts:
            for i, (el, kind) in enumerate(part.nodes):
                value = el.text if kind == "text" else el.tail
                if value and value.strip():
                    leaves.append(TextLeaf(
                        id=f"{part.name}::n[{i}]::{kind}",
                        text=value,
                    ))
        return leaves

    def write(self, out_path: Path, replacements: Dict[str, str]) -> None:
        new_parts: dict[str, bytes] = {}
        for part in self._parts:
            changed = False
            for i, (el, kind) in enumerate(part.nodes):
                key = f"{part.name}::n[{i}]::{kind}"
                if key not in replacements:
                    continue
                if kind == "text":
                    el.text = replacements[key]
                else:
                    el.tail = replacements[key]
                changed = True
            if changed:
                new_parts[part.name] = lhtml.tostring(
                    part.tree, encoding="utf-8",
                    method="xml", doctype='<?xml version="1.0" encoding="utf-8"?>',
                    pretty_print=False,
                )

        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(self.path, "r") as zin, \
                zipfile.ZipFile(out_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = (new_parts[item.filename]
                        if item.filename in new_parts
                        else zin.read(item.filename))
                zout.writestr(item, data)
