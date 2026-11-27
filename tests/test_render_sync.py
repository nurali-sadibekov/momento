"""End to end: the rendered MP4 changes photo exactly on the planned beat frames."""

import shutil
import subprocess
import wave

import numpy as np
import pytest
from PIL import Image

from momento.audio_analysis import SAMPLE_RATE, analyse_beats
from momento.domain import RenderRequest
from momento.media import discover_tools
from momento.renderer import VideoRenderer
from momento.timing import plan_cuts
from tests.synth import synth

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="FFmpeg is required")


@pytest.mark.parametrize(("bpm", "fps"), [(120, 30), (128, 60)])
def test_photo_changes_land_on_planned_beat_frames(tmp_path, bpm: int, fps: int) -> None:
    seconds, photos = 20, 10
    samples, _ = synth(bpm, seconds=seconds)
    audio = tmp_path / "song.wav"
    with wave.open(str(audio), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes((samples * 30000).astype("<i2").tobytes())
    images = []
    for index in range(photos):
        path = tmp_path / f"{index:02d}.png"
        Image.new("RGB", [(320, 180), (200, 200)][index % 2], (index * 25, 255 - index * 25, 90)).save(path)
        images.append(path)
    output = tmp_path / "out.mp4"
    tools = discover_tools()
    VideoRenderer(tools).render(RenderRequest(tuple(images), audio, output, 320, 180, fps), lambda *_: None)

    beat_map = analyse_beats(audio, tools.ffmpeg)
    assert beat_map is not None
    planned = np.array(plan_cuts(beat_map.beats, beat_map.strengths, seconds, photos, fps))
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(output), "-vf", "scale=4:4", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True,
        check=True,
    ).stdout
    frames = np.frombuffer(raw, np.uint8).reshape(-1, 48).astype(int)
    changes = (np.where(np.abs(np.diff(frames, axis=0)).max(axis=1) > 20)[0] + 1) / fps
    assert len(changes) == photos - 1
    assert np.allclose(changes, planned, atol=0.5 / fps)
