"""Validation of a seed directory (``catalog.v1.json`` + ``manifest.json`` + ``NOTICE.md``).

- JSON Schema Draft 2020-12 with ``FORMAT_CHECKER`` (``format: uri`` is only asserted because
  ``rfc3986-validator`` is installed; ``https://bad host/x.jpg`` proves it);
- invariants: parents present, product category keys present, unique SKUs and keys, highlights of
  equal length, description in both locales or neither, TRY only, image URLs on the ABO small-image
  base;
- category slugs (``slugs.category_slug``, a port of commerce's ``Slugger``): non-empty, one
  category per slug (a category may reuse a slug across its own two locales), and no collision with
  the commerce fixtures that share the IT database;
- counts per root and in total; file size, UTF-8, LF only, trailing newline; manifest checksum;
  the manifest's MT outcome counts (``ok + retried + flagged + fallback_en == segments``); NOTICE.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from jsonschema import Draft202012Validator

from anc_data import pricing, slugs
from anc_data.assemble import CATALOG_FILE, MANIFEST_FILE, NOTICE_FILE
from anc_data.config import Validation
from anc_data.mt.translate import OUTCOMES

LICENCE_MARKER = "CC BY 4.0"
MAX_ERRORS_PER_KIND = 20


def load_schema(path: Path) -> dict[str, Any]:
    schema = json.loads(path.read_bytes().decode("utf-8"))
    Draft202012Validator.check_schema(schema)
    return schema


def schema_errors(document: Any, schema: Mapping[str, Any]) -> list[str]:
    validator = Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER)
    errors = sorted(
        validator.iter_errors(document), key=lambda e: (list(map(str, e.absolute_path)), e.message)
    )
    return [f"schema: /{'/'.join(map(str, e.absolute_path))}: {e.message}" for e in errors]


def fixture_slugs(paths: Iterable[Path]) -> dict[str, str]:
    """Category slugs (both locales) of the commerce fixture catalogs: slug -> "file: key"."""
    out: dict[str, str] = {}
    for path in paths:
        document = json.loads(path.read_bytes().decode("utf-8"))
        for category in document.get("categories", []):
            for locale in ("en", "tr"):
                slug = slugs.category_slug(category["name"][locale])
                if slug:
                    out.setdefault(slug, f"{path.name}: {category['key']}")
    return out


def _root(key: str) -> str:
    return key.split("/", 1)[0]


def invariant_errors(document: Mapping[str, Any], *, image_url_base: str) -> list[str]:
    errors: list[str] = []
    categories = document.get("categories", [])
    products = document.get("products", [])
    keys = [c.get("key") for c in categories]
    key_set = set(keys)
    for key, n in sorted(Counter(keys).items(), key=lambda kv: str(kv[0])):
        if n > 1:
            errors.append(f"category {key}: key appears {n} times")
    for key in sorted(k for k in key_set if isinstance(k, str) and "/" in k):
        parent = key.rsplit("/", 1)[0]
        if parent not in key_set:
            errors.append(f"category {key}: parent {parent} is missing")
    skus = [p.get("sku") for p in products]
    for sku, n in sorted(Counter(skus).items(), key=lambda kv: str(kv[0])):
        if n > 1:
            errors.append(f"product {sku}: SKU appears {n} times")
    for product in products:
        sku = product.get("sku")
        if product.get("categoryKey") not in key_set:
            errors.append(f"product {sku}: category {product.get('categoryKey')} is missing")
        highlights = product.get("highlights")
        if isinstance(highlights, dict) and len(highlights.get("en", [])) != len(
            highlights.get("tr", [])
        ):
            errors.append(f"product {sku}: highlights en/tr have different lengths")
        description = product.get("description")
        if description is not None and (
            not isinstance(description, dict) or set(description) != {"en", "tr"}
        ):
            errors.append(f"product {sku}: description must have both en and tr, or be absent")
        currency = (product.get("price") or {}).get("currency")
        if currency != pricing.CURRENCY:
            errors.append(f"product {sku}: currency {currency} is not {pricing.CURRENCY}")
        for image in product.get("images", []):
            url = image.get("url", "")
            if not isinstance(url, str) or not url.startswith(image_url_base):
                errors.append(f"product {sku}: image {url} is not on {image_url_base}")
    return errors


def slug_errors(document: Mapping[str, Any], fixtures: Mapping[str, str]) -> list[str]:
    errors: list[str] = []
    owner: dict[str, str] = {}
    for category in sorted(document.get("categories", []), key=lambda c: str(c.get("key"))):
        key = category.get("key")
        for locale in ("en", "tr"):
            name = category.get("name", {}).get(locale, "")
            slug = slugs.category_slug(name)
            if not slug:
                errors.append(f"category {key}: {locale} name {name!r} yields an empty slug")
                continue
            if slug in owner and owner[slug] != key:
                errors.append(
                    f"category {key}: {locale} slug {slug!r} is also used by {owner[slug]}"
                )
            owner.setdefault(slug, key)
            if slug in fixtures:
                errors.append(
                    f"category {key}: {locale} slug {slug!r} collides with commerce fixture "
                    f"{fixtures[slug]}"
                )
    return errors


def count_errors(document: Mapping[str, Any], bounds: Validation) -> list[str]:
    errors: list[str] = []
    roots = sorted(c["key"] for c in document.get("categories", []) if "/" not in c.get("key", "/"))
    per_root = Counter(_root(p.get("categoryKey", "")) for p in document.get("products", []))
    for root in roots:
        n = per_root.get(root, 0)
        if not bounds.per_root_min <= n <= bounds.per_root_max:
            errors.append(
                f"root {root}: {n} products, expected {bounds.per_root_min}..{bounds.per_root_max}"
            )
    total = len(document.get("products", []))
    if not bounds.total_min <= total <= bounds.total_max:
        errors.append(f"total: {total} products, expected {bounds.total_min}..{bounds.total_max}")
    return errors


def file_errors(data: bytes, max_bytes: int) -> list[str]:
    errors: list[str] = []
    if len(data) > max_bytes:
        errors.append(f"{CATALOG_FILE}: {len(data)} bytes exceeds the limit of {max_bytes}")
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as exc:
        errors.append(f"{CATALOG_FILE}: not UTF-8 ({exc})")
    if data.startswith(b"\xef\xbb\xbf"):
        errors.append(f"{CATALOG_FILE}: has a UTF-8 BOM")
    if b"\r" in data:
        errors.append(f"{CATALOG_FILE}: contains CR characters (LF line endings only)")
    if not data.endswith(b"\n"):
        errors.append(f"{CATALOG_FILE}: missing trailing newline")
    return errors


def _cap(errors: list[str]) -> list[str]:
    if len(errors) <= MAX_ERRORS_PER_KIND:
        return errors
    return [*errors[:MAX_ERRORS_PER_KIND], f"... and {len(errors) - MAX_ERRORS_PER_KIND} more"]


def validate_document(
    document: Any,
    *,
    schema: Mapping[str, Any],
    image_url_base: str,
    bounds: Validation,
    fixtures: Mapping[str, str],
) -> list[str]:
    errors = _cap(schema_errors(document, schema))
    if not isinstance(document, dict):
        return errors or ["document: expected a JSON object"]
    errors += _cap(invariant_errors(document, image_url_base=image_url_base))
    errors += _cap(slug_errors(document, fixtures))
    errors += count_errors(document, bounds)
    return errors


def validate_seed_dir(
    seed_dir: Path,
    *,
    schema: Mapping[str, Any],
    image_url_base: str,
    bounds: Validation,
    fixtures: Mapping[str, str],
    check_notice: bool = True,
) -> list[str]:
    catalog_path = seed_dir / CATALOG_FILE
    if not catalog_path.exists():
        return [f"{catalog_path}: missing"]
    data = catalog_path.read_bytes()
    errors = file_errors(data, bounds.max_file_bytes)
    try:
        document = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [*errors, f"{CATALOG_FILE}: not valid JSON ({exc})"]
    errors += validate_document(
        document, schema=schema, image_url_base=image_url_base, bounds=bounds, fixtures=fixtures
    )

    errors += _manifest_errors(seed_dir / MANIFEST_FILE, data, document)

    if check_notice:
        notice = seed_dir / NOTICE_FILE
        if not notice.exists():
            errors.append(f"{NOTICE_FILE}: missing")
        elif LICENCE_MARKER not in notice.read_bytes().decode("utf-8"):
            errors.append(f"{NOTICE_FILE}: does not mention {LICENCE_MARKER}")
    return errors


def _manifest_errors(manifest_path: Path, data: bytes, document: Any) -> list[str]:
    errors: list[str] = []
    if not manifest_path.exists():
        errors.append(f"{MANIFEST_FILE}: missing")
    else:
        try:
            manifest = json.loads(manifest_path.read_bytes().decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            return [f"{MANIFEST_FILE}: not valid JSON ({exc})"]
        if not isinstance(manifest, dict):
            return [f"{MANIFEST_FILE}: expected a JSON object"]
        expected = manifest.get("catalog", {}).get("sha256")
        actual = hashlib.sha256(data).hexdigest()
        if expected != actual:
            errors.append(
                f"{MANIFEST_FILE}: catalog SHA-256 {expected} does not match the file ({actual})"
            )
        counts = manifest.get("counts", {})
        if isinstance(document, dict) and (
            counts.get("products") != len(document.get("products", []))
            or counts.get("categories") != len(document.get("categories", []))
        ):
            errors.append(f"{MANIFEST_FILE}: counts do not match {CATALOG_FILE}")
        errors += translation_errors(manifest.get("translation"))
    return errors


def translation_errors(block: Any) -> list[str]:
    """The manifest's MT outcome counts: every outcome present, non-negative, summing to the
    number of unique segments (``ok + retried + flagged + fallback_en == segments``)."""
    where = f"{MANIFEST_FILE}: translation"
    if not isinstance(block, dict):
        return [f"{where} is missing"]
    segments = block.get("segments")
    outcomes = block.get("outcomes")
    if not isinstance(segments, int) or isinstance(segments, bool) or segments < 0:
        return [f"{where}.segments must be a non-negative integer"]
    if not isinstance(outcomes, dict) or sorted(outcomes) != sorted(OUTCOMES):
        return [f"{where}.outcomes must have exactly {', '.join(OUTCOMES)}"]
    errors: list[str] = []
    for name in OUTCOMES:
        value = outcomes[name]
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            errors.append(f"{where}.outcomes.{name} must be a non-negative integer")
    if not errors and sum(outcomes.values()) != segments:
        errors.append(
            f"{where}: outcomes sum to {sum(outcomes.values())}, expected {segments} segments"
        )
    return errors
