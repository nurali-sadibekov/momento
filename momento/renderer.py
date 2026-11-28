"""Background render orchestration with progress and cancellation."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from collections.abc import Callable
from pathlib import Path

from .audio_analysis import AnalysisError, analyse_beats
from .domain import RenderRequest
from .media import MediaToolError, MediaTools, build_ffmpeg_command, hidden_window_kwargs, probe_duration
from .timing import even_cuts, plan_cuts, quantize_to_frames

log = logging.getLogger(__name__)


class RenderError(RuntimeError):
    """Rendering failed or was cancelled."""


ProgressCallback = Callable[[float, str], None]


class VideoRenderer:
    """Render a slideshow to a temporary file and atomically commit on success."""

    def __init__(self, tools: MediaTools) -> None:
        self._tools = tools
        self._process: subprocess.Popen[str] | None = None
        self._lock = threading.RLock()
        self._cancel_requested = threading.Event()
        self._running = False
        self._last_progress = 0.0

    def cancel(self) -> None:
        """Stop the active FFmpeg child process, if any."""
        with self._lock:
            if not self._running:
                return
            self._cancel_requested.set()
            self._set_active_process(None, keep_existing=True)

    def render(self, request: RenderRequest, on_progress: ProgressCallback) -> Path:
        """Render ``request`` and return its output path."""
        request.validate()
        try:
            request.output.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise RenderError(f"Could not prepare the output folder: {exc}") from exc
        with self._lock:
            if self._running:
                raise RenderError("This renderer is already working on a video.")
            self._cancel_requested.clear()
            self._running = True
        scratch: Path | None = None
        try:
            duration = probe_duration(request.audio, self._tools)
            scratch = Path(tempfile.mkdtemp(prefix=".momento-", dir=request.output.parent))
            temporary_output = scratch / f"render{request.output.suffix}"
            manifest = scratch / "images.ffconcat"
            started = time.monotonic()
            self._last_progress = 0.0
            on_progress(0.0, "Finding the beat…")
            cut_points = self._plan_cuts(request, duration, on_progress)
            command = build_ffmpeg_command(request, self._tools, duration, manifest, temporary_output, cut_points)
            self._run_process(command, duration, on_progress, progress_offset=0.0, progress_scale=99.0)
            if self._cancel_requested.is_set():
                raise RenderError("Rendering was cancelled.")
            if not temporary_output.is_file() or temporary_output.stat().st_size == 0:
                raise RenderError("FFmpeg finished without producing a video file.")
            os.replace(temporary_output, request.output)
            elapsed = time.monotonic() - started
            on_progress(100.0, f"Complete in {elapsed:.1f} seconds.")
            return request.output
        except RenderError:
            raise
        except MediaToolError as exc:
            raise RenderError(str(exc)) from exc
        except OSError as exc:
            raise RenderError(f"Could not access the output or run FFmpeg: {exc}") from exc
        except Exception as exc:
            log.exception("Unexpected render failure")
            raise RenderError(f"The render failed unexpectedly ({type(exc).__name__}): {exc}") from exc
        finally:
            self._set_active_process(None)
            if scratch:
                shutil.rmtree(scratch, ignore_errors=True)
            with self._lock:
                self._running = False

    def _plan_cuts(self, request: RenderRequest, duration: float, on_progress: ProgressCallback) -> tuple[float, ...]:
        """Cut times on the beat; falls back to even, frame-aligned timing."""
        count = len(request.images)
        try:
            beat_map = analyse_beats(request.audio, self._tools.ffmpeg, on_process=self._set_active_process)
        except AnalysisError as exc:
            if self._cancel_requested.is_set():
                raise RenderError("Rendering was cancelled.") from exc
            beat_map = None
        if self._cancel_requested.is_set():
            raise RenderError("Rendering was cancelled.")
        try:
            if beat_map is None:
                on_progress(0.0, "No steady beat found. Spacing photos evenly.")
                return quantize_to_frames(even_cuts(duration, count), duration, request.fps)
            cuts = plan_cuts(
                beat_map.beats, beat_map.strengths, duration, count, request.fps, energy=beat_map.energy
            )
            lengths = [round(b - a, 2) for a, b in zip((0.0, *cuts), (*cuts, duration), strict=True)]
            log.info("Beat map: %.1f BPM, %d beats. Photo lengths (s): %s", beat_map.bpm, len(beat_map.beats), lengths)
            return cuts
        except ValueError as exc:
            raise RenderError(str(exc)) from exc

    def _set_active_process(
        self,
        process: subprocess.Popen | None,
        *,
        keep_existing: bool = False,
    ) -> None:
        """Register a child process or terminate the current one on cancel."""
        with self._lock:
            active = self._process if keep_existing else process
            if not keep_existing:
                self._process = process
            if self._cancel_requested.is_set() and active and active.poll() is None:
                active.terminate()

    def _run_process(
        self,
        command: list[str],
        duration: float,
        on_progress: ProgressCallback,
        *,
        progress_offset: float,
        progress_scale: float,
    ) -> None:
        """Run one FFmpeg pass and translate its timestamps into UI progress."""
        try:
            with subprocess.Popen(
                command,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                **hidden_window_kwargs(),
            ) as process:
                self._set_active_process(process)
                stderr_tail: deque[str] = deque(maxlen=80)

                def drain_stderr() -> None:
                    if process.stderr:
                        for stderr_line in process.stderr:
                            stderr_tail.append(stderr_line.rstrip())

                stderr_reader = threading.Thread(target=drain_stderr, daemon=True)
                stderr_reader.start()
                assert process.stdout is not None
                for line in process.stdout:
                    if self._cancel_requested.is_set() and process.poll() is None:
                        process.terminate()
                    if line.startswith("out_time_ms="):
                        try:
                            elapsed = int(line.partition("=")[2]) / 1_000_000
                        except ValueError:
                            continue
                        progress = min(99.0, progress_offset + elapsed / duration * progress_scale)
                        if progress >= self._last_progress + 0.5:
                            self._last_progress = progress
                            on_progress(progress, f"Rendering… {progress:.0f}%")
                return_code = process.wait()
                stderr_reader.join()
                stderr = "\n".join(stderr_tail)
                self._set_active_process(None)
            if return_code != 0:
                if self._cancel_requested.is_set():
                    raise RenderError("Rendering was cancelled.")
                details = stderr.strip().splitlines()
                detail = details[-1] if details else f"FFmpeg exited with status {return_code}."
                raise RenderError(f"FFmpeg could not create the video: {detail}")
        except OSError as exc:
            raise RenderError(f"Could not run FFmpeg: {exc}") from exc
        finally:
            self._set_active_process(None)
