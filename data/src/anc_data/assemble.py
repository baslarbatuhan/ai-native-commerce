"""Assembly of the ``catalog-import.v1`` document and ``manifest.json``; the deterministic writer.

- Categories sorted by key, products by SKU, object members in schema order, attributes by key.
- Output bytes: ``json.dumps(ensure_ascii=False, indent=2) + "\\n"`` encoded as UTF-8 and written as
  bytes (no newline translation on Windows). Two builds from the same inputs give identical bytes
  whatever ``PYTHONHASHSEED`` is: nothing iterates a set or relies on input order.
- The manifest holds cache-independent facts only (no timestamps, durations or memory figures).
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anc_data import attributes, pricing, segment
from anc_data.clean import clean_text
from anc_data.config import Categories, Glossary, SourceFile
from anc_data.select import Candidate, SelectionResult
from anc_data.translator import Translator

CATALOG_FILE = "catalog.v1.json"
MANIFEST_FILE = "manifest.json"
NOTICE_FILE = "NOTICE.md"
FORMAT_VERSION = 1
MANIFEST_VERSION = 1
STATUS = "ACTIVE"

Json = dict[str, Any]


def render_json(value: Any) -> bytes:
    """The one JSON serialization: raw UTF-8, 2-space indent, LF, one trailing newline."""
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_bytes_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# --- translation ----------------------------------------------------------------------------------


@dataclass
class Translations:
    """English segment -> Turkish, and how many fell back to English (empty after cleaning)."""

    texts: dict[str, str]
    fallback_en: int

    def get(self, english: str) -> str:
        return self.texts[english]


def _text_segments(candidate: Candidate) -> Iterable[str]:
    listing = candidate.listing
    yield listing.name
    yield from listing.highlights
    if listing.description is not None:
        for body, _ in segment.split(listing.description):
            if body:
                yield body


def translate_all(
    items: Sequence[Candidate], translator: Translator, glossary: Glossary
) -> Translations:
    """Translate every unique segment once, in sorted order (stable batches, cache-friendly)."""
    unique = {s for c in items for s in _text_segments(c)}
    unique.update(attributes.mt_segments((c.listing.attributes for c in items), glossary))
    ordered = sorted(unique)
    outputs = translator.translate(ordered)
    if len(outputs) != len(ordered):
        raise RuntimeError(
            f"translator {translator.name} returned {len(outputs)} outputs "
            f"for {len(ordered)} inputs"
        )
    texts: dict[str, str] = {}
    fallback = 0
    for english, raw in zip(ordered, outputs, strict=True):
        # MT output goes through the full clean (never a case change); nothing left -> the English
        # text.
        cleaned = clean_text(raw)
        if cleaned is None:
            fallback += 1
            cleaned = english
        texts[english] = cleaned
    return Translations(texts, fallback)


def _translate_description(description: str, translations: Translations) -> str:
    return segment.reassemble(
        [
            (translations.get(body) if body else body, sep)
            for body, sep in segment.split(description)
        ]
    )


# --- document -------------------------------------------------------------------------------------


def category_entries(categories: Categories) -> list[Json]:
    entries: list[Json] = []
    for root in categories.roots:
        entries.append(
            {
                "key": root.key,
                "position": root.position,
                "name": {"en": root.name.en, "tr": root.name.tr},
            }
        )
        entries.extend(
            {
                "key": leaf.key,
                "position": leaf.position,
                "name": {"en": leaf.name.en, "tr": leaf.name.tr},
            }
            for leaf in root.leaves
        )
    return sorted(entries, key=lambda e: e["key"])


def product_entry(
    candidate: Candidate, categories: Categories, glossary: Glossary, translations: Translations
) -> Json:
    listing = candidate.listing
    root = categories.root(candidate.root)
    price = pricing.price_for_sku(listing.sku, root.price_min, root.price_max)
    product: Json = {
        "sku": listing.sku,
        "categoryKey": candidate.category_key,
        "status": STATUS,
        "name": {"en": listing.name, "tr": translations.get(listing.name)},
    }
    if listing.description is not None:
        product["description"] = {
            "en": listing.description,
            "tr": _translate_description(listing.description, translations),
        }
    if listing.highlights:
        product["highlights"] = {
            "en": list(listing.highlights),
            "tr": [translations.get(h) for h in listing.highlights],
        }
    if listing.brand is not None:
        product["brand"] = listing.brand
    if listing.attributes:
        product["attributes"] = attributes.localize(
            listing.attributes, glossary, translations.texts
        )
    product["price"] = {"amount": pricing.format_amount(price), "currency": pricing.CURRENCY}
    product["stockQuantity"] = pricing.stock_for_sku(listing.sku)
    product["images"] = [
        {"url": i.url, "width": i.width, "height": i.height} for i in listing.images
    ]
    return product


def build_document(
    selection: SelectionResult,
    categories: Categories,
    glossary: Glossary,
    translations: Translations,
) -> Json:
    products = [product_entry(c, categories, glossary, translations) for c in selection.items]
    products.sort(key=lambda p: p["sku"])
    return {
        "formatVersion": FORMAT_VERSION,
        "categories": category_entries(categories),
        "products": products,
    }


# --- manifest -------------------------------------------------------------------------------------


def build_manifest(
    *,
    document: Json,
    catalog_bytes: bytes,
    selection: SelectionResult,
    categories: Categories,
    inputs: Sequence[SourceFile],
    translator: Mapping[str, Any],
    translations: Translations,
) -> Json:
    per_root = {
        root.key: selection.per_root.get(root.key, 0)
        for root in sorted(categories.roots, key=lambda r: r.key)
    }
    return {
        "manifestVersion": MANIFEST_VERSION,
        "selectionVersion": categories.selection.version,
        "python": platform.python_version(),
        "inputs": [{"name": f.name, "sha256": f.sha256} for f in inputs],
        "translator": dict(translator),
        "counts": {
            "categories": len(document["categories"]),
            "products": len(document["products"]),
            "perRoot": per_root,
            "perLeaf": dict(sorted(selection.per_leaf.items())),
        },
        "selection": {
            "warnings": list(selection.warnings),
            "skuCollisions": list(selection.sku_collisions),
            "variantDrops": selection.variant_drops,
        },
        "translation": {
            "segments": len(translations.texts),
            "fallbackEn": translations.fallback_en,
        },
        "catalog": {"file": CATALOG_FILE, "sha256": sha256_bytes(catalog_bytes)},
    }


def write_outputs(out_dir: Path, catalog_bytes: bytes, manifest: Json) -> tuple[Path, Path]:
    catalog_path = out_dir / CATALOG_FILE
    manifest_path = out_dir / MANIFEST_FILE
    write_bytes_atomic(catalog_path, catalog_bytes)
    write_bytes_atomic(manifest_path, render_json(manifest))
    return catalog_path, manifest_path
