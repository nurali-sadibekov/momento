"""Validated, immutable inputs for a slideshow render."""

from __future__ import annotations

from dataclasses import dataclass
from math import isclose
from pathlib import Path

from .config import (
    MAX_DIMENSION,
    MAX_FPS,
    MIN_DIMENSION,
    MIN_FPS,
    SUPPORTED_IMAGE_SUFFIXES,
)


class ValidationError(ValueError):
    """An input cannot be used for the requested video."""


def orientation_for_resolution(width: int, height: int) -> str | None:
    """Infer the supported orientation from a resolution, if it matches."""
    if width <= 0 or height <= 0:
        return None
    ratio = width / height
    if isclose(ratio, 16 / 9, rel_tol=0.005):
        return "16:9"
    if isclose(ratio, 4 / 3, rel_tol=0.005):
        return "4:3"
    return None


@dataclass(frozen=True, slots=True)
class RenderRequest:
    """All user-selected parameters required to render a slideshow."""

    images: tuple[Path, ...]
    audio: Path
    output: Path
    width: int
    height: int
    fps: int = 60

    def validate(self) -> None:
        """Raise :class:`ValidationError` when the request is inconsistent."""
        if not self.images:
            raise ValidationError("Choose a folder containing at least one supported image.")
        if len(set(self.images)) != len(self.images):
            raise ValidationError("The image list contains duplicate paths.")
        if len(self.images) > 100_000:
            raise ValidationError("The slideshow cannot contain more than 100,000 images.")
        for path in self.images:
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_IMAGE_SUFFIXES:
                raise ValidationError(f"Image is missing or unsupported: {path}")
        if not self.audio.is_file():
            raise ValidationError(f"The selected audio file does not exist: {self.audio}")
        if self.output.resolve() in {path.resolve() for path in self.images}:
            raise ValidationError("The output file cannot overwrite one of the source images.")
        if self.output.suffix.lower() != ".mp4":
            raise ValidationError("The output filename must end in .mp4.")
        if self.width < MIN_DIMENSION or self.width > MAX_DIMENSION:
            raise ValidationError(f"Width must be between {MIN_DIMENSION} and {MAX_DIMENSION} pixels.")
        if self.height < MIN_DIMENSION or self.height > MAX_DIMENSION:
            raise ValidationError(f"Height must be between {MIN_DIMENSION} and {MAX_DIMENSION} pixels.")
        if orientation_for_resolution(self.width, self.height) is None:
            raise ValidationError("Resolution must match either 16:9 or 4:3 orientation.")
        if self.width * self.height > 33_177_600:
            raise ValidationError("The selected resolution exceeds the 8K pixel limit.")
        if self.width % 2 or self.height % 2:
            raise ValidationError("Width and height must be even numbers for standard MP4 video.")
        if self.fps < MIN_FPS or self.fps > MAX_FPS:
            raise ValidationError(f"Frame rate must be between {MIN_FPS} and {MAX_FPS} FPS.")
