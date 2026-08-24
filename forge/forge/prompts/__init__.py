"""Loads the .md prompt files shipped alongside this package."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

_DIR = Path(__file__).resolve().parent


@lru_cache(maxsize=None)
def load(name: str) -> str:
    path = _DIR / f"{name}.md"
    return path.read_text(encoding="utf-8")
