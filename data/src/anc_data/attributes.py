"""Product attributes: ABO field -> snake_case key with ``{en, tr}`` values.

``color`` prefers ``standardized_values[0]`` over the free-text value. Each value is cleaned and at
most 80 characters (longer values are dropped); several values are joined with ``", "`` (while the
joined text fits in 80 characters). Turkish: colour values found in ``glossary.tr.yaml`` use the
glossary; everything else is machine translated, each unique value once for the whole catalog.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from anc_data import abo
from anc_data.clean import clean_text
from anc_data.config import Glossary

MAX_VALUE = 80
JOINER = ", "
KEY = re.compile(r"^[a-z][a-z0-9_]{0,39}$")

# ABO field -> attribute key, in output order (the output dict is sorted by key anyway).
FIELD_KEYS: tuple[tuple[str, str], ...] = (
    ("color", "color"),
    ("material", "material"),
    ("fabric_type", "fabric_type"),
    ("finish_type", "finish_type"),
    ("item_shape", "shape"),
    ("style", "style"),
    ("pattern", "pattern"),
)
GLOSSARY_KEYS = frozenset({"color"})

Attributes = dict[str, tuple[str, ...]]


def _raw_value(field: str, entry: Mapping[str, Any]) -> Any:
    if field == "color":
        standardized = entry.get("standardized_values")
        if isinstance(standardized, list) and standardized and isinstance(standardized[0], str):
            return standardized[0]
    return entry.get("value")


def extract(record: abo.Record) -> Attributes:
    """English attribute values per key (parts in record order, deduped casefolded)."""
    out: Attributes = {}
    for field, key in FIELD_KEYS:
        parts: list[str] = []
        seen: set[str] = set()
        length = 0
        for entry in abo.english_entries(record, field):
            raw = _raw_value(field, entry)
            value = clean_text(raw) if isinstance(raw, str) else None
            if value is None or len(value) > MAX_VALUE or value.casefold() in seen:
                continue
            added = len(value) + (len(JOINER) if parts else 0)
            if length + added > MAX_VALUE:
                continue
            seen.add(value.casefold())
            parts.append(value)
            length += added
        if parts:
            out[key] = tuple(parts)
    return out


def english(parts: tuple[str, ...]) -> str:
    return JOINER.join(parts)


def _glossary_tr(key: str, part: str, glossary: Glossary) -> str | None:
    return glossary.color(part) if key in GLOSSARY_KEYS else None


def mt_segments(all_attributes: Iterable[Attributes], glossary: Glossary) -> list[str]:
    """Unique attribute values that need MT, sorted (each translated once, in a stable order)."""
    needed = {
        part
        for attrs in all_attributes
        for key, parts in attrs.items()
        for part in parts
        if _glossary_tr(key, part, glossary) is None
    }
    return sorted(needed)


def localize(
    attrs: Attributes, glossary: Glossary, mt: Mapping[str, str]
) -> dict[str, dict[str, str]]:
    """``{key: {"en", "tr"}}`` sorted by key; TR from the glossary, else from ``mt``."""
    out: dict[str, dict[str, str]] = {}
    for key in sorted(attrs):
        if not KEY.match(key):
            raise ValueError(f"attribute key {key!r} does not match {KEY.pattern}")
        parts = attrs[key]
        tr_parts = [_glossary_tr(key, part, glossary) or mt[part] for part in parts]
        out[key] = {"en": english(parts), "tr": JOINER.join(tr_parts)}
    return out
