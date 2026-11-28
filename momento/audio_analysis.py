"""Beat tracking: decode audio, build an onset envelope, find tempo and beats.

The pipeline follows the classic dynamic-programming beat tracker (Ellis, 2007):

1. Decode to mono PCM with FFmpeg.
2. Compute a log-spectral-flux onset envelope.
3. Estimate the tempo from the envelope's autocorrelation.
4. Track beats with dynamic programming so they follow the actual attacks while
   staying evenly spaced.

Everything after decoding is pure NumPy so it can be tested on synthetic audio.
"""

from __future__ import annotations

import subprocess
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from numpy.typing import NDArray

from .media import hidden_window_kwargs

SAMPLE_RATE = 22_050
HOP = 256  # ~11.6 ms per envelope frame
N_FFT = 1_024
FRAME_SECONDS = HOP / SAMPLE_RATE
MIN_BPM, MAX_BPM = 60.0, 200.0
_PRIOR_BPM = 120.0
_TIGHTNESS = 100.0
# Flux rises as the analysis window first touches an attack, about a quarter
# window before the attack itself. Shift beats by that amount.
_ATTACK_LATENCY = N_FFT / 4 / SAMPLE_RATE

Floats = NDArray[np.float64]
ProcessHook = Callable[["subprocess.Popen[bytes] | None"], None]


@dataclass(frozen=True, slots=True)
class BeatMap:
    """Beat times in seconds, covering the whole track, with the tempo."""

    beats: tuple[float, ...]
    bpm: float
    strengths: tuple[float, ...] = ()
    energy: tuple[float, ...] = ()  # 0 (quiet) .. 1 (epic) per beat

    @property
    def period(self) -> float:
        return 60.0 / self.bpm


class AnalysisError(RuntimeError):
    """The audio could not be decoded or analysed."""


