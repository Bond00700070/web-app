"""Runtime settings — provider keys + storage roots.

Env-driven by default; pass `Settings(...)` explicitly for tests.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional


def _env(name: str) -> Optional[str]:
    val = os.environ.get(name)
    return val or None


@dataclass
class Settings:
    data_dir: Path = field(default_factory=lambda: Path(
        os.environ.get("BOOKTRANS_DATA",
                        str(Path.home() / ".booktrans"))))
    openai_api_key: Optional[str] = field(default_factory=lambda:
                                          _env("OPENAI_API_KEY"))
    openai_base_url: Optional[str] = field(default_factory=lambda:
                                           _env("OPENAI_BASE_URL"))
    gemini_api_key: Optional[str] = field(default_factory=lambda:
                                          _env("GEMINI_API_KEY"))
    mistral_api_key: Optional[str] = field(default_factory=lambda:
                                           _env("MISTRAL_API_KEY"))
    ollama_base_url: Optional[str] = field(default_factory=lambda:
                                           _env("OLLAMA_BASE_URL"))
    xai_api_key: Optional[str] = field(default_factory=lambda:
                                       _env("XAI_API_KEY"))
    xai_base_url: Optional[str] = field(default_factory=lambda:
                                        _env("XAI_BASE_URL"))

    def ensure(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        (self.data_dir / "uploads").mkdir(exist_ok=True)
        (self.data_dir / "outputs").mkdir(exist_ok=True)

    @property
    def db_path(self) -> Path:
        return self.data_dir / "booktrans.sqlite3"

    @property
    def uploads_dir(self) -> Path:
        return self.data_dir / "uploads"

    @property
    def outputs_dir(self) -> Path:
        return self.data_dir / "outputs"
