import numpy as np
import pytest

from momento.timing import plan_cuts, quantize_to_frames


def grid(bpm: float, seconds: float, first: float = 0.2):
    period = 60 / bpm
    beats = list(np.arange(first, seconds, period))
    return beats, [1.0 if i % 4 == 0 else 0.3 for i in range(len(beats))]


@pytest.mark.parametrize("images", [3, 9, 20, 40, 90])
def test_cuts_sit_on_beats_and_frames(images: int) -> None:
    beats, strengths = grid(120, 60)
    cuts = plan_cuts(beats, strengths, 60, images, 30)
    assert len(cuts) == images - 1
    assert all(b > a for a, b in zip(cuts, cuts[1:], strict=False))
    assert cuts[0] > 0 and cuts[-1] < 60
    for cut in cuts:
        assert abs(cut * 30 - round(cut * 30)) < 1e-6
        assert min(abs(cut - beat) for beat in beats) <= 0.5 / 30 + 1e-9 or images > 90


def test_durations_are_whole_bars_when_photos_are_long() -> None:
    beats, strengths = grid(120, 64, first=0.0)
    cuts = plan_cuts(beats[1:], strengths[1:], 64, 8, 60)
    edges = [0, *cuts, 64]
    lengths = {round((b - a) / 0.5) for a, b in zip(edges[1:-1], edges[2:-1], strict=False)}
    assert lengths <= {8, 16}  # multiples of a bar (4 beats = 8 half-seconds)... or two


def test_photo_lengths_stay_balanced() -> None:
    beats, strengths = grid(100, 120)
    cuts = plan_cuts(beats, strengths, 120, 30, 60)
    lengths = np.diff([0, *cuts, 120])
    assert lengths.max() / lengths.min() < 3.2


def test_too_many_photos_for_fps_is_reported() -> None:
    with pytest.raises(ValueError):
        quantize_to_frames([0.1, 0.2, 0.3], 0.2, 10)


def test_no_beats_falls_back_to_even_spacing() -> None:
    assert plan_cuts([], [], 10, 5, 30) == (2.0, 4.0, 6.0, 8.0)
