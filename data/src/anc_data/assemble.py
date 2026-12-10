"""Assembly of the ``catalog-import.v1`` document and ``manifest.json``; the deterministic writer.

- Categories sorted by key, products by SKU, object members in schema order, attributes by key.
- Output bytes: ``json.dumps(ensure_ascii=False, indent=2) + "\\n"`` encoded as UTF-8 and written as
  bytes (no newline translation on Windows). Two builds from the same inputs give identical bytes
  whatever ``PYTHONHASHSEED`` is: nothing iterates a set or relies on input order.
- The manifest holds cache-independent facts only (no timestamps, durations or memory figures): the
  translator block (model, versions, settings, fingerprint) and the QA outcome counts, which a warm
  build derives from the cached outcomes.
- Product names are translated without a leading brand (``mt.brand``), which is put back verbatim.
"""

from __future__ import annotations

import hashlib
import json
import os
import platform
import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from anc_data import attributes, pricing, segment
from anc_data.config import Categories, Glossary, SourceFile
from anc_data.mt import brand, qa, translate
from anc_data.select import Candidate, SelectionResult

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
    """English segment -> Turkish, product names -> Turkish names, and the QA facts.

    ``outcomes`` counts every unique segment by its final outcome (``ok``, ``retried``, ``flagged``,
    ``fallback_en``; derived from the cache plus the post-cache rules on a warm build), ``flags``
    the first-pass QA flags, ``checks`` the post-cache corrections and checks
    (``translate.CHECKS``), ``left`` the artefacts still present in the final Turkish text.
    """

    texts: dict[str, str]
    names: dict[tuple[str, str | None], str]
    outcomes: dict[str, int]
    flags: dict[str, int]
    checks: dict[str, int]
    left: dict[str, int]
    brand_prefixed_names: int
    brand_prefixed_names_strict: int

    def get(self, english: str) -> str:
        return self.texts[english]

    def name(self, english: str, brand: str | None) -> str:
        return self.names[(english, brand)]

    @property
    def fallback_en(self) -> int:
        return self.outcomes.get(translate.FALLBACK_EN, 0)


def _body_segments(candidate: Candidate) -> Iterable[str]:
    listing = candidate.listing
    yield from listing.highlights
    if listing.description is not None:
        for body, _ in segment.split(listing.description):
            if body:
                yield body


def translate_names(
    names: Iterable[tuple[str, str | None]], results: Mapping[str, translate.Translated]
) -> dict[tuple[str, str | None], str]:
    """Turkish names: a leading brand is kept verbatim and only the rest is translated."""
    out: dict[tuple[str, str | None], str] = {}
    for name, brand_value in names:
        parts = brand.split_name(name, brand_value)
        out[(name, brand_value)] = (
            parts.join(results[parts.remainder].tr) if parts.remainder else name
        )
    return out


def name_segments(names: Iterable[tuple[str, str | None]]) -> set[str]:
    return {r for n, b in names if (r := brand.split_name(n, b).remainder)}


_DIGIT_RUN = re.compile(r"[0-9]+")
_INCH_GLUED_WORD = re.compile(r"\d\"[^\W\d_]{2,}")
_INCH_DETACHED = re.compile(r"(?<![\d.,])(\d+(?:[.,]\d+)?) \"")
_INCH_SPACE_LETTER = re.compile(r"\d\" [WHDLGYU](?![^\W\d_])")
_SOURCE_INCH_LETTER = re.compile(r"\d[\"”″][WHDL](?![^\W\d_])")
_SOURCE_CURLY_INCH = re.compile(r"\d[”″]")
_BY_LEFT = re.compile(r"\d(?:\s?(?:cm|mm|m|in|inch|inches|ft|feet)|[\"”″'])? by \d")
_PERCENT_AFTER_NUMBER = re.compile(r"\d ?%")
_SOURCE_GLUED_WORD = re.compile(r"\d[\"”″][^\W\d_]{2,}")
_TR_DEGREE_SPACED = re.compile(r"\d °[CF]")
LEFT_KEYS = (
    "byLeftUntouched",
    "degreeSpaced",
    "digitMismatch",
    "inchCurlySource",
    "inchDetached",
    "inchGluedToWord",
    "inchSpaceBeforeDimensionLetter",
    "percentAfterNumber",
    "unkMismatch",
)


def artefacts_left(results: Mapping[str, translate.Translated]) -> dict[str, int]:
    """Unique segments whose final text still shows an artefact (``fallback_en`` segments are
    English and never count). Each counter measures the text, not what a rule claims to have done:

    - ``inchGluedToWord``: ``18"altın`` (a mark glued to a word the source did not glue; the
      source's own ``7.5"Handle`` copied by the model does not count);
    - ``inchDetached``: ``18 "`` where the source marks 18 as inches;
    - ``inchSpaceBeforeDimensionLetter``: ``0.28" W`` where the source has ``0.28"W`` (accepted);
    - ``inchCurlySource``: segments whose source uses ``”``/``″`` as the inch mark (now recognised);
    - ``byLeftUntouched``: ``<n>[unit] by <n>`` the MT input rule deliberately left (years, brands);
    - ``percentAfterNumber``: ``100%`` kept in English order;
    - ``degreeSpaced``: ``60 °C'ye`` (a space between the number and the degree sign; standard
      Turkish typography, listed, not changed);
    - ``digitMismatch``: digit runs still differ from the source (short or ``ok`` segments);
    - ``unkMismatch``: a lost out-of-vocabulary symbol.
    """
    left: Counter[str] = Counter()
    for english, result in results.items():
        if result.outcome == translate.FALLBACK_EN:
            continue
        source = translate.mt_source(english)
        tr = result.tr
        numbers = translate.inch_numbers(source)
        left["inchGluedToWord"] += bool(
            _INCH_GLUED_WORD.search(tr) and not _SOURCE_GLUED_WORD.search(source)
        )
        left["inchDetached"] += any(
            m.group(1).replace(",", ".") in numbers for m in _INCH_DETACHED.finditer(tr)
        )
        left["inchSpaceBeforeDimensionLetter"] += bool(
            _SOURCE_INCH_LETTER.search(source) and _INCH_SPACE_LETTER.search(tr)
        )
        left["inchCurlySource"] += bool(_SOURCE_CURLY_INCH.search(source))
        left["byLeftUntouched"] += bool(_BY_LEFT.search(source))
        left["percentAfterNumber"] += bool(_PERCENT_AFTER_NUMBER.search(tr))
        left["degreeSpaced"] += bool(_TR_DEGREE_SPACED.search(tr))
        left["digitMismatch"] += qa.digits_differ(source, tr)
        left["unkMismatch"] += translate.UNK_MISMATCH in result.checks
    return {k: left[k] for k in LEFT_KEYS}


