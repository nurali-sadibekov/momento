from momento.audio_analysis import _estimate_beat_grid, choose_cut_points


def test_beat_grid_recovers_repeating_half_second_pulse() -> None:
    frame_seconds = 256 / 11_025
    onset_strength = [0.0] * 430
    for frame in range(22, len(onset_strength), 22):
        onset_strength[frame] = 1.0

    beats = _estimate_beat_grid(onset_strength, frame_seconds)

    intervals = [right - left for left, right in zip(beats, beats[1:])]
    assert len(intervals) >= 4
    assert all(abs(interval - 0.5) < 0.03 for interval in intervals)


def test_cut_points_stay_ordered_and_snap_near_music_attacks(monkeypatch) -> None:
    monkeypatch.setattr(
        "momento.audio_analysis._detect_onsets",
        lambda _audio, _ffmpeg, _callback=None: [(1.01, 1.0), (2.02, 0.9), (3.03, 0.8)],
    )

    cuts = choose_cut_points("song.wav", "ffmpeg", duration=4, image_count=4)  # type: ignore[arg-type]

    assert cuts == (1.01, 2.02, 3.03)
