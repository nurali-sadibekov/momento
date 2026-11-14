from pathlib import Path

from momento.sorting import natural_sorted


def test_natural_sorted_orders_numeric_names() -> None:
    paths = [Path(name) for name in ("photo10.jpg", "photo2.jpg", "Photo1.jpg")]
    assert [path.name for path in natural_sorted(paths)] == ["Photo1.jpg", "photo2.jpg", "photo10.jpg"]

