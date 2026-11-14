"""Lightweight audio-onset analysis for music-aware slideshow timing."""

from __future__ import annotations

import math
import statistics
import struct
import subprocess
from collections.abc import Callable
from pathlib import Path

_SAMPLE_RATE = 11_025
_FRAME_SAMPLES = 256  # about 23 ms per analysis frame
_REFRACTORY_SECONDS = 0.14


def choose_cut_points(
    audio: Path,
    ffmpeg: str,
    duration: float,
    image_count: int,
    on_process: Callable[[subprocess.Popen[bytes] | None], None] | None = None,
) -> tuple[float, ...]:
    """Place image cuts near musical attacks while retaining every image.

    Each ideal cut is one equal share of the song. A nearby beat or onset may
    move it by at most 25% of that share, keeping pacing balanced.
    """
    if duration <= 0 or image_count < 1:
        raise ValueError("Audio duration and image count must be positive.")
    if image_count == 1:
        return ()
    onsets = _detect_onsets(audio, ffmpeg, on_process)
    if not onsets:
        return _even_cut_points(duration, image_count)

    share = duration / image_count
    window = share * 0.25
    minimum_gap = min(0.05, share * 0.35)
    selected: list[float] = []
    for index in range(1, image_count):
        target = index * share
        lower = max(target - window, (selected[-1] + minimum_gap) if selected else minimum_gap)
        remaining = image_count - index
        upper = min(target + window, duration - remaining * minimum_gap)
        candidates = [(time, strength) for time, strength in onsets if lower <= time <= upper]
        if not candidates:
            selected.append(min(upper, max(lower, target)))
            continue
        best_time, _ = max(
            candidates,
            key=lambda event: 0.65 * (1 - abs(event[0] - target) / max(window, 1e-9))
            + 0.35 * event[1],
        )
        selected.append(best_time)
    return tuple(selected)


def _even_cut_points(duration: float, image_count: int) -> tuple[float, ...]:
    share = duration / image_count
    return tuple(index * share for index in range(1, image_count))


def _detect_onsets(
    audio: Path,
    ffmpeg: str,
    on_process: Callable[[subprocess.Popen[bytes] | None], None] | None = None,
) -> list[tuple[float, float]]:
    """Decode small mono PCM chunks and find local energy/attack peaks."""
    command = [
        ffmpeg,
        "-hide_banner",
        "-loglevel",
        "error",
        "-i",
        str(audio),
        "-vn",
        "-ac",
        "1",
        "-ar",
        str(_SAMPLE_RATE),
        "-f",
        "s16le",
        "pipe:1",
    ]
    try:
        process = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
        )
    except OSError as exc:
        raise RuntimeError(f"Could not analyze the music track: {exc}") from exc

    energies: list[float] = []
    edges: list[float] = []
    pending = bytearray()
    frame_bytes = _FRAME_SAMPLES * 2
    try:
        if on_process:
            on_process(process)
        assert process.stdout is not None
        while block := process.stdout.read(64 * 1024):
            pending.extend(block)
            complete = len(pending) // frame_bytes
            if not complete:
                continue
            usable = complete * frame_bytes
            samples = struct.unpack(f"<{complete * _FRAME_SAMPLES}h", pending[:usable])
            for frame_index in range(complete):
                start = frame_index * _FRAME_SAMPLES
                frame = samples[start : start + _FRAME_SAMPLES]
                square_sum = sum(value * value for value in frame)
                energies.append(math.sqrt(square_sum / _FRAME_SAMPLES) / 32768)
                edge_sum = sum(abs(frame[offset] - frame[offset - 1]) for offset in range(1, len(frame)))
                edges.append(edge_sum / (len(frame) - 1) / 65536)
            del pending[:usable]
        return_code = process.wait()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        if on_process:
            on_process(None)
        if process.stdout:
            process.stdout.close()
    if return_code != 0:
        raise RuntimeError("FFmpeg could not decode the track for beat analysis.")
    if len(energies) < 3:
        return []

    changes = [0.0]
    for index in range(1, len(energies)):
        energy_rise = max(0.0, energies[index] - energies[index - 1])
        edge_rise = max(0.0, edges[index] - edges[index - 1])
        changes.append(energy_rise + edge_rise * 0.8)
    smoothed = [
        sum(changes[max(0, index - 1) : min(len(changes), index + 2)])
        / len(changes[max(0, index - 1) : min(len(changes), index + 2)])
        for index in range(len(changes))
    ]
    positive = sorted(value for value in smoothed if value > 0)
    if not positive:
        return []
    percentile = positive[int((len(positive) - 1) * 0.68)]
    mean = statistics.fmean(positive)
    deviation = statistics.pstdev(positive) if len(positive) > 1 else 0.0
    threshold = max(percentile * 0.65, mean + deviation * 0.2)
    raw_peaks = [
        (index * _FRAME_SAMPLES / _SAMPLE_RATE, smoothed[index])
        for index in range(1, len(smoothed) - 1)
        if smoothed[index] >= threshold
        and smoothed[index] >= smoothed[index - 1]
        and smoothed[index] > smoothed[index + 1]
    ]
    # Keep the strongest attack in each short neighborhood.
    accepted: list[tuple[float, float]] = []
    for time, strength in sorted(raw_peaks, key=lambda item: item[1], reverse=True):
        if all(abs(time - kept_time) >= _REFRACTORY_SECONDS for kept_time, _ in accepted):
            accepted.append((time, strength))
    if not accepted:
        return []
    peak_max = max(strength for _, strength in accepted)
    onset_events = sorted((time, strength / peak_max) for time, strength in accepted)
    beat_events = _estimate_beat_grid(smoothed, _FRAME_SAMPLES / _SAMPLE_RATE)
    if beat_events:
        return sorted(onset_events + [(time, 0.7) for time in beat_events])
    return onset_events


