from __future__ import annotations

import random
from pathlib import Path
from typing import Any

import pytest
from abo_fixtures import make_record, tagged
from pipeline_fixtures import make_workspace
from test_select import categories, index_for

from anc_data import cli, profile
from anc_data.config import parse_glossary

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com/images/small/"
GLOSSARY = parse_glossary({"colors": {"Black": "Siyah"}})


def tr_records() -> list[dict[str, Any]]:
    same = make_record("B0SAME0001", product_type="SHOES", name="Leather walking shoe")
    same["item_name"] += tagged("tr_TR", "Deri yürüyüş ayakkabısı")
    same["bullet_point"] += tagged(
        "tr_TR", "Masif ahşap çerçeve", "Kolay montaj", "Bir yetişkin oturur"
    )

    cross_tr = make_record(
        "B0CROSS001", product_type="SHOES", name="Ignored", domain="amazon.com.tr"
    )
    cross_tr["item_name"] = tagged("tr_TR", "Spor ayakkabı")
    cross_en = make_record("B0CROSS001", product_type="SHOES", name="Running sneaker for men")

    identical = make_record("B0IDENT001", product_type="SHOES", name="AmazonBasics Gaming Headset")
    identical["item_name"] += tagged("tr_TR", "AmazonBasics Gaming Headset")

    tr_only = make_record(
        "B0TRONLY01", product_type="SHOES", name="Ignored", domain="amazon.com.tr"
    )
    tr_only["item_name"] = tagged("tr_TR", "Yalnızca Türkçe ad")
    return [same, cross_tr, cross_en, identical, tr_only]


def build(records: list[dict[str, Any]]) -> profile.Profile:
    return profile.build_profile(
        records, categories(quota=4, min_per_root=1), GLOSSARY, index_for(records), BASE
    )


def test_tr_pairing_shapes() -> None:
    result = build(tr_records())
    assert result.tr_records == 4
    assert result.tr_same_record == 2  # B0SAME0001 and B0IDENT001
    assert result.tr_cross_record_items == 1
    assert result.tr_without_english == 1
    assert result.name_pairs_same_record == 1
    assert result.name_pairs_cross_record == 1
    assert result.name_pairs_identical == 1
    assert result.name_pairs == 2
    assert result.tr_bullet_records == 1
    assert result.tr_bullet_aligned_records == 1


def test_cross_record_pairing_is_independent_of_record_order() -> None:
    records = tr_records()
    expected = build(records)
    shuffled = list(records)
    random.Random(3).shuffle(shuffled)
    result = build(shuffled)
    assert (
        result.name_pairs_same_record,
        result.name_pairs_cross_record,
        result.tr_cross_record_items,
    ) == (
        expected.name_pairs_same_record,
        expected.name_pairs_cross_record,
        expected.tr_cross_record_items,
    )


def test_type_counts_and_roots() -> None:
    records = [
        *tr_records(),
        make_record(
            "B0CASE0001", product_type="CELLULAR_PHONE_CASE", name="Phone case for a phone"
        ),
        make_record("B0LAMP0001", product_type="LAMP", name="Desk lamp with a long arm"),
    ]
    result = build(records)
    assert result.types["LAMP"].records == 1
    assert result.types["LAMP"].eligible_items == {"B0LAMP0001"}  # eligible, although not mapped
    assert result.types["CELLULAR_PHONE_CASE"].eligible_items == set()
    assert result.rejections["excluded_type"] == 1
    assert result.roots == {"furniture": 0, "shoes": 3}  # SAME, CROSS (its English record), IDENT


def test_render_is_deterministic_and_reports_the_shape() -> None:
    cats = categories(quota=4, min_per_root=1)
    text = profile.render(build(tr_records()), cats)
    assert text == profile.render(build(list(reversed(tr_records()))), cats)
    assert "Pairing shape: **same-record**" in text
    assert "| **EN/TR name pairs available** | **2** |" in text
    assert "BELOW the minimum of 100" in text


def test_profile_command_writes_the_report(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    workspace = make_workspace(tmp_path / "ws")
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    out = tmp_path / "abo-profile.md"
    assert cli.main(["--config-dir", str(workspace.config_dir), "profile", "--out", str(out)]) == 0
    text = out.read_bytes().decode("utf-8")
    assert text.startswith("# ABO profile\n")
    assert "| `furniture/chairs` | Chairs | CHAIR |" in text
