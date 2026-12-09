"""Image resolution through ABO's ``images.csv.gz`` (``image_id,height,width,path``).

``main_image_id`` first, then up to 3 ``other_image_id``s, deduped, unresolvable ids skipped. URLs
point at the small-image base from ``sources.yaml``. ``width``/``height`` are the original size
scaled so the longer side is at most 256 (never upscaled); each side is ``max(1, round(...))`` with
exact integer half-up rounding, so the result is derived and may differ from the real small file by
1 px.
"""

from __future__ import annotations

import csv
import gzip
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

SMALL_MAX_SIDE = 256
MAX_OTHER_IMAGES = 3


@dataclass(frozen=True)
class ImageMeta:
    height: int
    width: int
    path: str


@dataclass(frozen=True)
class Image:
    url: str
    width: int
    height: int


def load_index(path: Path) -> dict[str, ImageMeta]:
    index: dict[str, ImageMeta] = {}
    with gzip.open(path, "rt", encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            index[row["image_id"]] = ImageMeta(int(row["height"]), int(row["width"]), row["path"])
    return index


def _scaled(side: int, longest: int) -> int:
    # round(side * 256 / longest), half up, in exact integer arithmetic.
    return max(1, (2 * side * SMALL_MAX_SIDE + longest) // (2 * longest))


def scale(width: int, height: int) -> tuple[int, int]:
    longest = max(width, height)
    if longest <= SMALL_MAX_SIDE:
        return width, height
    return _scaled(width, longest), _scaled(height, longest)


def resolve(
    main_id: str | None, other_ids: list[str], index: Mapping[str, ImageMeta], url_base: str
) -> list[Image]:
    """The main image (if resolvable), then up to 3 resolvable other images, deduped."""
    out: list[Image] = []
    seen: set[str] = set()

    def add(image_id: str) -> bool:
        if image_id in seen:
            return False
        seen.add(image_id)
        meta = index.get(image_id)
        if meta is None:
            return False
        width, height = scale(meta.width, meta.height)
        out.append(Image(url_base + meta.path, width, height))
        return True

    if main_id is not None:
        add(main_id)
    others = 0
    for image_id in other_ids:
        if others == MAX_OTHER_IMAGES:
            break
        if add(image_id):
            others += 1
    return out
