"""Listing eligibility, deduplication and the deterministic selection (plan 1.2, "Selection").

Every choice is decided by a SHA-256 rank, never by input, set or dict order:

- record rank ``sha256("<v>:record:" + item_id + "|" + domain + "|" + sha256(canonical record))``
  picks one record per ``item_id`` among its eligible records: the ``amazon.com`` records if there
  are any, else all of them, smallest rank first. Two different records never tie; byte-identical
  ones are interchangeable;
- item rank ``sha256("<v>:" + root + ":" + item_id)`` orders items inside a root (variants, quotas,
  SKU collisions).

``<v>`` is ``selection.version`` from ``categories.yaml`` (``anc-select-v1``).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from anc_data import abo, attributes, clean
from anc_data.config import Categories, Glossary, Placement, Root
from anc_data.images import Image, ImageMeta, resolve

SKU = re.compile(r"^[A-Z0-9]{3,40}$")
NAME_MIN = 10
NAME_MAX = 250
MIN_BULLETS = 2
# A new-goods store: "(Renewed)", "(Refurbished)" and "(Certified ...)" forms are never selected.
_REFURBISHED = re.compile(r"\((?:certified\s+)?(?:renewed|refurbished)\)", re.IGNORECASE)
VARIANTS_PER_KEY = 2

# Rejection reasons (also used by ``profile``).
NO_ITEM_ID = "no_item_id"
BAD_SKU = "bad_sku"
NO_PRODUCT_TYPE = "no_product_type"
NO_ENGLISH_NAME = "no_english_name"
NAME_LENGTH = "name_length"
NO_IMAGE = "no_image"
TOO_LITTLE_TEXT = "too_little_text"
EXCLUDED_TYPE = "excluded_type"
UNMAPPED_TYPE = "unmapped_type"
EXCLUDED_NAME = "excluded_name"
REFURBISHED = "refurbished"


class SelectionError(RuntimeError):
    """A root category has fewer eligible products than the hard minimum."""


def normalize_sku(item_id: str) -> str:
    """``item_id`` uppercased, non-alphanumerics removed (the caller checks ``SKU``)."""
    return re.sub(r"[^A-Z0-9]", "", item_id.upper())


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def canonical(record: abo.Record) -> str:
    return json.dumps(record, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def record_rank(version: str, record: abo.Record) -> str:
    item = abo.item_id(record) or ""
    return _sha256(f"{version}:record:{item}|{abo.domain(record)}|{_sha256(canonical(record))}")


def item_rank(version: str, root: str, item_id: str) -> str:
    return _sha256(f"{version}:{root}:{item_id}")


@dataclass(frozen=True)
class Listing:
    """An eligible ABO record, cleaned (English only)."""

    item_id: str
    sku: str
    domain: str
    product_type: str
    name: str
    brand: str | None
    highlights: tuple[str, ...]
    description: str | None
    attributes: attributes.Attributes
    color_words: tuple[str, ...]
    images: tuple[Image, ...]


def _color_words(record: abo.Record) -> tuple[str, ...]:
    words: list[str] = []
    for entry in abo.english_entries(record, "color"):
        value = entry.get("value")
        if isinstance(value, str):
            words.append(value)
        standardized = entry.get("standardized_values")
        if isinstance(standardized, list):
            words.extend(s for s in standardized if isinstance(s, str))
    return tuple(words)


def check_listing(
    record: abo.Record, index: Mapping[str, ImageMeta], url_base: str
) -> Listing | str:
    """The cleaned listing, or the first eligibility rule it fails (mapping not checked)."""
    item = abo.item_id(record)
    if item is None:
        return NO_ITEM_ID
    sku = normalize_sku(item)
    if not SKU.match(sku):
        return BAD_SKU
    product_type = abo.product_type(record)
    if product_type is None:
        return NO_PRODUCT_TYPE
    full_name = clean.full_name(abo.english_value(record, "item_name"))
    if full_name is None:
        return NO_ENGLISH_NAME
    if _REFURBISHED.search(full_name):
        return REFURBISHED
    if not NAME_MIN <= len(full_name) <= NAME_MAX:
        return NAME_LENGTH
    main_id, other_ids = abo.image_ids(record)
    images = resolve(main_id, other_ids, index, url_base)
    if not images:
        return NO_IMAGE
    highlights = clean.clean_bullets(abo.english_values(record, "bullet_point"))
    description = clean.clean_description(
        abo.english_value(record, "product_description"), highlights
    )
    if len(highlights) < MIN_BULLETS and description is None:
        return TOO_LITTLE_TEXT
    name = clean.cut_at_word(full_name, clean.NAME_MAX)
    return Listing(
        item_id=item,
        sku=sku,
        domain=abo.domain(record),
        product_type=product_type,
        name=name,
        brand=clean.clean_brand(abo.english_value(record, "brand")),
        highlights=tuple(highlights),
        description=description,
        attributes=attributes.extract(record),
        color_words=_color_words(record),
        images=tuple(images),
    )


def place(product_type: str, categories: Categories) -> Placement | str:
    if product_type in categories.selection.excluded_product_types:
        return EXCLUDED_TYPE
    placement = categories.placements.get(product_type)
    return placement if placement is not None else UNMAPPED_TYPE


# --- variants -------------------------------------------------------------------------------------

_PUNCTUATION = re.compile(r"[^\w\s]|_")
_DIGITS = re.compile(r"\d+")
_SIZE_TOKENS = re.compile(
    r"\b(?:x{0,3}s|m|x{0,4}l|\d*x+l|small|medium|large|extra|x large|xx large|petite|plus|"
    r"regular|tall|short|wide|narrow|uk|us|eu|size|sizes|cm|mm|in|inch|inches|ft|feet|pack|"
    r"pcs|count|set|of|oz|ml|qt)\b"
)


def _phrase(text: str) -> str:
    return " ".join(_PUNCTUATION.sub(" ", text.casefold()).split())


def name_excluded(name: str, terms: Iterable[str]) -> bool:
    """True when a term occurs in the name as whole words (a plural ``s``/``es`` is allowed).

    Both sides are casefolded with whitespace collapsed; punctuation is kept, so ``curtain rod``
    hits "Curtain Rods" but not "curtain, Rod pocket", ``vacuum cleaner`` hits "Vacuum Cleaner Bags"
    but not "Vacuum Insulated", and ``hat`` hits "Hats" but not "Hatchet".
    """
    key = _name_key(name)
    return any(
        re.search(rf"(?<!\w){re.escape(_name_key(term))}(?:e?s)?(?!\w)", key) for term in terms
    )


def _name_key(text: str) -> str:
    return " ".join(text.casefold().split())


def variant_key(name: str, color_words: Iterable[str], glossary: Glossary) -> str:
    """Casefolded English name without colours, digits and size tokens, whitespace collapsed."""
    text = _phrase(name)
    phrases = {_phrase(w) for w in (*color_words, *glossary.colors)}
    for phrase in sorted((p for p in phrases if p), key=lambda p: (-len(p), p)):
        text = re.sub(rf"(?<!\S){re.escape(phrase)}(?!\S)", " ", text)
    text = _DIGITS.sub(" ", text)
    text = _SIZE_TOKENS.sub(" ", " ".join(text.split()))
    return " ".join(text.split())


# --- selection ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Candidate:
    listing: Listing
    root: str
    category_key: str
    rank: str  # item rank in its root


@dataclass
class SelectionResult:
    items: list[Candidate]  # sorted by SKU
    per_root: dict[str, int]
    per_leaf: dict[str, int]
    warnings: list[str]
    rejections: dict[str, int]
    sku_collisions: list[str]
    variant_drops: int


def _winner_key(version: str, record: abo.Record) -> tuple[int, str]:
    return (0 if abo.domain(record) == abo.AMAZON_COM else 1, record_rank(version, record))


def _allocate(root: Root, ranked: list[Candidate], quota: int) -> list[Candidate]:
    """Quota split evenly over the leaves (remainder to the first); shortfalls refilled by rank."""
    if not root.leaves:
        return ranked[:quota]
    base, extra = divmod(quota, len(root.leaves))
    taken: list[Candidate] = []
    leftovers: list[Candidate] = []
    for i, leaf in enumerate(root.leaves):
        share = base + (1 if i < extra else 0)
        in_leaf = [c for c in ranked if c.category_key == leaf.key]
        taken.extend(in_leaf[:share])
        leftovers.extend(in_leaf[share:])
    leftovers.sort(key=lambda c: (c.rank, c.listing.item_id))
    taken.extend(leftovers[: quota - len(taken)])
    return taken


def select(
    records: Iterable[abo.Record],
    categories: Categories,
    glossary: Glossary,
    index: Mapping[str, ImageMeta],
    url_base: str,
) -> SelectionResult:
    version = categories.selection.version
    rejections: Counter[str] = Counter()

    # 1. One record per item_id among its eligible, mapped records.
    best: dict[str, tuple[tuple[int, str], Listing, Placement]] = {}
    for record in records:
        # The mapping is checked first: it is cheap and rejects most of ABO (phone cases, unmapped
        # types).
        product_type = abo.product_type(record)
        placement = place(product_type, categories) if product_type is not None else None
        if isinstance(placement, str):
            rejections[placement] += 1
            continue
        listing = check_listing(record, index, url_base)
        if isinstance(listing, str):
            rejections[listing] += 1
            continue
        if placement is None:  # unreachable: check_listing rejects records without a product type
            continue
        if name_excluded(listing.name, categories.excluded_name_terms(placement.category_key)):
            rejections[EXCLUDED_NAME] += 1
            continue
        key = _winner_key(version, record)
        current = best.get(listing.item_id)
        if current is None or key < current[0]:
            best[listing.item_id] = (key, listing, placement)

    candidates = [
        Candidate(
            listing,
            placement.root,
            placement.category_key,
            item_rank(version, placement.root, item),
        )
        for item, (_, listing, placement) in best.items()
    ]

    # 2. SKU collisions after normalization: the smaller item rank wins.
    by_sku: dict[str, list[Candidate]] = defaultdict(list)
    for candidate in candidates:
        by_sku[candidate.listing.sku].append(candidate)
    sku_collisions: list[str] = []
    unique: list[Candidate] = []
    for sku in sorted(by_sku):
        group = sorted(by_sku[sku], key=lambda c: (c.rank, c.listing.item_id))
        unique.append(group[0])
        sku_collisions.extend(
            f"SKU {sku}: item {loser.listing.item_id} dropped for {group[0].listing.item_id}"
            for loser in group[1:]
        )

    # 3. Per root: rank, cap variants, allocate the quota.
    quota = categories.selection.quota
    items: list[Candidate] = []
    per_root: dict[str, int] = {}
    per_leaf: dict[str, int] = {}
    warnings: list[str] = []
    shortfalls: list[str] = []
    variant_drops = 0
    for root in categories.roots:
        ranked = sorted(
            (c for c in unique if c.root == root.key), key=lambda c: (c.rank, c.listing.item_id)
        )
        per_key: Counter[str] = Counter()
        kept: list[Candidate] = []
        for candidate in ranked:
            key = variant_key(candidate.listing.name, candidate.listing.color_words, glossary)
            if per_key[key] >= VARIANTS_PER_KEY:
                variant_drops += 1
                continue
            per_key[key] += 1
            kept.append(candidate)
        chosen = _allocate(root, kept, quota)
        per_root[root.key] = len(chosen)
        for leaf in root.leaves:
            per_leaf[leaf.key] = sum(1 for c in chosen if c.category_key == leaf.key)
        if len(chosen) < categories.selection.min_per_root:
            shortfalls.append(
                f"{root.key}: {len(chosen)} eligible, minimum {categories.selection.min_per_root} "
                f"(short by {categories.selection.min_per_root - len(chosen)})"
            )
        elif len(chosen) < quota:
            warnings.append(f"{root.key}: {len(chosen)} of {quota} products (below quota)")
        items.extend(chosen)
    if shortfalls:
        raise SelectionError("roots below the hard minimum: " + "; ".join(shortfalls))

    items.sort(key=lambda c: c.listing.sku)
    return SelectionResult(
        items=items,
        per_root=per_root,
        per_leaf=per_leaf,
        warnings=warnings,
        rejections=dict(sorted(rejections.items())),
        sku_collisions=sku_collisions,
        variant_drops=variant_drops,
    )
