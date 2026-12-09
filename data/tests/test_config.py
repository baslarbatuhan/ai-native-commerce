from __future__ import annotations

import copy
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from anc_data import config
from anc_data.config import ConfigError

BASE: dict[str, Any] = {
    "selection": {
        "version": "anc-select-v1",
        "quota": 10,
        "min_per_root": 8,
        "excluded_product_types": ["CELLULAR_PHONE_CASE"],
    },
    "validation": {"per_root": [8, 12], "total": [16, 24], "max_file_mb": 12},
    "roots": [
        {
            "key": "furniture",
            "name": {"en": "Furniture", "tr": "Mobilya"},
            "price": {"min": "1999.90", "max": "34999.90"},
            "product_types": ["CHAIR", "SOFA", "TABLE"],
            "leaves": [
                {
                    "key": "seating",
                    "name": {"en": "Seating", "tr": "Oturma"},
                    "product_types": ["CHAIR", "SOFA"],
                },
                {
                    "key": "tables",
                    "name": {"en": "Tables", "tr": "Masalar"},
                    "product_types": ["TABLE"],
                },
            ],
        },
        {
            "key": "shoes",
            "name": {"en": "Shoes", "tr": "Ayakkabı"},
            "price": {"min": "799.90", "max": "4999.90"},
            "product_types": ["SHOES", "BOOT"],
        },
    ],
}


def doc() -> dict[str, Any]:
    return copy.deepcopy(BASE)


def test_valid_config_and_placements() -> None:
    cats = config.parse_categories(doc())
    assert [r.key for r in cats.roots] == ["furniture", "shoes"]
    assert [r.position for r in cats.roots] == [0, 1]
    furniture = cats.root("furniture")
    assert [leaf.key for leaf in furniture.leaves] == ["furniture/seating", "furniture/tables"]
    assert [leaf.position for leaf in furniture.leaves] == [0, 1]
    assert furniture.price_min == Decimal("1999.90")
    assert cats.placements["SOFA"] == config.Placement("furniture", "furniture/seating")
    assert cats.placements["BOOT"] == config.Placement("shoes", "shoes")
    assert cats.selection.excluded_product_types == frozenset({"CELLULAR_PHONE_CASE"})


def test_product_type_mapped_to_two_roots_fails() -> None:
    d = doc()
    d["roots"][1]["product_types"].append("CHAIR")
    with pytest.raises(ConfigError, match="CHAIR is mapped to more than one root"):
        config.parse_categories(d)


def test_product_type_mapped_to_no_leaf_fails() -> None:
    d = doc()
    d["roots"][0]["product_types"].append("OTTOMAN")
    with pytest.raises(ConfigError, match="OTTOMAN is mapped to no leaf"):
        config.parse_categories(d)


def test_product_type_mapped_to_two_leaves_fails() -> None:
    d = doc()
    d["roots"][0]["leaves"][1]["product_types"].append("CHAIR")
    with pytest.raises(ConfigError, match="CHAIR is mapped to more than one leaf"):
        config.parse_categories(d)


def test_leaf_type_outside_its_root_fails() -> None:
    d = doc()
    d["roots"][0]["leaves"][1]["product_types"].append("LAMP")
    with pytest.raises(ConfigError, match="LAMP is not listed in root"):
        config.parse_categories(d)


def test_excluded_type_cannot_be_mapped() -> None:
    d = doc()
    d["roots"][1]["product_types"].append("CELLULAR_PHONE_CASE")
    with pytest.raises(ConfigError, match="excluded"):
        config.parse_categories(d)


def test_unquoted_price_bound_fails(tmp_path: Path) -> None:
    text = (
        "selection: {version: v, quota: 10, min_per_root: 8}\n"
        "validation: {per_root: [8, 12], total: [8, 12], max_file_mb: 12}\n"
        "roots:\n"
        "  - key: shoes\n"
        "    name: {en: Shoes, tr: Ayakkabı}\n"
        '    price: {min: 799.90, max: "4999.90"}\n'
        "    product_types: [SHOES]\n"
    )
    path = tmp_path / "categories.yaml"
    path.write_bytes(text.encode("utf-8"))
    with pytest.raises(ConfigError, match="quoted strings"):
        config.load_categories(path)


@pytest.mark.parametrize("bound", ["799.00", "799.95", "800", "799.9", "-799.90"])
def test_bound_not_ending_in_9_90_fails(bound: str) -> None:
    d = doc()
    d["roots"][1]["price"]["min"] = bound
    with pytest.raises(ConfigError):
        config.parse_categories(d)


@pytest.mark.parametrize(("lo", "hi"), [("4999.90", "4999.90"), ("4999.90", "799.90")])
def test_min_not_below_max_fails(lo: str, hi: str) -> None:
    d = doc()
    d["roots"][1]["price"] = {"min": lo, "max": hi}
    with pytest.raises(ConfigError, match="must be < max"):
        config.parse_categories(d)


def test_more_than_four_leaves_fails() -> None:
    d = doc()
    types = [f"T{i}" for i in range(5)]
    d["roots"][1]["product_types"] = types
    d["roots"][1]["leaves"] = [
        {"key": f"l{i}", "name": {"en": f"L{i}", "tr": f"L{i}"}, "product_types": [t]}
        for i, t in enumerate(types)
    ]
    with pytest.raises(ConfigError, match="at most 4 leaves"):
        config.parse_categories(d)


def test_sources_reject_non_https_and_bad_hashes(tmp_path: Path) -> None:
    good = "a" * 64
    path = tmp_path / "sources.yaml"

    def write(url: str, sha: str) -> None:
        path.write_bytes(
            (
                "abo:\n"
                f"  image_url_base: https://example.org/images/small/\n"
                f"  listings:\n    - {{name: listings_0.json.gz, url: '{url}', sha256: '{sha}'}}\n"
                f"  images: {{name: images.csv.gz, url: https://example.org/i.csv.gz, "
                f"sha256: '{good}'}}\n"
            ).encode()
        )

    write("https://example.org/l0.json.gz", good)
    sources = config.load_sources(path)
    assert sources.listing_paths(tmp_path) == [tmp_path / "abo" / "listings_0.json.gz"]
    write("http://example.org/l0.json.gz", good)
    with pytest.raises(ConfigError, match="only https"):
        config.load_sources(path)
    write("https://example.org/l0.json.gz", "A" * 64)
    with pytest.raises(ConfigError, match="sha256"):
        config.load_sources(path)


def test_glossary_is_case_insensitive_and_rejects_duplicates() -> None:
    glossary = config.parse_glossary({"colors": {"Black": "Siyah", "Off-white": "Kırık Beyaz"}})
    assert glossary.color("black") == "Siyah"
    assert glossary.color("OFF-WHITE") == "Kırık Beyaz"
    assert glossary.color("Navy") is None
    with pytest.raises(ConfigError, match="twice"):
        config.parse_glossary({"colors": {"Black": "Siyah", "black": "Kara"}})


def test_committed_config_loads() -> None:
    cfg = config.load_config(Path(__file__).resolve().parents[1] / "config")
    assert len(cfg.categories.roots) == 8
    assert cfg.categories.selection.quota == 250
    assert cfg.categories.selection.min_per_root == 200
    assert "CELLULAR_PHONE_CASE" in cfg.categories.selection.excluded_product_types
    assert len(cfg.sources.listings) == 16
    assert (
        cfg.sources.image_url_base
        == "https://amazon-berkeley-objects.s3.amazonaws.com/images/small/"
    )
