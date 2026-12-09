"""ABO profile: counts per product type, language and ``tr_TR`` pairing shape.

Written to ``data/eval/abo-profile.md``.

The profile is what ``config/categories.yaml`` is finalized from (plan 1.2 T3) and tells T4 which
``tr_TR`` pairing shape the MT eval must use. The report is deterministic (sorted, no timestamps)
and written as UTF-8 bytes with LF line endings.

EN/TR name pairing (reuse it for T4's eval pairing so both count the same pairs), per ``item_id``:

- the TR name comes from one record: records whose own English name exists (same-record shape)
  first, then the smallest ``pair_rank`` =
  ``sha256("anc-mt-pair-v1:" + item_id + "|" + sha256(canonical record))``;
- same-record shape: the English name of that same record; cross-record shape: the item's best
  English name from another record, by tag preference (en_US, en_GB, other en_*), then
  ``pair_rank``;
- identical EN/TR names are untranslated references: counted, not paired.

No choice depends on input order (tested with reversed input).
"""

from __future__ import annotations

import hashlib
from collections import Counter, defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace

from anc_data import abo, clean, select
from anc_data.config import Categories, Glossary
from anc_data.images import ImageMeta

TOP_TYPES = 60
MIN_EVAL_NAME_PAIRS = 100


@dataclass
class TypeStats:
    records: int = 0
    english_records: int = 0
    eligible_items: set[str] = field(default_factory=set)
    variant_keys: dict[str, str] = field(default_factory=dict)  # item -> variant key


@dataclass
class Profile:
    records: int
    items: int
    multi_record_items: int
    domains: list[tuple[str, int]]
    name_tags: list[tuple[str, int]]
    rejections: dict[str, int]
    types: dict[str, TypeStats]
    tr_records: int
    tr_same_record: int
    tr_cross_record_items: int
    tr_without_english: int
    tr_bullet_records: int
    tr_bullet_aligned_records: int
    name_pairs_same_record: int
    name_pairs_cross_record: int
    name_pairs_identical: int
    roots: dict[str, int]
    leaves: dict[str, int]

    @property
    def name_pairs(self) -> int:
        return self.name_pairs_same_record + self.name_pairs_cross_record


PAIR_VERSION = "anc-mt-pair-v1"


def pair_rank(record: abo.Record) -> str:
    """Tie-break of the EN/TR name pairing (module docstring); independent of input order."""
    item = abo.item_id(record) or ""
    canonical = hashlib.sha256(select.canonical(record).encode("utf-8")).hexdigest()
    return hashlib.sha256(f"{PAIR_VERSION}:{item}|{canonical}".encode()).hexdigest()


def _variant_capped(stats: TypeStats, product_type: str) -> int:
    per_key: Counter[str] = Counter()
    kept = 0
    ranked = sorted(
        stats.variant_keys,
        key=lambda i: hashlib.sha256(f"profile:{product_type}:{i}".encode()).hexdigest(),
    )
    for item in ranked:
        key = stats.variant_keys[item]
        if per_key[key] < select.VARIANTS_PER_KEY:
            per_key[key] += 1
            kept += 1
    return kept