def decode_audio(audio: Path, ffmpeg: str, on_process: ProcessHook | None = None) -> NDArray[np.float32]:
    """Decode any FFmpeg-readable file to mono float samples at ``SAMPLE_RATE``."""
    command = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-i", str(audio),
        "-vn", "-ac", "1", "-ar", str(SAMPLE_RATE), "-f", "s16le", "pipe:1",
    ]  # fmt: skip
    try:
        process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
            **hidden_window_kwargs(),
        )
    except OSError as exc:
        raise AnalysisError(f"Could not analyse the music: {exc}") from exc
    try:
        if on_process:
            on_process(process)
        raw, _ = process.communicate()
    finally:
        if process.poll() is None:
            process.kill()
            process.wait()
        if on_process:
            on_process(None)
    if process.returncode != 0:
        raise AnalysisError("FFmpeg could not decode the music for analysis.")
    return np.frombuffer(raw[: len(raw) // 2 * 2], dtype="<i2").astype(np.float32) / 32768.0


def onset_envelope(samples: NDArray[np.float32]) -> Floats:
    """Half-wave-rectified log-spectral flux across log-spaced bands."""
    if len(samples) < N_FFT:
        return np.zeros(0)
    padded = np.pad(samples, (N_FFT // 2, N_FFT // 2), mode="reflect")
    windows = np.lib.stride_tricks.sliding_window_view(padded, N_FFT)[::HOP]
    hann = np.hanning(N_FFT).astype(np.float32)

    bins = np.fft.rfftfreq(N_FFT, 1 / SAMPLE_RATE)
    edges = np.unique(np.searchsorted(bins, np.geomspace(40.0, min(10_000.0, SAMPLE_RATE / 2 - 1), 33)))
    bands = np.empty((len(windows), len(edges) - 1), dtype=np.float64)
    for start in range(0, len(windows), 2048):  # chunked to bound memory
        spectrum = np.abs(np.fft.rfft(windows[start : start + 2048] * hann, axis=1))
        log_spectrum = np.log1p(100.0 * spectrum)
        sums = np.add.reduceat(log_spectrum, edges[:-1], axis=1)
        bands[start : start + 2048] = sums[:, : len(edges) - 1] / np.diff(edges)
    flux = np.maximum(0.0, np.diff(bands, axis=0, prepend=bands[:1])).mean(axis=1)
    return flux


def _normalise(envelope: Floats) -> Floats:
    """Remove the slow-moving floor and scale to unit deviation."""
    if len(envelope) == 0:
        return envelope
    width = max(3, round(0.5 / FRAME_SECONDS))
    floor = np.convolve(envelope, np.ones(width) / width, mode="same")
    centred = np.maximum(0.0, envelope - floor)
    deviation = centred.std()
    return centred / deviation if deviation > 1e-12 else centred


def estimate_period(envelope: Floats) -> float | None:
    """Return the beat period in envelope frames, or ``None`` without a pulse."""
    n = len(envelope)
    min_lag = int(60.0 / MAX_BPM / FRAME_SECONDS)
    max_lag = int(60.0 / MIN_BPM / FRAME_SECONDS)
    if n < max_lag * 3 or not envelope.any():
        return None
    size = 1 << (2 * n - 1).bit_length()
    spectrum = np.fft.rfft(envelope - envelope.mean(), size)
    corr = np.fft.irfft(np.abs(spectrum) ** 2, size)[: max_lag * 4 + 2]
    corr /= corr[0] if corr[0] > 0 else 1.0
    lags = np.arange(min_lag, max_lag + 1)
    # Reinforce with the double and half period: a true pulse repeats at multiples.
    score = corr[lags] + 0.5 * corr[lags * 2] + 0.25 * corr[lags * 4]
    bpm = 60.0 / (lags * FRAME_SECONDS)
    prior = np.exp(-0.5 * (np.log2(bpm / _PRIOR_BPM) / 1.0) ** 2)
    weighted = score * prior
    best = int(np.argmax(weighted))
    if corr[lags[best]] < 0.05:
        return None
    lag = float(lags[best])
    if 0 < best < len(lags) - 1:  # parabolic interpolation for sub-frame accuracy
        left, mid, right = corr[lags[best] - 1], corr[lags[best]], corr[lags[best] + 1]
        denominator = left - 2 * mid + right
        if denominator < 0:
            lag += 0.5 * (left - right) / denominator
    return lag


def track_beats(envelope: Floats, period: float) -> Floats:
    """Dynamic-programming beat tracker; returns beat frame indices."""
    n = len(envelope)
    kernel_half = max(1, round(period / 32))
    kernel = np.exp(-0.5 * (np.arange(-kernel_half, kernel_half + 1) / (kernel_half / 2 + 1e-9)) ** 2)
    local = np.convolve(envelope, kernel, mode="same")

    offsets = np.arange(round(period / 2), round(2 * period) + 1)
    penalty = -_TIGHTNESS * np.log(offsets / period) ** 2
    cumulative = np.zeros(n)
    backlink = np.full(n, -1, dtype=np.int64)
    first_beat_limit = round(2 * period)
    for i in range(n):
        previous = i - offsets
        valid = previous >= 0
        if valid.any():
            candidates = cumulative[previous[valid]] + penalty[valid]
            top = int(np.argmax(candidates))
            if candidates[top] > 0 or i >= first_beat_limit:
                cumulative[i] = local[i] + max(candidates[top], 0.0)
                if candidates[top] > 0:
                    backlink[i] = previous[valid][top]
                continue
        cumulative[i] = local[i]

    tail_start = max(0, n - round(1.5 * period))
    index = tail_start + int(np.argmax(cumulative[tail_start:]))
    beats = [index]
    while backlink[index] >= 0:
        index = int(backlink[index])
        beats.append(index)
    return np.asarray(beats[::-1], dtype=np.float64)


def _extend(beats: Floats, period: float, duration: float) -> Floats:
    """Extrapolate the grid back to t=0 and forward to the end of the track."""
    if len(beats) >= 2:
        head = float(np.median(np.diff(beats[: min(len(beats), 9)])))
        tail = float(np.median(np.diff(beats[-9:])))
    else:
        head = tail = period
    before = []
    t = float(beats[0]) - head
    while t > -1e-6:
        before.append(t)
        t -= head
    after = []
    t = float(beats[-1]) + tail
    while t < duration - 1e-6:
        after.append(t)
        t += tail
    return np.asarray([*before[::-1], *beats, *after])


def beat_energy(samples: NDArray[np.float32], times: Floats, duration: float) -> Floats:
    """Loudness around each beat, smoothed over ~2 bars and scaled to 0..1.

    Returns zeros for flat dynamics, so steady music keeps even photo timing.
    """
    squares = np.concatenate([[0.0], np.cumsum(samples.astype(np.float64) ** 2)])
    bounds = np.concatenate([[0.0], (times[1:] + times[:-1]) / 2, [duration]])
    index = np.clip(np.rint(bounds * SAMPLE_RATE).astype(int), 0, len(samples))
    counts = np.maximum(np.diff(index), 1)
    rms = np.sqrt(np.maximum(np.diff(squares[index]), 0.0) / counts)
    db = 20.0 * np.log10(rms + 1e-5)
    width = min(8, len(db))
    kernel = np.ones(width)
    smooth = np.convolve(db, kernel, mode="same") / np.convolve(np.ones(len(db)), kernel, mode="same")
    low, high = np.percentile(smooth, [10, 90])
    if high - low < 3.0:
        return np.zeros(len(times))
    return np.clip((smooth - low) / (high - low), 0.0, 1.0)


def beats_from_samples(samples: NDArray[np.float32]) -> BeatMap | None:
    """Analyse decoded audio. Returns ``None`` when no steady pulse is found."""
    duration = len(samples) / SAMPLE_RATE
    envelope = _normalise(onset_envelope(samples))
    period = estimate_period(envelope)
    if period is None:
        return None
    frames = track_beats(envelope, period)
    if len(frames) < 4:
        return None
    times = _extend(frames * FRAME_SECONDS + _ATTACK_LATENCY, period * FRAME_SECONDS, duration)
    times = times[(times > 0) & (times < duration)]
    if len(times) < 2:
        return None
    strengths = envelope[np.clip(np.rint(times / FRAME_SECONDS).astype(int), 0, len(envelope) - 1)]
    bpm = 60.0 / float(np.median(np.diff(times)))
    energy = beat_energy(samples, times, duration)
    return BeatMap(tuple(map(float, times)), bpm, tuple(map(float, strengths)), tuple(map(float, energy)))


def analyse_beats(audio: Path, ffmpeg: str, on_process: ProcessHook | None = None) -> BeatMap | None:
    """Decode ``audio`` and find its beats."""
    return beats_from_samples(decode_audio(audio, ffmpeg, on_process))
