from pathlib import Path

from momento.media import MediaTools, build_concat_manifest, build_video_filter


def test_filter_fits_images_without_upscaling() -> None:
    graph = build_video_filter(1280, 720)
    assert "min(iw,1280)" in graph
    assert "min(ih,720)" in graph
    assert "flags=neighbor" in graph
    assert "scale=1280:720" in graph
    assert "format=yuv420p" in graph


def test_video_filter_fits_single_photo() -> None:
    graph = build_video_filter(640, 480)
    assert "min(iw,640)" in graph
    assert "min(ih,480)" in graph
    assert "pad=640:480" in graph


def test_concat_manifest_contains_every_image_in_order(tmp_path: Path) -> None:
    images = tuple(tmp_path / name for name in ("one photo.jpg", "two.jpg", "three.jpg"))
    manifest = tmp_path / "photos.ffconcat"
    durations = build_concat_manifest(images, 12, manifest)
    contents = manifest.read_text(encoding="utf-8")
    assert durations == (4, 4, 4)
    assert contents.count("duration 4.000000000000") == 3
    assert contents.count("option framerate 60") == 4
    assert contents.index("one photo.jpg") < contents.index("two.jpg") < contents.index("three.jpg")


def test_concat_manifest_uses_music_aware_cut_points(tmp_path: Path) -> None:
    images = tuple(tmp_path / f"{index}.jpg" for index in range(3))
    manifest = tmp_path / "beats.ffconcat"
    durations = build_concat_manifest(images, 6, manifest, (1.5, 4.25))
    assert durations == (1.5, 2.75, 1.75)
    assert "duration 1.500000000000" in manifest.read_text(encoding="utf-8")


def test_tools_are_a_small_immutable_value() -> None:
    tools = MediaTools("ffmpeg", "ffprobe")
    assert tools.ffmpeg == "ffmpeg"
    assert tools.ffprobe == "ffprobe"

