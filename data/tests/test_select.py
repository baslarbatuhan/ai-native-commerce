from __future__ import annotations

import random
from typing import Any

import pytest
from abo_fixtures import make_record, tagged

from anc_data import select
from anc_data.config import Categories, parse_categories, parse_glossary
from anc_data.images import ImageMeta

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com/images/small/"
GLOSSARY = parse_glossary({"colors": {"Black": "Siyah", "Blue": "Mavi", "Red": "Kırmızı"}})


def categories(quota: int = 4, min_per_root: int = 2) -> Categories:
    return parse_categories(
        {
            "selection": {
                "version": "anc-select-v1",
                "quota": quota,
                "min_per_root": min_per_root,
                "excluded_product_types": ["CELLULAR_PHONE_CASE"],
            },
            "validation": {"per_root": [1, 10], "total": [1, 20], "max_file_mb": 12},
            "roots": [
                {
                    "key": "furniture",
                    "name": {"en": "Furniture", "tr": "Mobilya"},
                    "price": {"min": "1999.90", "max": "34999.90"},
                    "product_types": ["CHAIR", "SOFA"],
                    "leaves": [
                        {
                            "key": "chairs",
                            "name": {"en": "Chairs", "tr": "Sandalyeler"},
                            "product_types": ["CHAIR"],
                        },
                        {
                            "key": "sofas",
                            "name": {"en": "Sofas", "tr": "Kanepeler"},
                            "product_types": ["SOFA"],
                        },
                    ],
                },
                {
                    "key": "shoes",
                    "name": {"en": "Shoes", "tr": "Ayakkabı"},
                    "price": {"min": "799.90", "max": "4999.90"},
                    "product_types": ["SHOES"],
                },
            ],
        }
    )


def index_for(records: list[dict[str, Any]]) -> dict[str, ImageMeta]:
    index: dict[str, ImageMeta] = {}
    for r in records:
        for image_id in [r.get("main_image_id"), *r.get("other_image_id", [])]:
            if isinstance(image_id, str) and not image_id.startswith("MISSING"):
                index[image_id] = ImageMeta(1000, 1000, f"{image_id[:2].lower()}/{image_id}.jpg")
    return index


def run(records: list[dict[str, Any]], cats: Categories | None = None) -> select.SelectionResult:
    return select.select(records, cats or categories(), GLOSSARY, index_for(records), BASE)


def check(record: dict[str, Any]) -> select.Listing | str:
    return select.check_listing(record, index_for([record]), BASE)


