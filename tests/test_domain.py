from pathlib import Path

import pytest

from momento.domain import RenderRequest, ValidationError


def make_request(tmp_path: Path, **changes: object) -> RenderRequest:
    image = tmp_path / "photo.jpg"
    audio = tmp_path / "music.wav"
    image.touch()
    audio.touch()
    values: dict[str, object] = {
        "images": (image,),
        "audio": audio,
        "output": tmp_path / "slideshow.mp4",
        "width": 1920,
        "height": 1080,
    }
    values.update(changes)
    return RenderRequest(**values)  # type: ignore[arg-type]


def test_valid_request_passes(tmp_path: Path) -> None:
    make_request(tmp_path).validate()


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"images": ()}, "at least one"),
        ({"width": 100}, "Width"),
        ({"height": 9000}, "Height"),
        ({"output": Path("movie.mov")}, ".mp4"),
    ],
)
def test_invalid_request_fails(tmp_path: Path, changes: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        make_request(tmp_path, **changes).validate()


def test_request_cannot_overwrite_source_image(tmp_path: Path) -> None:
    image = tmp_path / "photo.jpg"
    audio = tmp_path / "music.wav"
    image.touch()
    audio.touch()
    request = make_request(tmp_path, output=image)
    with pytest.raises(ValidationError, match="source images"):
        request.validate()

