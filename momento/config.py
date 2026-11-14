"""Application defaults and supported input formats."""

from __future__ import annotations

APP_NAME = "Momento"
SUPPORTED_IMAGE_SUFFIXES = frozenset(
    {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp", ".tif", ".tiff"}
)
DEFAULT_DIMENSIONS = {"16:9": (1920, 1080), "4:3": (1440, 1080)}
MIN_DIMENSION = 160
MAX_DIMENSION = 7680
THUMBNAIL_SIZE = (150, 100)

