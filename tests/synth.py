"""Synthetic drum-machine audio for beat-tracking tests."""

import numpy as np

from momento.audio_analysis import SAMPLE_RATE


def synth(bpm: float, seconds: float = 40, offset: float = 0.3, jitter: float = 0.0):
    """Kick on every beat, hi-hat on off-beats, plus a quiet pad; returns samples, beat times."""
    rng = np.random.default_rng(1)
    n = int(seconds * SAMPLE_RATE)
    t = np.arange(n) / SAMPLE_RATE
    y = 0.05 * np.sin(2 * np.pi * 220 * t) + 0.01 * rng.standard_normal(n)
    period = 60 / bpm
    beats = []
    time = offset
    while time < seconds - 0.3:
        at = time + rng.normal(0, jitter)
        beats.append(at)
        i = int(at * SAMPLE_RATE)
        k = np.arange(int(0.12 * SAMPLE_RATE)) / SAMPLE_RATE
        kick = 0.9 * np.sin(2 * np.pi * (140 - 600 * k) * k) * np.exp(-k * 35)
        y[i : i + len(kick)] += kick[: n - i]
        h = int((at + period / 2) * SAMPLE_RATE)
        hat = 0.15 * rng.standard_normal(int(0.03 * SAMPLE_RATE)) * np.exp(-np.arange(int(0.03 * SAMPLE_RATE)) / 200)
        y[h : h + len(hat)] += hat[: max(0, n - h)]
        time += period
    return y.astype(np.float32), np.array(beats)
