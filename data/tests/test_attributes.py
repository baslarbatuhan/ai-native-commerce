from __future__ import annotations

from abo_fixtures import tagged

from anc_data import attributes
from anc_data.config import parse_glossary

GLOSSARY = parse_glossary({"colors": {"Black": "Siyah", "Blue": "Mavi"}})


def test_key_mapping_and_key_regex() -> None:
    record = {
        "color": tagged("en_US", "Red"),
        "material": tagged("en_US", "Wood"),
        "fabric_type": tagged("en_US", "Cotton"),
        "finish_type": tagged("en_US", "Matte"),
        "item_shape": tagged("en_US", "Round"),
        "style": tagged("en_US", "Modern"),
        "pattern": tagged("en_US", "Striped"),
        "model_name": tagged("en_US", "ignored"),
    }
    out = attributes.extract(record)
    assert set(out) == {
        "color",
        "material",
        "fabric_type",
        "finish_type",
        "shape",
        "style",
        "pattern",
    }
    assert out["shape"] == ("Round",)
    for _, key in attributes.FIELD_KEYS:
        assert attributes.KEY.match(key)


def test_standardized_values_preferred_for_color() -> None:
    record = {
        "color": [
            {"language_tag": "en_US", "value": "Midnight Sky", "standardized_values": ["Blue"]}
        ]
    }
    assert attributes.extract(record) == {"color": ("Blue",)}
    record = {"color": [{"language_tag": "en_US", "value": "Midnight Sky"}]}
    assert attributes.extract(record) == {"color": ("Midnight Sky",)}


def test_only_english_entries_are_used() -> None:
    record = {"material": [*tagged("de_DE", "Holz"), *tagged("en_GB", "Wood")]}
    assert attributes.extract(record) == {"material": ("Wood",)}
    assert attributes.extract({"material": tagged("de_DE", "Holz")}) == {}


def test_join_and_dedupe() -> None:
    record = {"material": tagged("en_US", "Wood", "Metal", "wood", "  Metal ")}
    out = attributes.extract(record)
    assert out == {"material": ("Wood", "Metal")}
    assert attributes.english(out["material"]) == "Wood, Metal"


def test_values_over_80_characters_are_dropped() -> None:
    long_value = "x" * 81
    assert attributes.extract({"style": tagged("en_US", long_value)}) == {}
    assert attributes.extract({"style": tagged("en_US", "y" * 80)}) == {"style": ("y" * 80,)}
    # Joining stops before the joined value would exceed 80 characters.
    out = attributes.extract({"style": tagged("en_US", "a" * 40, "b" * 38, "c")})
    assert attributes.english(out["style"]) == "a" * 40 + ", " + "b" * 38


def test_glossary_hit_vs_mt() -> None:
    attrs = {"color": ("Black", "Teal"), "material": ("Black",)}
    # Black is a glossary hit for color only; Teal (color, no entry) and material "Black" need MT.
    assert attributes.mt_segments([attrs], GLOSSARY) == ["Black", "Teal"]
    out = attributes.localize(attrs, GLOSSARY, {"Teal": "Çamurcun", "Black": "MT-Siyah"})
    assert out == {
        "color": {"en": "Black, Teal", "tr": "Siyah, Çamurcun"},
        "material": {"en": "Black", "tr": "MT-Siyah"},
    }


def test_glossary_lookup_is_case_insensitive() -> None:
    out = attributes.localize({"color": ("black",)}, GLOSSARY, {})
    assert out == {"color": {"en": "black", "tr": "Siyah"}}


def test_mt_segments_unique_and_sorted_across_products() -> None:
    products = [{"material": ("Wood", "Metal")}, {"material": ("Metal",)}, {"style": ("Art Deco",)}]
    assert attributes.mt_segments(products, GLOSSARY) == ["Art Deco", "Metal", "Wood"]
