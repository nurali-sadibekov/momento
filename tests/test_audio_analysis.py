import numpy as np
import pytest

from momento.audio_analysis import SAMPLE_RATE, beats_from_samples
from tests.synth import synth


@pytest.mark.parametrize("bpm", [90, 110, 128, 150])
def test_beats_land_on_real_pulses(bpm: float) -> None:
    samples, kicks = synth(bpm, jitter=0.004)
    result = beats_from_samples(samples)
    assert result is not None
    # The tracker may pick the beat or its half/double (hi-hats sit on the off-beats).
    ratio = result.bpm / bpm
    assert min(abs(ratio - r) for r in (0.5, 1, 2)) < 0.03
    pulses = np.sort(np.concatenate([kicks, kicks + 30 / bpm]))
    errors = [np.abs(pulses - t).min() for t in result.beats[3:-3]]
    assert max(errors) < 0.035


def test_silence_has_no_beat() -> None:
    assert beats_from_samples(np.zeros(SAMPLE_RATE * 20, dtype=np.float32)) is None
