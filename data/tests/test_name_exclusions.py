"""Leaf-level name exclusions from ``categories.yaml`` (vacuum cleaners under KITCHEN)."""

from __future__ import annotations

import copy
import dataclasses
from pathlib import Path

import pytest
from abo_fixtures import make_record
from test_config import BASE
from test_select import categories, furniture, run, shoes

from anc_data import config, select
from anc_data.config import ConfigError


def test_name_excluded_matches_at_a_word_start() -> None:
    terms = ("vacuum cleaner", "vacuum dust bag")
    assert select.name_excluded("AmazonBasics Wet and Dry Vacuum Cleaner, 14L", terms)
    assert select.name_excluded("AmazonBasics M21 Vacuum Cleaner Bags for Miele", terms)
    assert select.name_excluded("AmazonBasics A11 Vacuum Dust Bags with Odour control", terms)
    assert not select.name_excluded("Solimo Vacuum Insulated Stainless Steel Travel Mug", terms)
    assert not select.name_excluded("AmazonBasics Vacuum Sealing System", terms)
    assert not select.name_excluded("Antivacuum cleaner gadget", terms)
    assert not select.name_excluded("Anything", ())


def test_leaf_terms_reject_listings_in_that_leaf_only() -> None:
    cats = categories(quota=20, min_per_root=2)
    root = cats.roots[0]
    chairs = dataclasses.replace(root.leaves[0], excluded_name_terms=("rocking chair",))
    root = dataclasses.replace(root, leaves=(chairs, root.leaves[1]))
    cats = dataclasses.replace(cats, roots=(root, *cats.roots[1:]))
    records = [
        *furniture(4, 4),
        make_record("B0ROCK0001", product_type="CHAIR", name="Oak Rocking Chair for the porch"),
        make_record("B0SOFAROCK", product_type="SOFA", name="Rocking Chair styled sofa set"),
        *shoes(5),
    ]
    result = run(records, cats)
    skus = {c.listing.sku for c in result.items}
    assert "B0ROCK0001" not in skus  # chairs leaf: excluded
    assert "B0SOFAROCK" in skus  # sofas leaf: no terms
    assert result.rejections[select.EXCLUDED_NAME] == 1


def test_config_parses_terms_casefolded_and_whitespace_collapsed() -> None:
    d = copy.deepcopy(BASE)
    d["roots"][0]["leaves"][0]["excluded_name_terms"] = ["Vacuum  Cleaner", "robot vacuum"]
    cats = config.parse_categories(d)
    assert cats.excluded_name_terms("furniture/seating") == ("vacuum cleaner", "robot vacuum")
    assert cats.excluded_name_terms("furniture/tables") == ()
    assert cats.excluded_name_terms("shoes") == ()


@pytest.mark.parametrize("terms", [["vacuum", "VACUUM"], [""], "vacuum", [3]])
def test_invalid_terms_fail(terms: object) -> None:
    d = copy.deepcopy(BASE)
    d["roots"][0]["leaves"][0]["excluded_name_terms"] = terms
    with pytest.raises(ConfigError):
        config.parse_categories(d)


def test_committed_kitchen_terms_keep_vacuum_insulated_drinkware_and_sealers() -> None:
    path = Path(__file__).resolve().parents[1] / "config" / "categories.yaml"
    terms = config.load_categories(path).excluded_name_terms("kitchen-dining/kitchen-tools")
    assert terms
    assert select.name_excluded("AmazonBasics Wet and Dry Vacuum Cleaner with Power Suction", terms)
    assert select.name_excluded(
        "AmazonBasics H11 Vacuum Dust Bags with Odour control for Hoover", terms
    )
    assert select.name_excluded("Eufy Robot Vacuum with Self-Charging", terms)
    assert not select.name_excluded("Solimo Vacuum Insulated Stainless Steel Travel Mug", terms)
    assert not select.name_excluded("AmazonBasics Vacuum Sealing System", terms)
