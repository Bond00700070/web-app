"""SRT subtitle handler."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List

from .base import TextLeaf


_BOM = "\ufeff"


@dataclass
class _Cue:
    number: str
    timing: str
    text: str  # the cue body, with original line-breaks preserved


def _parse(content: str) -> List[_Cue]:
    if content.startswith(_BOM):
        content = content[1:]
    # Normalise line endings.
    content = content.replace("\r\n", "\n").replace("\r", "\n")
    blocks = re.split(r"\n{2,}", content.strip("\n"))
    cues: list[_Cue] = []
    for block in blocks:
        if not block.strip():
            continue
        lines = block.split("\n")
        if len(lines) < 2:
            continue
        # First line: cue number; second: timing; rest: body.
        number = lines[0].strip()
        timing = lines[1].strip()
        if "-->" not in timing:
            # Some files omit the cue index; treat first line as timing.
            number = ""
            timing = lines[0].strip()
            body = "\n".join(lines[1:])
        else:
            body = "\n".join(lines[2:])
        cues.append(_Cue(number=number, timing=timing, text=body.rstrip()))
    return cues


def _serialise(cues: List[_Cue]) -> str:
    out: list[str] = []
    for i, c in enumerate(cues, start=1):
        num = c.number or str(i)
        out.append(num)
        out.append(c.timing)
        out.append(c.text)
        out.append("")
    return "\n".join(out).rstrip() + "\n"


class SrtDocument:
    def __init__(self, path: Path):
        self.path = Path(path)
        text = self.path.read_text(encoding="utf-8-sig")
        self._cues = _parse(text)

    def leaves(self) -> List[TextLeaf]:
        leaves: list[TextLeaf] = []
        for i, c in enumerate(self._cues):
            if not c.text.strip():
                continue
            leaves.append(TextLeaf(id=f"cue::{i}", text=c.text))
        return leaves

    def write(self, out_path: Path, replacements: Dict[str, str]) -> None:
        cues = list(self._cues)
        for i, c in enumerate(cues):
            new = replacements.get(f"cue::{i}")
            if new is not None:
                cues[i] = _Cue(c.number, c.timing, new)
        Path(out_path).write_text(_serialise(cues), encoding="utf-8")
