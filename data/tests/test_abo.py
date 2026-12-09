from __future__ import annotations

from pathlib import Path

import pytest
from abo_fixtures import make_record, tagged, write_listings

from anc_data import abo, config


def test_english_tag_preference() -> None:
    record = {
        "item_name": [
            *tagged("de_DE", "Stuhl"),
            *tagged("en_IN", "Chair IN"),
            *tagged("en_GB", "Chair GB"),
            *tagged("en_US", "Chair US"),
        ]
    }
    assert abo.english_value(record, "item_name") == "Chair US"
    record["item_name"] = record["item_name"][:3]
    assert abo.english_value(record, "item_name") == "Chair GB"
    record["item_name"] = record["item_name"][:2]
    assert abo.english_value(record, "item_name") == "Chair IN"
    record["item_name"] = [*tagged("en_SG", "SG"), *tagged("en_AU", "AU")]
    assert abo.english_value(record, "item_name") == "AU"  # other en_* in tag order
    record["item_name"] = tagged("de_DE", "Stuhl")
    assert abo.english_value(record, "item_name") is None


def test_tr_values_are_kept_separately() -> None:
    record = {"item_name": [*tagged("en_US", "Chair"), *tagged("tr_TR", "Sandalye")]}
    assert abo.english_value(record, "item_name") == "Chair"
    assert abo.tr_values(record, "item_name") == ["Sandalye"]


def test_multi_valued_fields_keep_record_order_within_the_chosen_tag() -> None:
    record = {
        "bullet_point": [
            *tagged("en_GB", "g1"),
            *tagged("en_US", "u1", "u2"),
            *tagged("tr_TR", "t1"),
        ]
    }
    assert abo.english_values(record, "bullet_point") == ["u1", "u2"]


def test_missing_and_malformed_fields() -> None:
    record: dict[str, object] = {
        "item_id": "X1",
        "bullet_point": "not a list",
        "product_type": [{"value": ""}],
    }
    assert abo.english_values(record, "item_name") == []
    assert abo.english_values(record, "bullet_point") == []
    assert abo.product_type(record) is None
    assert abo.image_ids(record) == (None, [])
    assert abo.domain(record) == ""
    assert abo.item_id({"item_id": 5}) is None


def test_gz_streaming(tmp_path: Path) -> None:
    path = tmp_path / "listings_0.json.gz"
    write_listings(path, [make_record("A1"), make_record("A2", name="Şık Sandalye İçin")])
    out = list(abo.iter_records([path]))
    assert [r.record["item_id"] for r in out] == ["A1", "A2"]
    assert [(r.file, r.line) for r in out] == [("listings_0.json.gz", 1), ("listings_0.json.gz", 2)]
    assert abo.english_value(out[1].record, "item_name") == "Şık Sandalye İçin"


def test_malformed_line_names_file_and_line(tmp_path: Path) -> None:
    path = tmp_path / "listings_3.json.gz"
    write_listings(path, ['{"item_id": "A1"}', '{"item_id": "A2"', '{"item_id": "A3"}'])
    with pytest.raises(abo.AboFormatError, match=r"listings_3\.json\.gz:2"):
        list(abo.iter_records([path]))


def test_non_object_line_is_an_error(tmp_path: Path) -> None:
    path = tmp_path / "listings_4.json.gz"
    write_listings(path, ["[1, 2]"])
    with pytest.raises(abo.AboFormatError, match=r"listings_4\.json\.gz:1: expected a JSON object"):
        list(abo.iter_records([path]))


def test_files_are_read_in_sources_yaml_order(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    sha_b = write_listings(cache / "abo" / "listings_b.json.gz", [make_record("B1")])
    sha_a = write_listings(cache / "abo" / "listings_a.json.gz", [make_record("A1")])
    sha_i = "0" * 64
    (tmp_path / "sources.yaml").write_bytes(
        (
            "abo:\n"
            "  image_url_base: https://example.org/small/\n"
            "  listings:\n"
            f"    - {{name: listings_b.json.gz, url: https://example.org/b, sha256: '{sha_b}'}}\n"
            f"    - {{name: listings_a.json.gz, url: https://example.org/a, sha256: '{sha_a}'}}\n"
            f"  images: {{name: images.csv.gz, url: https://example.org/i, sha256: '{sha_i}'}}\n"
        ).encode()
    )
    sources = config.load_sources(tmp_path / "sources.yaml")
    ids = [r.record["item_id"] for r in abo.iter_records(sources.listing_paths(cache))]
    assert ids == ["B1", "A1"]  # sources.yaml order, although "a" sorts first in the directory