def build_profile(
    records: Iterable[abo.Record],
    categories: Categories,
    glossary: Glossary,
    index: Mapping[str, ImageMeta],
    url_base: str,
) -> Profile:
    excluded = categories.selection.excluded_product_types
    record_count = 0
    item_records: Counter[str] = Counter()
    domains: Counter[str] = Counter()
    name_tags: Counter[str] = Counter()
    rejections: Counter[str] = Counter()
    types: dict[str, TypeStats] = defaultdict(TypeStats)
    # item -> (key, English name): best English name of the item, by tag preference then pair rank.
    english_best: dict[str, tuple[tuple[int, str, str], str]] = {}
    # item -> (key, TR name, English name of the same record or None).
    tr_best: dict[str, tuple[tuple[int, str], str, str | None]] = {}
    tr_records = tr_same = tr_bullets = tr_bullets_aligned = 0
    eligible_records: list[abo.Record] = []

    for record in records:
        record_count += 1
        item = abo.item_id(record) or ""
        item_records[item] += 1
        domains[abo.domain(record)] += 1
        for entry in (
            record.get("item_name", []) if isinstance(record.get("item_name"), list) else []
        ):
            if isinstance(entry, dict) and isinstance(entry.get("language_tag"), str):
                name_tags[entry["language_tag"]] += 1

        en_tag = abo.english_tag(record, "item_name")
        en_name = clean.clean_text(abo.english_value(record, "item_name"))
        tr_name = next(
            (t for v in abo.tr_values(record, "item_name") if (t := clean.clean_text(v))), None
        )
        rank = pair_rank(record) if en_name is not None or tr_name is not None else ""
        tag_rank = abo.english_rank(en_tag) if en_tag is not None else None
        if en_name is not None and tag_rank is not None:
            en_key = (*tag_rank, rank)
            if item not in english_best or en_key < english_best[item][0]:
                english_best[item] = (en_key, en_name)
        if tr_name is not None:
            tr_records += 1
            tr_same += en_name is not None
            tr_key = (0 if en_name is not None else 1, rank)
            if item not in tr_best or tr_key < tr_best[item][0]:
                tr_best[item] = (tr_key, tr_name, en_name)
            tr_b = abo.tr_values(record, "bullet_point")
            en_b = abo.english_values(record, "bullet_point")
            if tr_b and en_b:
                tr_bullets += 1
                tr_bullets_aligned += len(tr_b) == len(en_b)

        product_type = abo.product_type(record) or "(none)"
        stats = types[product_type]
        stats.records += 1
        stats.english_records += en_name is not None
        if product_type in excluded:
            rejections[select.EXCLUDED_TYPE] += 1
            continue
        listing = select.check_listing(record, index, url_base)
        if isinstance(listing, str):
            rejections[listing] += 1
            continue
        stats.eligible_items.add(listing.item_id)
        stats.variant_keys[listing.item_id] = select.variant_key(
            listing.name, listing.color_words, glossary
        )
        if product_type in categories.placements:
            eligible_records.append(record)

    # Pairing shape: the TR name's record also has an English name (same record), or only another
    # record of the
    # item does (cross record). Identical EN/TR names are untranslated references and are counted,
    # not paired.
    pairs_same = pairs_cross = identical = cross_items = without_english = 0
    for item in sorted(tr_best):
        _, tr_name, same_record_en = tr_best[item]
        same = same_record_en is not None
        en = same_record_en if same else english_best.get(item, (None, None))[1]
        if en is None:
            without_english += 1
            continue
        if not same:
            cross_items += 1
        if en == tr_name:
            identical += 1
        elif same:
            pairs_same += 1
        else:
            pairs_cross += 1

    # Per root/leaf: the real selection logic (dedupe, SKU collisions, variant cap) without the
    # quota.
    uncapped = replace(
        categories, selection=replace(categories.selection, quota=10**9, min_per_root=0)
    )
    result = select.select(eligible_records, uncapped, glossary, index, url_base)

    return Profile(
        records=record_count,
        items=len(item_records),
        multi_record_items=sum(1 for n in item_records.values() if n > 1),
        domains=sorted(domains.items(), key=lambda kv: (-kv[1], kv[0])),
        name_tags=sorted(name_tags.items(), key=lambda kv: (-kv[1], kv[0])),
        rejections=dict(sorted(rejections.items())),
        types=dict(types),
        tr_records=tr_records,
        tr_same_record=tr_same,
        tr_cross_record_items=cross_items,
        tr_without_english=without_english,
        tr_bullet_records=tr_bullets,
        tr_bullet_aligned_records=tr_bullets_aligned,
        name_pairs_same_record=pairs_same,
        name_pairs_cross_record=pairs_cross,
        name_pairs_identical=identical,
        roots=result.per_root,
        leaves=result.per_leaf,
    )


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    def numeric(column: int) -> bool:
        values = [row[column].strip("*") for row in rows if row[column]]
        return bool(values) and all(v.isdigit() for v in values)

    out = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---:" if numeric(i) else "---" for i in range(len(header))) + "|",
    ]
    out.extend("| " + " | ".join(row) + " |" for row in rows)
    return out


