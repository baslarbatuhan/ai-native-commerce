"""Streaming reader for ABO ``listings_*.json.gz`` files and language-tag helpers.

Files are read in the order given (``sources.yaml`` order), never directory order. Each line is one
JSON record; a malformed line raises ``AboFormatError`` naming ``file:line``.

ABO multilingual fields are lists of ``{"language_tag": ..., "value": ...}``. English is chosen per
field: ``en_US`` first, then ``en_GB``, then any other ``en_*`` in tag order. ``tr_TR`` values are
kept separately (evaluation reference, never shown).
"""

from __future__ import annotations

import gzip
import json
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

Record = dict[str, Any]

TR_TAG = "tr_TR"
AMAZON_COM = "amazon.com"


class AboFormatError(ValueError):
    """A listings file contains a line that is not a JSON object."""


@dataclass(frozen=True)
class SourcedRecord:
    record: Record
    file: str
    line: int


def iter_records(paths: Iterable[Path]) -> Iterator[SourcedRecord]:
    """Stream records from gzipped JSON-lines files, in the given order."""
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8", newline="\n") as handle:
            for line_number, line in enumerate(handle, start=1):
                if not line.strip():
                    continue
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise AboFormatError(
                        f"{path.name}:{line_number}: invalid JSON ({exc.msg})"
                    ) from exc
                if not isinstance(record, dict):
                    raise AboFormatError(f"{path.name}:{line_number}: expected a JSON object")
                yield SourcedRecord(record, path.name, line_number)


def english_rank(tag: str) -> tuple[int, str] | None:
    """Sort key of an English tag (``en_US`` < ``en_GB`` < other ``en_*``); None otherwise."""
    if tag == "en_US":
        return (0, tag)
    if tag == "en_GB":
        return (1, tag)
    if tag.startswith("en_"):
        return (2, tag)
    return None


def _entries(record: Record, field: str) -> list[dict[str, Any]]:
    value = record.get(field)
    if not isinstance(value, list):
        return []
    return [entry for entry in value if isinstance(entry, dict)]


def english_tag(record: Record, field: str) -> str | None:
    """The preferred English language tag present in ``field``, or None."""
    ranks = [
        rank
        for entry in _entries(record, field)
        if isinstance(tag := entry.get("language_tag"), str)
        and (rank := english_rank(tag)) is not None
    ]
    return min(ranks)[1] if ranks else None


def english_entries(record: Record, field: str) -> list[dict[str, Any]]:
    """All entries of ``field`` in its preferred English tag, in record order."""
    tag = english_tag(record, field)
    if tag is None:
        return []
    return [entry for entry in _entries(record, field) if entry.get("language_tag") == tag]


def english_values(record: Record, field: str) -> list[str]:
    return [
        v for entry in english_entries(record, field) if isinstance(v := entry.get("value"), str)
    ]


def english_value(record: Record, field: str) -> str | None:
    values = english_values(record, field)
    return values[0] if values else None


def tr_values(record: Record, field: str) -> list[str]:
    return [
        v
        for entry in _entries(record, field)
        if entry.get("language_tag") == TR_TAG and isinstance(v := entry.get("value"), str)
    ]


def product_type(record: Record) -> str | None:
    for entry in _entries(record, "product_type"):
        value = entry.get("value")
        if isinstance(value, str) and value:
            return value
    return None


def item_id(record: Record) -> str | None:
    value = record.get("item_id")
    return value if isinstance(value, str) and value else None


def domain(record: Record) -> str:
    value = record.get("domain_name")
    return value if isinstance(value, str) else ""


def image_ids(record: Record) -> tuple[str | None, list[str]]:
    main = record.get("main_image_id")
    others = record.get("other_image_id")
    return (
        main if isinstance(main, str) and main else None,
        [o for o in others if isinstance(o, str) and o] if isinstance(others, list) else [],
    )
