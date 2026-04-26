"""Sentence-aware segmentation with length cap and stable IDs.

A *segment* is a unit of text we hand to the translator. Each segment
carries a stable ID derived from the source `(node_path, index)` so a
re-run can pick up exactly where it left off.

We never split inside a sentence, but if a single sentence is longer
than `max_chars` (rare in real text) we break on the nearest space.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Iterable, List


# Common abbreviations whose trailing dot is *not* a sentence end.
_ABBREVS = {
    "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "mt", "fig",
    "vs", "etc", "e.g", "i.e", "no", "vol", "ch", "pg", "p", "pp",
    "u.s", "u.k", "u.s.a", "ltd", "inc", "co",
    "a.m", "p.m",
}

_SENT_END = re.compile(r'([.!?…]+)(["\')\]]?\s+|$)', re.UNICODE)
_WS = re.compile(r"\s+", re.UNICODE)


@dataclass(frozen=True)
class Segment:
    """One translatable unit."""
    id: str
    node_path: str        # e.g. "OEBPS/ch01.xhtml::para[3]" or "1::cue[12]"
    index: int            # 0-based index within that node
    text: str

    def with_translation(self, translated: str) -> "Segment":
        return Segment(self.id, self.node_path, self.index, translated)


def split_sentences(text: str) -> List[str]:
    """Split a paragraph into sentences with abbreviation guards."""
    if not text:
        return []
    parts: list[str] = []
    last = 0
    for m in _SENT_END.finditer(text):
        end = m.end()
        candidate = text[last:end].strip()
        # Look at the word right before the punctuation; if it's an
        # abbreviation we don't split here. Split on whitespace only so
        # multi-dot abbreviations like "p.m" or "u.s" survive.
        head = text[last:m.start()].rstrip()
        last_token = head.rsplit(None, 1)[-1] if head else ""
        word = last_token.rstrip(".!?,;:").lower()
        if word in _ABBREVS:
            continue
        if candidate:
            parts.append(candidate)
        last = end
    tail = text[last:].strip()
    if tail:
        parts.append(tail)
    return parts


def _force_break(s: str, max_chars: int) -> List[str]:
    """Last-resort break for a single oversized sentence — on whitespace."""
    out: list[str] = []
    while len(s) > max_chars:
        cut = s.rfind(" ", 0, max_chars)
        if cut <= 0:
            cut = max_chars
        out.append(s[:cut].rstrip())
        s = s[cut:].lstrip()
    if s:
        out.append(s)
    return out


def pack_sentences(sentences: Iterable[str], *, max_chars: int) -> List[str]:
    """Greedy-pack sentences into chunks <= max_chars."""
    chunks: list[str] = []
    cur: list[str] = []
    cur_len = 0
    for s in sentences:
        s = s.strip()
        if not s:
            continue
        if len(s) > max_chars:
            if cur:
                chunks.append(" ".join(cur))
                cur, cur_len = [], 0
            chunks.extend(_force_break(s, max_chars))
            continue
        # +1 for the joining space
        if cur and cur_len + 1 + len(s) > max_chars:
            chunks.append(" ".join(cur))
            cur, cur_len = [], 0
        cur.append(s)
        cur_len += (1 if cur_len else 0) + len(s)
    if cur:
        chunks.append(" ".join(cur))
    return chunks


def segment_text(text: str, *, node_path: str,
                 max_chars: int = 600) -> List[Segment]:
    """Split a single text node into stable, length-bounded segments."""
    text = _WS.sub(" ", text).strip()
    if not text:
        return []
    sents = split_sentences(text)
    chunks = pack_sentences(sents, max_chars=max_chars)
    return [
        Segment(
            id=f"{node_path}#{i}",
            node_path=node_path,
            index=i,
            text=chunk,
        )
        for i, chunk in enumerate(chunks)
    ]
