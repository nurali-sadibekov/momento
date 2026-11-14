"""Safe image discovery and thumbnail generation."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageOps, UnidentifiedImageError

from .config import SUPPORTED_IMAGE_SUFFIXES, THUMBNAIL_SIZE


def discover_images(folder: Path) -> list[Path]:
    """Return valid image files directly inside ``folder`` in natural order."""
    from .sorting import natural_sorted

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


def create_thumbnail(path: Path) -> Image.Image:
    """Return an oriented RGB thumbnail on a neutral background."""
    with Image.open(path) as image:
        frame = image.copy()
        if getattr(frame, "is_animated", False):
            frame.seek(0)
            frame = frame.copy()
        frame = ImageOps.exif_transpose(frame).convert("RGB")
        frame.thumbnail(THUMBNAIL_SIZE, Image.Resampling.LANCZOS)
        thumbnail = Image.new("RGB", THUMBNAIL_SIZE, "#1e293b")
        thumbnail.paste(frame, ((THUMBNAIL_SIZE[0] - frame.width) // 2, (THUMBNAIL_SIZE[1] - frame.height) // 2))
        return thumbnail