def render(profile: Profile, categories: Categories) -> str:
    quota = categories.selection.quota
    minimum = categories.selection.min_per_root
    lines = [
        "# ABO profile",
        "",
        "Generated by `python -m anc_data profile` from the ABO listings pinned in "
        "`data/config/sources.yaml`",
        "(Amazon Berkeley Objects, CC BY 4.0). Do not edit by hand.",
        "",
        "## Totals",
        "",
        *_table(
            ["Measure", "Count"],
            [
                ["records", str(profile.records)],
                ["unique item ids", str(profile.items)],
                ["items with more than one record", str(profile.multi_record_items)],
            ],
        ),
        "",
        "Rejections (records; a record is counted once, for the first rule it fails):",
        "",
        *_table(["Reason", "Records"], [[k, str(v)] for k, v in profile.rejections.items()]),
        "",
        "## Selection per root (configured categories)",
        "",
        f"Eligible items after record dedupe, SKU collisions and the variant cap (2 per key), "
        f"before the quota of "
        f"{quota} (hard minimum {minimum}).",
        "",
    ]
    root_rows = []
    for root in categories.roots:
        n = profile.roots.get(root.key, 0)
        status = "ok" if n >= quota else ("warn" if n >= minimum else "FAIL")
        root_rows.append(
            [f"`{root.key}`", root.name.en, ", ".join(root.product_types), str(n), status]
        )
        for leaf in root.leaves:
            root_rows.append(
                [
                    f"`{leaf.key}`",
                    leaf.name.en,
                    ", ".join(leaf.product_types),
                    str(profile.leaves.get(leaf.key, 0)),
                    "",
                ]
            )
    lines += _table(["Key", "Name", "Product types", "Eligible", "Quota"], root_rows)

    shape = (
        "same-record" if profile.tr_same_record >= profile.tr_cross_record_items else "cross-record"
    )
    meets = "meets" if profile.name_pairs >= MIN_EVAL_NAME_PAIRS else "BELOW"
    ranked_types = sorted(
        profile.types.items(), key=lambda kv: (-len(kv[1].eligible_items), -kv[1].records, kv[0])
    )
    lines += [
        "",
        f"## Product types (top {TOP_TYPES} by eligible items)",
        "",
        "Eligible = unique items with at least one record passing every rule except the "
        "category mapping. "
        "After variants = the same with at most 2 items per variant key. "
        "Mapped = the category the type is placed in.",
        "",
        *_table(
            [
                "Product type",
                "Records",
                "With English name",
                "Eligible items",
                "After variants",
                "Mapped",
            ],
            [
                [
                    name,
                    str(stats.records),
                    str(stats.english_records),
                    str(len(stats.eligible_items)),
                    str(_variant_capped(stats, name)),
                    categories.placements[name].category_key
                    if name in categories.placements
                    else "",
                ]
                for name, stats in ranked_types[:TOP_TYPES]
            ],
        ),
        "",
        "## Native tr_TR listings (MT evaluation reference, ADR-0011)",
        "",
        *_table(
            ["Measure", "Count"],
            [
                ["records with a tr_TR name", str(profile.tr_records)],
                [
                    "... whose record also has an English name (same-record shape)",
                    str(profile.tr_same_record),
                ],
                [
                    "items whose English name is only in another record (cross-record shape)",
                    str(profile.tr_cross_record_items),
                ],
                [
                    "items with a tr_TR name and no English name anywhere",
                    str(profile.tr_without_english),
                ],
                ["EN/TR name pairs, same record", str(profile.name_pairs_same_record)],
                ["EN/TR name pairs, cross record", str(profile.name_pairs_cross_record)],
                [
                    "identical EN/TR names (untranslated reference, dropped)",
                    str(profile.name_pairs_identical),
                ],
                ["**EN/TR name pairs available**", f"**{profile.name_pairs}**"],
                ["records with tr_TR and English bullets", str(profile.tr_bullet_records)],
                [
                    "... with equal bullet counts (index-alignable)",
                    str(profile.tr_bullet_aligned_records),
                ],
            ],
        ),
        "",
        f"Pairing shape: **{shape}**"
        f" dominates. Name pairs available: {profile.name_pairs} "
        f"({meets} the minimum of {MIN_EVAL_NAME_PAIRS}; "
        "before the eval's truncation filter).",
        "",
        "## Domains",
        "",
        *_table(["Domain", "Records"], [[d or "(none)", str(n)] for d, n in profile.domains]),
        "",
        "## item_name language tags",
        "",
        *_table(["Tag", "Values"], [[t, str(n)] for t, n in profile.name_tags]),
        "",
    ]
    return "\n".join(lines)
