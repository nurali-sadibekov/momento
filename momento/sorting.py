"""Filename ordering helpers."""

from __future__ import annotations

import re
from pathlib import Path

_PARTS = re.compile(r"(\d+)")


def natural_key(path: Path) -> tuple[str | int, ...]:
    """Produce a case-insensitive natural sort key for a filename."""
    return tuple(int(part) if part.isdigit() else part.casefold() for part in _PARTS.split(path.name))


def natural_sorted(paths: list[Path]) -> list[Path]:
    """Sort paths by filename, with numeric portions in numeric order."""
    return sorted(paths, key=natural_key)

