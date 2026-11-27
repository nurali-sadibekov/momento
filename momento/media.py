"""FFmpeg discovery, audio probing, and streaming slideshow command building."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .domain import RenderRequest


def hidden_window_kwargs() -> dict[str, int]:
    """Popen/run options that stop Windows from flashing a console for child processes."""
    if sys.platform == "win32":
        return {"creationflags": subprocess.CREATE_NO_WINDOW}
    return {}


class MediaToolError(RuntimeError):
    """A media dependency is missing or could not process the input."""


@dataclass(frozen=True, slots=True)
class MediaTools:
    """Resolved paths to FFmpeg executables."""

    ffmpeg: str
    ffprobe: str | None


def discover_tools() -> MediaTools:
    """Find system FFmpeg/FFprobe or use the optional imageio-ffmpeg build."""
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if ffmpeg:
        return MediaTools(ffmpeg, ffprobe)
    try:
        import imageio_ffmpeg

        return MediaTools(imageio_ffmpeg.get_ffmpeg_exe(), None)
    except ImportError as exc:
        raise MediaToolError(
            "FFmpeg was not found. Install it and add it to PATH, or install Momento with "
            "the [ffmpeg] extra: python -m pip install '.[ffmpeg]'."
        ) from exc


def probe_duration(audio: Path, tools: MediaTools) -> float:
    """Return the positive audio duration in seconds."""
    if tools.ffprobe:
        command = [tools.ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", str(audio)]
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=60, check=False, **hidden_window_kwargs())
            payload = json.loads(completed.stdout) if completed.returncode == 0 else {}
            duration = float(payload.get("format", {}).get("duration", 0))
        except (OSError, subprocess.TimeoutExpired, ValueError, json.JSONDecodeError) as exc:
            raise MediaToolError(f"Could not read the audio duration: {exc}") from exc
    else:
        duration = _probe_with_ffmpeg(audio, tools.ffmpeg)
    if duration <= 0:
        raise MediaToolError("The audio file has no readable duration or contains no playable audio.")
    return duration


def _probe_with_ffmpeg(audio: Path, ffmpeg: str) -> float:
    """Probe duration from FFmpeg diagnostics when FFprobe is unavailable."""
    try:
        completed = subprocess.run(
            [ffmpeg, "-hide_banner", "-i", str(audio), "-f", "null", "-"],
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
            **hidden_window_kwargs(),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise MediaToolError(f"Could not inspect the audio file: {exc}") from exc
    diagnostic = completed.stderr or completed.stdout
    if re.search(r"\bAudio:\s", diagnostic) is None:
        raise MediaToolError("FFmpeg could not find a playable audio stream in the selected file.")
    matches = re.findall(r"\btime=(\d{2}):(\d{2}):(\d{2}(?:\.\d+)?)", diagnostic)
    if not matches:
        raise MediaToolError("FFmpeg could not determine the audio duration.")
    hours, minutes, seconds = matches[-1]
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def escape_concat_path(path: Path) -> str:
    """Quote a path using FFmpeg concat-demuxer syntax."""
    value = str(path.resolve()).replace("\\", "/")
    return value.replace("'", "'\\''")


def build_concat_manifest(
    images: tuple[Path, ...],
    duration: float,
    destination: Path,
    cut_points: tuple[float, ...] | None = None,
    fps: int = 60,
) -> tuple[float, ...]:
    """Write sequential still-image entries with equal or music-aware timing."""
    if not images or duration <= 0:
        raise ValueError("A slideshow requires images and a positive duration.")
    if cut_points is None:
        share = duration / len(images)
        image_durations = (share,) * len(images)
    else:
        if len(cut_points) != len(images) - 1:
            raise ValueError("There must be exactly one cut between adjacent images.")
        boundaries = (0.0, *cut_points, duration)
        if any(end <= start for start, end in zip(boundaries, boundaries[1:], strict=False)):
            raise ValueError("Cut points must be strictly increasing within the audio duration.")
        image_durations = tuple(end - start for start, end in zip(boundaries, boundaries[1:], strict=False))
    lines: list[str] = ["ffconcat version 1.0"]
    for image, image_duration in zip(images, image_durations, strict=True):
        lines.extend(
            [
                f"file '{escape_concat_path(image)}'",
                f"option framerate {fps}",
                f"duration {image_duration:.12f}",
            ]
        )
    # Concat applies the final duration only when another packet follows.
    lines.extend([f"file '{escape_concat_path(images[-1])}'", f"option framerate {fps}"])
    destination.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return image_durations


def build_video_filter(width: int, height: int) -> str:
    """Fit photos inside the video canvas without enlarging or resampling them."""
    if width < 1 or height < 1:
        raise ValueError("Output dimensions must be positive.")
    return (
        f"scale=w='min(iw,{width})':h='min(ih,{height})':force_original_aspect_ratio=decrease:"
        "force_divisible_by=2:flags=neighbor,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1,"
        f"scale={width}:{height}:flags=neighbor,format=yuv420p"
    )


def build_ffmpeg_command(
    request: RenderRequest,
    tools: MediaTools,
    duration: float,
    manifest: Path,
    temporary_output: Path,
    cut_points: tuple[float, ...] | None = None,
) -> list[str]:
    """Create an FFmpeg argv that reads photo files sequentially."""
    # FFmpeg's constant-frame-rate logic shows each new still one frame before
    # its concat timestamp, so shift every cut one frame later to land exactly
    # on the planned frame (verified by tests/test_render_sync.py).
    shifted = tuple(cut + 1 / request.fps for cut in cut_points) if cut_points is not None else None
    build_concat_manifest(request.images, duration, manifest, shifted, request.fps)
    graph = build_video_filter(request.width, request.height)
    return [
        tools.ffmpeg,
        "-hide_banner",
        "-y",
        "-nostdin",
        "-loglevel",
        "error",
        "-f",
        "concat",
        "-safe",
        "0",
        "-i",
        str(manifest),
        "-i",
        str(request.audio),
        "-map",
        "0:v:0",
        "-map",
        "1:a:0",
        "-vf",
        graph,
        "-r",
        str(request.fps),
        "-fps_mode",
        "cfr",
        "-c:v",
        "libx264",
        "-preset",
        "slow",
        "-crf",
        "18",
        "-tune",
        "stillimage",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-t",
        f"{duration:.12f}",
        "-video_track_timescale",
        str(request.fps * 1000),
        "-movflags",
        "+faststart",
        "-progress",
        "pipe:1",
        "-nostats",
        str(temporary_output),
    ]
