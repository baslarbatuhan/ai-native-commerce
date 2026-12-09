"""Synthetic ABO-shaped fixtures written by the tests (no downloaded data is ever used in tests)."""

from __future__ import annotations

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
from typing import Any

Record = dict[str, Any]


def tagged(tag: str, *values: str) -> list[dict[str, str]]:
    return [{"language_tag": tag, "value": v} for v in values]


def make_record(
    item_id: str,
    *,
    product_type: str = "CHAIR",
    name: str | None = None,
    name_tag: str = "en_US",
    bullets: tuple[str, ...] = ("Solid wood frame", "Easy to assemble", "Seats one adult"),
    description: str | None = None,
    brand: str | None = "Rivet",
    color: list[dict[str, Any]] | None = None,
    main_image: str | None = None,
    other_images: tuple[str, ...] = (),
    domain: str = "amazon.com",
    extra: Record | None = None,
) -> Record:
    record: Record = {
        "item_id": item_id,
        "domain_name": domain,
        "product_type": [{"value": product_type}],
        "item_name": tagged(
            name_tag, name if name is not None else f"Fixture product {item_id} with a name"
        ),
        "main_image_id": main_image if main_image is not None else f"IMG{item_id}",
    }
    if bullets:
        record["bullet_point"] = tagged(name_tag, *bullets)
    if description is not None:
        record["product_description"] = tagged(name_tag, description)
    if brand is not None:
        record["brand"] = tagged(name_tag, brand)
    if color is not None:
        record["color"] = color
    if other_images:
        record["other_image_id"] = list(other_images)
    if extra:
        record.update(extra)
    return record


def write_listings(path: Path, records: list[Record] | list[str]) -> str:
    """Write a gzipped JSON-lines file (records or raw lines); returns its SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [r if isinstance(r, str) else json.dumps(r, ensure_ascii=False) for r in records]
    data = ("\n".join(lines) + "\n").encode("utf-8")
    # mtime=0 keeps the gzip bytes (and so the SHA-256) stable.
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as gz:
        gz.write(data)
    path.write_bytes(buffer.getvalue())
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_images_csv(path: Path, rows: list[tuple[str, int, int, str]]) -> str:
    """rows: (image_id, height, width, path). Returns the SHA-256."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = io.StringIO(newline="")
    writer = csv.writer(text, lineterminator="\n")
    writer.writerow(["image_id", "height", "width", "path"])
    writer.writerows(rows)
    buffer = io.BytesIO()
    with gzip.GzipFile(fileobj=buffer, mode="wb", mtime=0) as gz:
        gz.write(text.getvalue().encode("utf-8"))
    path.write_bytes(buffer.getvalue())
    return hashlib.sha256(path.read_bytes()).hexdigest()