def _estimate_beat_grid(onset_strength: list[float], frame_seconds: float) -> list[float]:
    """Estimate a regular beat grid from the onset envelope autocorrelation."""
    if len(onset_strength) < 2:
        return []
    mean = statistics.fmean(onset_strength)
    signal = [value - mean for value in onset_strength]
    min_lag = max(1, round(0.33 / frame_seconds))  # up to about 180 BPM
    max_lag = min(round(1.0 / frame_seconds), len(signal) // 2)  # down to about 60 BPM
    if min_lag >= max_lag:
        return []

    correlations: list[tuple[int, float]] = []
    for lag in range(min_lag, max_lag + 1):
        left, right = signal[:-lag], signal[lag:]
        dot = sum(a * b for a, b in zip(left, right, strict=True))
        left_energy = sum(value * value for value in left)
        right_energy = sum(value * value for value in right)
        denom = (left_energy * right_energy) ** 0.5
        score = dot / denom if denom else 0.0
        correlations.append((lag, score))
    # Prefer a slower pulse when a strong harmonic (e.g. every second beat)
    # has nearly the same correlation as the fundamental period.
    best_lag, best_score = max(correlations, key=lambda item: item[1] * (1 + item[0] / max_lag * 0.025))
    if best_lag == 0 or best_score < 0.12:
        return []

    phase_scores = [0.0] * best_lag
    for frame, strength in enumerate(onset_strength):
        phase_scores[frame % best_lag] += max(0.0, strength - mean)
    phase_scores = [
        phase_scores[(phase - 1) % best_lag]
        + phase_scores[phase]
        + phase_scores[(phase + 1) % best_lag]
        for phase in range(best_lag)
    ]
    phase = max(range(best_lag), key=phase_scores.__getitem__)
    first_beat = phase * frame_seconds
    period = best_lag * frame_seconds
    analysis_duration = len(signal) * frame_seconds
    beat_count = int((analysis_duration - first_beat) / period)
    if beat_count < 1:
        return []
    return [first_beat + index * period for index in range(beat_count + 1)]
