"""Safe image discovery."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, UnidentifiedImageError

from .config import SUPPORTED_IMAGE_SUFFIXES
from .sorting import natural_sorted


def discover_images(folder: Path) -> list[Path]:
    """Return valid image files directly inside ``folder`` in natural order."""
    if not folder.is_dir():
        return []
    images = [
        path
        for path in folder.iterdir()
        if path.is_file() and path.suffix.lower() in SUPPORTED_IMAGE_SUFFIXES and is_readable_image(path)
    ]
    return natural_sorted(images)


def is_readable_image(path: Path) -> bool:
    """Check that Pillow recognizes and can verify the image data."""
    try:
        with Image.open(path) as image:
            image.verify()
        return True
    except (OSError, UnidentifiedImageError, ValueError, Image.DecompressionBombError):
        return False
