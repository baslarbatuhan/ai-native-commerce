from __future__ import annotations

from pathlib import Path

from abo_fixtures import write_images_csv

from anc_data import images
from anc_data.images import ImageMeta

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com/images/small/"
INDEX = {
    "main": ImageMeta(1000, 500, "aa/main.jpg"),
    "o1": ImageMeta(100, 100, "bb/o1.jpg"),
    "o2": ImageMeta(2000, 2000, "cc/o2.jpg"),
    "o3": ImageMeta(300, 600, "dd/o3.jpg"),
    "o4": ImageMeta(10, 10, "ee/o4.jpg"),
}


def urls(result: list[images.Image]) -> list[str]:
    return [i.url.removeprefix(BASE) for i in result]


def test_main_first_then_others_in_order() -> None:
    out = images.resolve("main", ["o1", "o2"], INDEX, BASE)
    assert urls(out) == ["aa/main.jpg", "bb/o1.jpg", "cc/o2.jpg"]


def test_capped_at_main_plus_three_others() -> None:
    out = images.resolve("main", ["o1", "o2", "o3", "o4"], INDEX, BASE)
    assert urls(out) == ["aa/main.jpg", "bb/o1.jpg", "cc/o2.jpg", "dd/o3.jpg"]


def test_deduped() -> None:
    out = images.resolve("main", ["main", "o1", "o1", "o2"], INDEX, BASE)
    assert urls(out) == ["aa/main.jpg", "bb/o1.jpg", "cc/o2.jpg"]


def test_unresolvable_ids_are_skipped_and_do_not_use_the_cap() -> None:
    out = images.resolve("missing", ["x", "o1", "y", "o2", "o3", "o4"], INDEX, BASE)
    assert urls(out) == ["bb/o1.jpg", "cc/o2.jpg", "dd/o3.jpg"]


def test_no_image_resolves_to_empty() -> None:
    assert images.resolve(None, [], INDEX, BASE) == []
    assert images.resolve("missing", ["x"], INDEX, BASE) == []


def test_https_base() -> None:
    (image,) = images.resolve("o1", [], INDEX, BASE)
    assert image.url == "https://amazon-berkeley-objects.s3.amazonaws.com/images/small/bb/o1.jpg"


def test_dimension_scaling() -> None:
    assert images.scale(2000, 1000) == (256, 128)  # landscape
    assert images.scale(500, 1000) == (128, 256)  # portrait
    assert images.scale(200, 100) == (200, 100)  # < 256 unchanged, never upscaled
    assert images.scale(256, 256) == (256, 256)
    assert images.scale(10000, 1) == (256, 1)  # 0.0256 would round to 0; the minimum is 1
    assert images.scale(1001, 1000) == (256, 256)  # 255.74 rounds half-up to 256
    assert images.scale(1000, 3) == (256, 1)  # 0.768 -> 1


def test_resolve_uses_scaled_dimensions() -> None:
    (image,) = images.resolve("main", [], INDEX, BASE)
    assert (image.width, image.height) == (128, 256)


def test_load_index(tmp_path: Path) -> None:
    path = tmp_path / "images.csv.gz"
    write_images_csv(path, [("010-mllS7JL", 106, 107, "14/14fe8812.jpg")])
    assert images.load_index(path) == {"010-mllS7JL": ImageMeta(106, 107, "14/14fe8812.jpg")}