def translate_all(
    items: Sequence[Candidate], translator: translate.SegmentTranslator, glossary: Glossary
) -> Translations:
    """Translate every unique segment once (names without their brand prefix, bullets,
    description sentences, attribute values); QA, retry, the English fallback and the post-cache
    rules happen in the translator."""
    names = sorted(
        {(c.listing.name, c.listing.brand) for c in items}, key=lambda nb: (nb[0], nb[1] or "")
    )
    unique = name_segments(names)
    unique.update(s for c in items for s in _body_segments(c))
    unique.update(attributes.mt_segments((c.listing.attributes for c in items), glossary))
    ordered = sorted(unique)
    outputs = translator.translate(ordered)
    if len(outputs) != len(ordered):
        raise RuntimeError(
            f"translator {translator.name} returned {len(outputs)} outputs "
            f"for {len(ordered)} inputs"
        )
    results = dict(zip(ordered, outputs, strict=True))
    outcomes = Counter(r.outcome for r in outputs)
    flags = Counter(f for r in outputs for f in r.flags)
    checks = Counter(c for r in outputs for c in r.checks)
    return Translations(
        texts={english: r.tr for english, r in results.items()},
        names=translate_names(names, results),
        outcomes={o: outcomes.get(o, 0) for o in translate.OUTCOMES},
        flags={f: flags.get(f, 0) for f in qa.ALL_FLAGS},
        checks={c: checks.get(c, 0) for c in translate.CHECKS},
        left=artefacts_left(results),
        brand_prefixed_names=sum(1 for n, b in names if brand.split_name(n, b).prefix),
        brand_prefixed_names_strict=sum(
            1 for n, b in names if brand.split_name(n, b, relaxed=False).prefix
        ),
    )


def _brand_core(value: str) -> str:
    return value.rstrip(brand.BRAND_TRAILING).casefold()


def brand_losses(document: Mapping[str, Any]) -> dict[str, int]:
    """Known limits about brands, counted on the document:

    - ``brandInsideNameLost``: names whose English contains the brand **not** at the start (a
      leading brand is kept verbatim), e.g. ``… Sofa by Stone & Beam``, while the Turkish lost it;
    - ``brandLostInHighlights``: highlight **instances** (not unique segments) that lost the brand
      (``Mama Bear`` -> ``Anne Ayı``); brands inside bullets are translated like any text;
    - ``brandlessFindNames``: products without a brand value whose Turkish name starts with a
      translated ``find`` (``Bul``, ``bul.``): with no brand there is nothing to detach.
    """
    names = highlights = brandless_find = 0
    for product in document.get("products", []):
        core = _brand_core(product.get("brand") or "")
        if not core:
            brandless_find += bool(_TRANSLATED_FIND.match(product["name"]["tr"]))
            continue
        name = product["name"]
        names += core in name["en"].casefold() and core not in name["tr"].casefold()
        pairs = product.get("highlights") or {"en": [], "tr": []}
        highlights += sum(
            1
            for en, tr in zip(pairs["en"], pairs["tr"], strict=True)
            if core in en.casefold() and core not in tr.casefold()
        )
    return {
        "brandInsideNameLost": names,
        "brandLostInHighlights": highlights,
        "brandlessFindNames": brandless_find,
    }


_TRANSLATED_FIND = re.compile(r"bul\b", re.IGNORECASE)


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
        "name": {"en": listing.name, "tr": translations.name(listing.name, listing.brand)},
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
            "outcomes": dict(translations.outcomes),
            "firstPassFlags": dict(translations.flags),
            "postCache": dict(translations.checks),
            "brandPrefixedNames": translations.brand_prefixed_names,
            "brandPrefixedNamesStrictMatch": translations.brand_prefixed_names_strict,
            "knownLimits": {**translations.left, **brand_losses(document)},
        },
        "catalog": {"file": CATALOG_FILE, "sha256": sha256_bytes(catalog_bytes)},
    }


def write_outputs(out_dir: Path, catalog_bytes: bytes, manifest: Json) -> tuple[Path, Path]:
    catalog_path = out_dir / CATALOG_FILE
    manifest_path = out_dir / MANIFEST_FILE
    write_bytes_atomic(catalog_path, catalog_bytes)
    write_bytes_atomic(manifest_path, render_json(manifest))
    return catalog_path, manifest_path
