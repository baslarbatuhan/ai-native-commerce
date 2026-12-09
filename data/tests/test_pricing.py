from __future__ import annotations

import math
import re
from decimal import Decimal

import pytest

from anc_data import pricing

AMOUNT = re.compile(r"^(0|[1-9][0-9]{0,9})\.[0-9]{2}$")
LO = Decimal("799.90")
HI = Decimal("4999.90")


# Golden values: an algorithm change (hash input, ln/exp formula, step ladder, rounding direction)
# fails here,
# and CI running these on Linux proves the Windows results are platform independent.
@pytest.mark.parametrize(
    ("sku", "price", "stock"),
    [
        ("B07KXQ9RZ4", "1249.90", 84),
        ("B06X9STHNG", "1549.90", 30),
        ("B07P8ML82R", "1149.90", 31),
        ("B01MPWYHI6", "889.90", 93),
        ("ABC123", "2249.90", 21),
    ],
)
def test_golden_prices_and_stock(sku: str, price: str, stock: int) -> None:
    assert pricing.format_amount(pricing.price_for_sku(sku, LO, HI)) == price
    assert pricing.stock_for_sku(sku) == stock


def test_golden_fraction() -> None:
    assert pricing.fraction_for_sku("B07KXQ9RZ4") == Decimal("0.2391371376504899120434867454")


def test_lower_edge_is_exactly_lo_when_lo_plus_ten_cents_is_on_the_ladder() -> None:
    # 899.90 + 0.10 = 900 is a multiple of its step (10), so u = 0 gives lo itself.
    assert pricing.price_for_fraction(Decimal(0), Decimal("899.90"), Decimal("1019.90")) == Decimal(
        "899.90"
    )


def test_unaligned_lo_gives_the_next_ladder_point_above_it() -> None:
    assert pricing.price_for_fraction(Decimal(0), Decimal("904.90"), Decimal("1019.90")) == Decimal(
        "909.90"
    )


def test_upper_clamp() -> None:
    # Unclamped, x ~ 1019.9 is >= 1000 (step 50) and rounds up to 1050 -> 1049.90; the clamp gives
    # hi.
    largest_u = Decimal(2**64 - 1) / Decimal(2**64)
    assert pricing.price_for_fraction(largest_u, Decimal("899.90"), Decimal("1019.90")) == Decimal(
        "1019.90"
    )


@pytest.mark.parametrize(
    ("lo", "hi"),
    [("799.90", "4999.90"), ("1999.90", "34999.90"), ("79.90", "1499.90"), ("149.90", "5999.90")],
)
def test_range_format_and_type_over_many_skus(lo: str, hi: str) -> None:
    lo_d, hi_d = Decimal(lo), Decimal(hi)
    for i in range(1000):
        price = pricing.price_for_sku(f"SKU{i:05d}", lo_d, hi_d)
        assert type(price) is Decimal
        assert lo_d <= price <= hi_d
        text = pricing.format_amount(price)
        assert AMOUNT.match(text), text
        assert text.endswith("9.90"), text


def test_spread_covers_at_least_8_of_10_log_deciles() -> None:
    lo, hi = math.log(float(LO)), math.log(float(HI))
    deciles = set()
    for i in range(1000):
        price = float(pricing.price_for_sku(f"SPREAD{i}", LO, HI))
        deciles.add(min(9, int((math.log(price) - lo) / (hi - lo) * 10)))
    assert len(deciles) >= 8


def test_format_is_plain_fixed_point() -> None:
    assert pricing.format_amount(Decimal("1299.90")) == "1299.90"
    assert pricing.format_amount(Decimal("12999.90")) == "12999.90"  # no grouping, no exponent


def test_about_five_percent_out_of_stock() -> None:
    stocks = [pricing.stock_for_sku(f"STOCK{i}") for i in range(10_000)]
    zeros = sum(1 for s in stocks if s == 0) / len(stocks)
    assert 0.035 <= zeros <= 0.065
    assert all(0 <= s <= pricing.MAX_STOCK for s in stocks)
    assert max(stocks) > 100
