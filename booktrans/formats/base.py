"""Base types for format handlers."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Protocol


@dataclass(frozen=True)
class TextLeaf:
    """An atomic translatable text unit inside a document.

    `id` is stable across runs and used as the segment ID prefix.
    """
    id: str
    text: str


class Document(Protocol):
    """Format-handler interface."""
    path: Path

    def leaves(self) -> List[TextLeaf]: ...

    def write(self, out_path: Path,
              replacements: Dict[str, str]) -> None: ...
