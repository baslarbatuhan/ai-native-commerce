from __future__ import annotations

import copy
from decimal import Decimal
from fractions import Fraction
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
    # ADR-0009: the official OPUS-MT zip, pinned; never part of the ABO inputs.
    assert cfg.sources.model is not None
    assert cfg.sources.model.file.url.startswith("https://object.pouta.csc.fi/Tatoeba-MT-models/")
    assert cfg.sources.model.file not in cfg.sources.all_files()
    # Plan 1.2 decoding and QA/retry settings.
    mt = cfg.mt
    assert (mt.compute_type, mt.intra_threads) == ("int8", 0)
    assert (mt.decoding.beam_size, mt.decoding.max_decoding_length) == (4, 256)
    assert mt.decoding.max_batch_size == 32
    assert (mt.retry.beam_size, mt.retry.no_repeat_ngram_size) == (5, 3)
    assert mt.retry.repetition_penalty == Fraction("1.2")
    assert (mt.qa.ratio_min, mt.qa.ratio_max) == (Fraction("0.6"), Fraction("2.0"))
    assert (mt.qa.min_chars, mt.qa.repeat_ngram, mt.qa.repeat_times) == (20, 3, 3)


MT_BASE: dict[str, Any] = {
    "runtime": {"compute_type": "int8", "intra_threads": 0, "chunk_size": 64},
    "decoding": {"beam_size": 4, "max_decoding_length": 256, "max_batch_size": 32},
    "retry": {"beam_size": 5, "repetition_penalty": "1.2", "no_repeat_ngram_size": 3},
    "qa": {
        "min_chars": 20,
        "length_ratio": ["0.6", "2.0"],
        "repeat_ngram": 3,
        "repeat_times": 3,
        "untranslated_min_words": 3,
    },
}


def test_mt_settings_parse_and_inherit_decoding_limits() -> None:
    mt = config.parse_mt(MT_BASE)
    assert mt.retry.max_decoding_length == 256 and mt.retry.max_batch_size == 32
    assert mt.fingerprint_json()["retry"]["repetitionPenalty"] == "1.2"
    assert "intra" not in str(mt.fingerprint_json()).casefold()


@pytest.mark.parametrize(
    ("path", "value", "message"),
    [
        (("runtime", "compute_type"), "float16", "not a CPU type"),
        (("decoding", "beam_size"), 0, "beam_size: expected an integer >= 1"),
        (("qa", "length_ratio"), ["2.0", "0.6"], "0 < min < max"),
        (("qa", "length_ratio"), ["0.6"], r"\[min, max\] pair"),
        (("retry", "repetition_penalty"), "-1", "non-negative decimal"),
        (("runtime", "chunk_size"), 0, "chunk_size: expected an integer >= 1"),
    ],
)
def test_mt_settings_reject_bad_values(path: tuple[str, str], value: Any, message: str) -> None:
    doc = copy.deepcopy(MT_BASE)
    doc[path[0]][path[1]] = value
    with pytest.raises(ConfigError, match=message):
        config.parse_mt(doc)


def test_model_source_is_optional_and_its_dir_a_plain_name(tmp_path: Path) -> None:
    sha = "a" * 64
    abo = (
        "abo:\n"
        "  image_url_base: https://example.org/images/small/\n"
        f"  listings:\n    - {{name: l0.json.gz, url: https://example.org/l0, sha256: '{sha}'}}\n"
        f"  images: {{name: images.csv.gz, url: https://example.org/i, sha256: '{sha}'}}\n"
    )
    path = tmp_path / "sources.yaml"
    path.write_bytes(abo.encode())
    assert config.load_sources(path).model is None
    model = (
        "models:\n  opus_mt:\n    dir: {dir}\n"
        "    file: {{name: m.zip, url: {url}, sha256: '{sha}'}}\n"
    )
    path.write_bytes((abo + model.format(dir="opus", url="https://e.org/m.zip", sha=sha)).encode())
    loaded = config.load_sources(path).model
    assert loaded is not None and loaded.model_dir(tmp_path) == tmp_path / "models" / "opus"
    path.write_bytes((abo + model.format(dir="../x", url="https://e.org/m.zip", sha=sha)).encode())
    with pytest.raises(ConfigError, match="not a plain name"):
        config.load_sources(path)
    path.write_bytes((abo + model.format(dir="opus", url="http://e.org/m.zip", sha=sha)).encode())
    with pytest.raises(ConfigError, match="only https"):
        config.load_sources(path)
