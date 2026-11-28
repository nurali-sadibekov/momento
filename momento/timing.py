"""Turn a beat map into photo cut times that sit on the beat and on video frames."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence

import numpy as np

# Grid units in beats: sixteenth..quarter notes up to four bars apart.
_UNITS = (32.0, 16.0, 8.0, 4.0, 2.0, 1.0, 0.5, 0.25)
_ENERGY_BOOST = 1.0  # loud sections get up to 2x as many photos per second as quiet ones
_MIN_UNITS_PER_PHOTO = 7  # photo lengths then differ by at most 1/7 (~15%)


def even_cuts(duration: float, image_count: int) -> tuple[float, ...]:
    share = duration / image_count
    return tuple(index * share for index in range(1, image_count))


def quantize_to_frames(cuts: Sequence[float], duration: float, fps: int) -> tuple[float, ...]:
    """Snap cuts to frame boundaries, keeping them strictly increasing and inside the audio."""
    total_frames = int(duration * fps)
    count = len(cuts)
    if count == 0:
        return ()
    if total_frames <= count + 1:
        raise ValueError("The music is too short for this many photos at this frame rate.")
    frames = [round(cut * fps) for cut in cuts]
    for i in range(count):
        frames[i] = max(frames[i], (frames[i - 1] + 1) if i else 1)
    for i in reversed(range(count)):
        # The last cut leaves one extra frame for the render's one-frame shift.
        ceiling = (frames[i + 1] - 1) if i < count - 1 else total_frames - 2
        frames[i] = min(frames[i], ceiling)
    return tuple(frame / fps for frame in frames)


def _candidates(beats: Sequence[float], unit: float, phase: int, duration: float) -> list[float]:
    """Grid times: every ``unit`` beats, offset by ``phase`` beats, strictly inside the track."""
    times: list[float] = []
    if unit < 1:
        steps = round(1 / unit)
        for left, right in zip(beats, beats[1:], strict=False):
            times.extend(left + (right - left) * k / steps for k in range(steps))
        times.append(beats[-1])
    else:
        times = list(beats[phase :: int(unit)])
    return [t for t in times if 0 < t < duration]


def _best_phase(beats: Sequence[float], strengths: Sequence[float], unit: float, duration: float) -> int:
    """Pick which beat starts a group (the 'one'), using onset strength on the beats."""
    group = int(unit)
    if group <= 1 or len(strengths) != len(beats):
        return 0
    totals = [0.0] * group
    for index, strength in enumerate(strengths):
        totals[index % group] += strength
    return max(range(group), key=totals.__getitem__)


def _targets(
    beats: Sequence[float], energy: Sequence[float], duration: float, image_count: int, boost: float
) -> list[float]:
    """Ideal cut times: equal *weight* per photo, where loud moments weigh more.

    Heavier stretches (high energy) are divided into more, shorter photos; with
    ``boost`` 0 this is plain even spacing.
    """
    t = np.linspace(0.0, duration, max(2, int(duration * 200)) + 1)
    if boost > 0 and len(energy) == len(beats):
        weight = 1.0 + boost * np.interp(t, beats, energy)
    else:
        weight = np.ones_like(t)
    cumulative = np.concatenate([[0.0], np.cumsum((weight[1:] + weight[:-1]) / 2 * np.diff(t))])
    marks = cumulative[-1] * np.arange(1, image_count) / image_count
    return [float(x) for x in np.interp(marks, cumulative, t)]


def plan_cuts(
    beats: Sequence[float],
    strengths: Sequence[float],
    duration: float,
    image_count: int,
    fps: int,
    energy: Sequence[float] = (),
) -> tuple[float, ...]:
    """Choose ``image_count - 1`` cut times, each on a beat subdivision and a video frame.

    Photos last a whole number of beat units (e.g. 2 or 4 beats), which keeps
    cuts musical. ``energy`` (0..1 per beat) makes photos switch faster at loud
    moments, by at most a factor of ``1 + _ENERGY_BOOST`` versus quiet ones,
    while the photos still fill the whole song.
    """
    cuts_needed = image_count - 1
    if image_count < 1 or duration <= 0:
        raise ValueError("Audio duration and image count must be positive.")
    if cuts_needed == 0:
        return ()
    if len(beats) < 2:
        return quantize_to_frames(even_cuts(duration, image_count), duration, fps)

    period = (beats[-1] - beats[0]) / (len(beats) - 1)
    share = duration / image_count
    boosts = (_ENERGY_BOOST, 0.0) if len(energy) == len(beats) and any(energy) else (0.0,)
    for boost in boosts:
        # Shortest photo that the weighting can produce; the grid must resolve it.
        shortest = share / (1.0 + boost)
        # Snapping to the grid makes photos last n or n+1 units. Prefer a grid fine
        # enough (>= _MIN_UNITS_PER_PHOTO per photo) that lengths stay within ~15%.
        fitting = [u for u in _UNITS if u * period <= shortest * 1.0001]
        whole = [u for u in fitting if u >= 1]
        good = [u for u in whole if shortest >= _MIN_UNITS_PER_PHOTO * u * period * 0.9999]
        # Otherwise use the finest whole-beat grid (cuts stay on beats), and only
        # then sub-beat grids.
        units = good + sorted(u for u in whole if u not in good) + [u for u in fitting if u < 1]
        targets = _targets(beats, energy, duration, image_count, boost)
        for unit in units:
            phase = _best_phase(beats, strengths, unit, duration)
            grid = _candidates(beats, unit, phase, duration)
            if len(grid) >= cuts_needed:
                return quantize_to_frames(_snap(grid, targets), duration, fps)
    # More photos than even sixteenth-notes can hold.
    return quantize_to_frames(even_cuts(duration, image_count), duration, fps)


def _snap(grid: Sequence[float], targets: Sequence[float]) -> list[float]:
    """Nearest grid point to each ideal cut, kept strictly increasing."""
    cuts_needed = len(targets)
    picks: list[int] = []
    for target in targets:
        j = bisect_left(grid, target)
        if j > 0 and (j == len(grid) or target - grid[j - 1] <= grid[j] - target):
            j -= 1
        picks.append(j)
    for i in range(1, cuts_needed):
        picks[i] = max(picks[i], picks[i - 1] + 1)
    for i in reversed(range(cuts_needed)):
        limit = len(grid) - (cuts_needed - i)
        picks[i] = min(picks[i], limit)
    return [grid[j] for j in picks]
