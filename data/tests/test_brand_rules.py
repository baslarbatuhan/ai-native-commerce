"""Store-neutrality rules decided after the first real-data dry run (coordinator review of 1.2 T3):

- names starting with ``[Amazon Brand]`` lose the prefix like the ``Amazon Brand -/–/—`` forms;
- bullets that are only a brand tagline are dropped;
- ``<X> by Amazon(.com)`` brands become ``<X>``; Amazon Basics/AmazonBasics/Amazon Essentials stay.
"""

from __future__ import annotations

import pytest
from abo_fixtures import make_record
from test_select import check

from anc_data import clean, select


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("[Amazon Brand] SOLIMO 5 Blade Trimmer", "SOLIMO 5 Blade Trimmer"),
        ("[Amazon Brand]Presto! 200 Antibacterial Swabs", "Presto! 200 Antibacterial Swabs"),
        ("[ Amazon  Brand ] - Solimo Mug", "Solimo Mug"),
        ("[Amazon Brand] – Solimo Mug", "Solimo Mug"),
        ("[Amazon Brand] Amazon Brand - Solimo Mug", "Solimo Mug"),
        # Changed on purpose (QA review): the phrase is removed anywhere, not only as a prefix.
        ("Solimo [Amazon Brand] Mug", "Solimo Mug"),
    ],
)
def test_bracketed_amazon_brand_prefix(raw: str, expected: str) -> None:
    assert clean.clean_name(raw) == expected
    assert clean.clean_name(expected) == expected  # idempotent


@pytest.mark.parametrize(
    "tagline",
    [
        "An Amazon Brand",
        "an amazon brand.",
        "AMAZON BRAND!",
        "Amazon Brand",
        "by Amazon",
        "By Amazon.",
    ],
)
def test_brand_tagline_bullets_are_dropped(tagline: str) -> None:
    assert clean.is_brand_tagline(tagline)
    assert clean.clean_bullets(["Soft cotton", tagline, "Machine washable"]) == [
        "Soft cotton",
        "Machine washable",
    ]


@pytest.mark.parametrize(
    "bullet",
    [
        # "An Amazon Brand product made in Europe" moved to test_qa_review.py: since the final
        # re-review the phrase is removed from bullets too ("product made in Europe").
        "Sold by Amazon.com",
        "Designed by Amazon designers",
    ],
)
def test_bullets_that_only_mention_the_brand_are_kept(bullet: str) -> None:
    assert not clean.is_brand_tagline(bullet)
    assert clean.clean_bullets([bullet]) == [bullet]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Strathwood by Amazon.com", "Strathwood"),
        ("UMI. by Amazon", "UMI."),
        ("Pinzon by amazon", "Pinzon"),
        ("  Rivet  ", "Rivet"),
        ("by Amazon", "by Amazon"),  # X must be non-empty
        ("Amazon Basics", "Amazon Basics"),
        ("AmazonBasics", "AmazonBasics"),
        ("Amazon Essentials", "Amazon Essentials"),
        ("Made by Amazon Lovers", "Made by Amazon Lovers"),  # only a trailing "by Amazon(.com)"
    ],
)
def test_brand_normalization(raw: str, expected: str) -> None:
    assert clean.clean_brand(raw) == expected


def test_empty_brand_is_none() -> None:
    assert clean.clean_brand("   ") is None
    assert clean.clean_brand(None) is None


def test_listing_applies_all_three_rules() -> None:
    record = make_record(
        "B0BRAND001",
        name="[Amazon Brand] Strathwood Garden Chair",
        bullets=("Weatherproof frame", "An Amazon Brand", "Folds flat"),
        brand="Strathwood by Amazon.com",
    )
    listing = check(record)
    assert isinstance(listing, select.Listing)
    assert listing.name == "Strathwood Garden Chair"
    assert listing.brand == "Strathwood"
    assert listing.highlights == ("Weatherproof frame", "Folds flat")


def test_tagline_bullets_do_not_count_towards_the_two_bullet_rule() -> None:
    # The existing eligibility rule decides: one real bullet and no description is too little text.
    record = make_record("B0BRAND002", bullets=("Designed in Europe", "An Amazon Brand"))
    assert check(record) == select.TOO_LITTLE_TEXT
    with_description = make_record(
        "B0BRAND003",
        bullets=("An Amazon Brand",),
        description="<p>A real description of the product.</p>",
    )
    listing = check(with_description)
    assert isinstance(listing, select.Listing)
    assert listing.highlights == ()
