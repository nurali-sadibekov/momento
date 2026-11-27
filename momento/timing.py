"""Turn a beat map into photo cut times that sit on the beat and on video frames."""

from __future__ import annotations

from bisect import bisect_left
from collections.abc import Sequence

# Grid units in beats: sixteenth..quarter notes up to four bars apart.
_UNITS = (32.0, 16.0, 8.0, 4.0, 2.0, 1.0, 0.5, 0.25)
_MIN_UNITS_PER_PHOTO = 4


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


def plan_cuts(
    beats: Sequence[float],
    strengths: Sequence[float],
    duration: float,
    image_count: int,
    fps: int,
) -> tuple[float, ...]:
    """Choose ``image_count - 1`` cut times, each on a beat subdivision and a video frame.

    Photos last a whole number of beat units (e.g. 2 or 4 beats), which keeps
    cuts musical, while the units are balanced so the photos fill the song.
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
    chosen: list[float] | None = None
    # Snapping to the grid makes photos last n or n+1 units. Prefer a grid fine
    # enough (>= _MIN_UNITS_PER_PHOTO per photo) that lengths stay within ~25%
    # of each other, so the slideshow doesn't lurch between short and long photos.
    units = [u for u in _UNITS if u >= 1 and share >= _MIN_UNITS_PER_PHOTO * u * period * 0.9999]
    units += [u for u in _UNITS if u not in units and u * period <= share * 1.0001]
    for unit in units:
        phase = _best_phase(beats, strengths, unit, duration)
        grid = _candidates(beats, unit, phase, duration)
        if len(grid) >= cuts_needed:
            chosen = _snap(grid, share, cuts_needed)
            break
    if chosen is None:  # more photos than even sixteenth-notes can hold
        return quantize_to_frames(even_cuts(duration, image_count), duration, fps)
    return quantize_to_frames(chosen, duration, fps)


def _snap(grid: Sequence[float], share: float, cuts_needed: int) -> list[float]:
    """Nearest grid point to each ideal cut, kept strictly increasing."""
    picks: list[int] = []
    for i in range(1, cuts_needed + 1):
        target = i * share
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