def word(i: int) -> str:
    """A distinct alphabetic token per index ("qaa", "qab", ...): fixture names are no variants."""
    return "q" + chr(ord("a") + i // 26) + chr(ord("a") + i % 26)


def shoes(n: int, prefix: str = "S") -> list[dict[str, Any]]:
    return [
        make_record(f"{prefix}{i:04d}", product_type="SHOES", name=f"Walking shoe model {word(i)}")
        for i in range(n)
    ]


# --- eligibility, one failing fixture per rule ----------------------------------------------------


def test_eligible_listing_is_cleaned() -> None:
    record = make_record(
        "B0TEST0001",
        name="Amazon Brand - Rivet  Modern Chair",
        bullets=("• Solid wood", "Easy to assemble", "Solid wood"),
        brand="  Rivet ",
    )
    listing = check(record)
    assert isinstance(listing, select.Listing)
    assert listing.name == "Rivet Modern Chair"
    assert listing.brand == "Rivet"
    assert listing.highlights == ("Solid wood", "Easy to assemble")
    assert listing.sku == "B0TEST0001"


def test_rule_item_id() -> None:
    record = make_record("X")
    del record["item_id"]
    assert check(record) == select.NO_ITEM_ID


def test_rule_sku() -> None:
    assert check(make_record("a-")) == select.BAD_SKU  # "A": too short
    assert check(make_record("X" * 41)) == select.BAD_SKU


def test_rule_product_type() -> None:
    record = make_record("B0TYPE0001")
    record["product_type"] = []
    assert check(record) == select.NO_PRODUCT_TYPE


def test_rule_english_name() -> None:
    assert (
        check(make_record("B0NAME0001", name="Stuhl aus Holz", name_tag="de_DE"))
        == select.NO_ENGLISH_NAME
    )
    assert (
        check(make_record("B0NAME0002", name="See www.example.com now")) == select.NO_ENGLISH_NAME
    )


def test_rule_name_length() -> None:
    assert check(make_record("B0LEN00001", name="Chair")) == select.NAME_LENGTH
    assert (
        check(make_record("B0LEN00002", name="word " * 51)) == select.NAME_LENGTH
    )  # 254 characters
    assert isinstance(check(make_record("B0LEN00003", name="word " * 50)), select.Listing)  # 249


def test_rule_image() -> None:
    assert check(make_record("B0IMG00001", main_image="MISSING1")) == select.NO_IMAGE
    record = make_record("B0IMG00002", main_image="MISSING2", other_images=("OK2",))
    assert isinstance(check(record), select.Listing)


def test_rule_text() -> None:
    assert check(make_record("B0TXT00001", bullets=("Only one bullet",))) == select.TOO_LITTLE_TEXT
    assert (
        check(make_record("B0TXT00002", bullets=("Same", "same"))) == select.TOO_LITTLE_TEXT
    )  # deduped
    with_description = make_record(
        "B0TXT00003",
        bullets=("Only one bullet",),
        description="<p>A description of the product.</p>",
    )
    assert isinstance(check(with_description), select.Listing)


def test_excluded_and_unmapped_types_are_never_selected() -> None:
    records = [
        *shoes(4),
        make_record(
            "B0CASE0001", product_type="CELLULAR_PHONE_CASE", name="Phone case for a phone model"
        ),
        make_record("B0LAMP0001", product_type="LAMP", name="Desk lamp with a long arm"),
    ]
    result = run(records, categories_shoes_only())
    skus = {c.listing.sku for c in result.items}
    assert "B0CASE0001" not in skus
    assert "B0LAMP0001" not in skus
    assert result.rejections[select.EXCLUDED_TYPE] == 1
    assert result.rejections[select.UNMAPPED_TYPE] == 1


def categories_shoes_only(quota: int = 4, min_per_root: int = 2) -> Categories:
    cats = categories(quota, min_per_root)
    return Categories(cats.selection, cats.validation, cats.roots[1:], cats.placements)


# --- SKU ------------------------------------------------------------------------------------------


def test_sku_normalization() -> None:
    assert select.normalize_sku("b07-kxq9_rz4") == "B07KXQ9RZ4"
    assert select.SKU.match(select.normalize_sku("abc"))
    assert not select.SKU.match(select.normalize_sku("ab"))
    assert select.SKU.match("X" * 40)
    assert not select.SKU.match("X" * 41)


def test_sku_collision_smaller_item_rank_wins() -> None:
    a = make_record("B0-COLL-01", product_type="SHOES", name="Walking shoe collision one")
    b = make_record("b0coll01", product_type="SHOES", name="Running shoe collision two")
    rank_a = select.item_rank("anc-select-v1", "shoes", "B0-COLL-01")
    rank_b = select.item_rank("anc-select-v1", "shoes", "b0coll01")
    expected = "B0-COLL-01" if rank_a < rank_b else "b0coll01"
    for records in ([a, b, *shoes(3)], [b, a, *shoes(3)]):
        result = run(records, categories_shoes_only())
        winners = [c.listing.item_id for c in result.items if c.listing.sku == "B0COLL01"]
        assert winners == [expected]
        assert len(result.sku_collisions) == 1


# --- duplicates -----------------------------------------------------------------------------------


def dup(domain: str, marker: str) -> dict[str, Any]:
    return make_record(
        "B0DUP00001", product_type="SHOES", name=f"Walking shoe duplicate {marker}", domain=domain
    )


def winner_name(records: list[dict[str, Any]]) -> str:
    result = run([*records, *shoes(3)], categories_shoes_only(quota=10))
    (item,) = [c for c in result.items if c.listing.item_id == "B0DUP00001"]
    return item.listing.name


def test_amazon_com_record_wins() -> None:
    records = [dup("amazon.in", f"in{i}") for i in range(6)] + [dup("amazon.com", "com")]
    assert winner_name(records) == "Walking shoe duplicate com"
    assert winner_name(list(reversed(records))) == "Walking shoe duplicate com"


def smallest_rank_name(records: list[dict[str, Any]]) -> str:
    best = min(records, key=lambda r: select.record_rank("anc-select-v1", r))
    return best["item_name"][0]["value"]


def test_several_amazon_com_records_smallest_record_rank_wins() -> None:
    coms = [dup("amazon.com", f"com{i}") for i in range(6)]
    records = [*coms, dup("amazon.in", "in")]
    expected = smallest_rank_name(coms)
    assert winner_name(records) == expected
    assert winner_name(list(reversed(records))) == expected


def test_no_amazon_com_record_smallest_record_rank_wins() -> None:
    records = [dup(d, d) for d in ("amazon.in", "amazon.de", "amazon.co.uk", "amazon.ca")]
    assert winner_name(records) == smallest_rank_name(records)


def test_two_records_of_one_item_on_one_domain_resolve_to_one_winner_under_shuffling() -> None:
    a = dup("amazon.com", "alpha")
    b = dup("amazon.com", "beta")
    assert select.record_rank("anc-select-v1", a) != select.record_rank("anc-select-v1", b)
    expected = smallest_rank_name([a, b])
    rng = random.Random(7)
    for _ in range(10):
        records = [a, b, dup("amazon.in", "in")]
        rng.shuffle(records)
        assert winner_name(records) == expected


def test_record_rank_hashes_the_canonical_record() -> None:
    a = make_record("B0RANK0001")
    reordered = dict(reversed(list(a.items())))
    assert select.record_rank("v", a) == select.record_rank("v", reordered)
    changed = make_record("B0RANK0001", brand="Other")
    assert select.record_rank("v", a) != select.record_rank("v", changed)


def test_ineligible_record_of_an_item_does_not_block_its_eligible_record() -> None:
    bad_com = dup("amazon.com", "com")
    bad_com["bullet_point"] = []
    good_in = dup("amazon.in", "in")
    assert winner_name([bad_com, good_in]) == "Walking shoe duplicate in"


# --- variants -------------------------------------------------------------------------------------


def test_variant_key() -> None:
    key = select.variant_key("Rivet Sneaker, Black, Size 9 UK", ("Black",), GLOSSARY)
    assert key == "rivet sneaker"
    assert (
        select.variant_key("Rivet Sneaker - Navy Sky 10.5 XL", ("Navy Sky",), GLOSSARY)
        == "rivet sneaker"
    )
    assert (
        select.variant_key("Rivet Sneaker Red", (), GLOSSARY) == "rivet sneaker"
    )  # glossary colour
    # Repeated and adjacent colour words are all removed; colours inside other words are not.
    assert select.variant_key("Red Red Rug, Black/Red", (), GLOSSARY) == "rug"
    assert select.variant_key("Redwood Bench", (), GLOSSARY) == "redwood bench"


def test_variant_cap_keeps_the_two_best_ranked() -> None:
    variants = [
        make_record(
            f"B0VAR{i:05d}",
            product_type="SHOES",
            name=f"Rivet Sneaker, {colour}, Size {i}",
            color=tagged("en_US", colour),
        )
        for i, colour in enumerate(["Black", "Blue", "Red", "Black", "Blue"])
    ]
    others = shoes(6)
    result = run([*variants, *others], categories_shoes_only(quota=10))
    kept = sorted(c.listing.item_id for c in result.items if c.listing.item_id.startswith("B0VAR"))
    ranked = sorted(
        (r["item_id"] for r in variants),
        key=lambda i: select.item_rank("anc-select-v1", "shoes", i),
    )
    assert kept == sorted(ranked[:2])
    assert result.variant_drops == 3


# --- quotas ---------------------------------------------------------------------------------------


def furniture(chairs: int, sofas: int) -> list[dict[str, Any]]:
    return [
        *[
            make_record(f"C{i:04d}", product_type="CHAIR", name=f"Dining chair model {word(i)}")
            for i in range(chairs)
        ],
        *[
            make_record(f"F{i:04d}", product_type="SOFA", name=f"Living room sofa model {word(i)}")
            for i in range(sofas)
        ],
    ]


def test_quota_split_evenly_over_leaves() -> None:
    result = run([*furniture(10, 10), *shoes(10)], categories(quota=6, min_per_root=2))
    assert result.per_root == {"furniture": 6, "shoes": 6}
    assert result.per_leaf == {"furniture/chairs": 3, "furniture/sofas": 3}
    assert result.warnings == []


def test_leaf_shortfall_goes_to_siblings_by_item_rank() -> None:
    records = [*furniture(10, 1), *shoes(10)]
    result = run(records, categories(quota=6, min_per_root=2))
    assert result.per_leaf == {"furniture/chairs": 5, "furniture/sofas": 1}
    chairs = sorted(
        (r["item_id"] for r in records if r["item_id"].startswith("C")),
        key=lambda i: select.item_rank("anc-select-v1", "furniture", i),
    )
    chosen = sorted(c.listing.item_id for c in result.items if c.category_key == "furniture/chairs")
    assert chosen == sorted(chairs[:5])


def test_below_hard_minimum_fails_with_the_shortfall_listed() -> None:
    with pytest.raises(
        select.SelectionError, match=r"furniture: 2 eligible, minimum 3 \(short by 1\)"
    ):
        run([*furniture(1, 1), *shoes(10)], categories(quota=5, min_per_root=3))


def test_between_minimum_and_quota_warns() -> None:
    result = run([*furniture(2, 2), *shoes(10)], categories(quota=5, min_per_root=3))
    assert result.per_root == {"furniture": 4, "shoes": 5}
    assert result.warnings == ["furniture: 4 of 5 products (below quota)"]


def test_shuffled_input_gives_the_same_selection() -> None:
    records = [
        *furniture(12, 9),
        *shoes(15),
        dup("amazon.com", "a"),
        dup("amazon.com", "b"),
        dup("amazon.in", "c"),
    ]
    expected = run(records, categories(quota=7, min_per_root=2))
    rng = random.Random(42)
    for _ in range(5):
        shuffled = list(records)
        rng.shuffle(shuffled)
        result = run(shuffled, categories(quota=7, min_per_root=2))
        assert [(c.listing.sku, c.listing.name, c.category_key) for c in result.items] == [
            (c.listing.sku, c.listing.name, c.category_key) for c in expected.items
        ]


def test_items_sorted_by_sku() -> None:
    result = run([*furniture(5, 5), *shoes(5)], categories(quota=4, min_per_root=2))
    skus = [c.listing.sku for c in result.items]
    assert skus == sorted(skus)
