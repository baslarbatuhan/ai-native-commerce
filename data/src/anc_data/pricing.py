"""Deterministic synthetic TRY prices and stock (plan 1.2, "Prices and stock").

Everything is ``decimal`` inside an explicit context: ``Decimal.ln()``/``exp()`` are correctly
rounded and so platform independent, while float ``math.log``/``exp`` depend on the C library
(Windows and Linux differ).
"""

from __future__ import annotations

import hashlib
from decimal import ROUND_CEILING, ROUND_HALF_EVEN, Context, Decimal, localcontext

CURRENCY = "TRY"
PRECISION = 28
_TEN_CENTS = Decimal("0.10")
_CENTS = Decimal("0.01")
_TWO_64 = Decimal(2**64)

OUT_OF_STOCK_BELOW = 13  # first hash byte < 13 -> stock 0 (13/256 ~ 5.1%)
MAX_STOCK = 120


def _context() -> Context:
    """A fresh context, independent of the caller's (no inherited rounding mode or traps)."""
    return Context(prec=PRECISION, rounding=ROUND_HALF_EVEN)


def fraction_for_sku(sku: str) -> Decimal:
    """u in [0, 1): the first 8 bytes of sha256("anc-price-v1:" + sku), big-endian, over 2**64."""
    digest = hashlib.sha256(b"anc-price-v1:" + sku.encode("ascii")).digest()
    with localcontext(_context()):
        return Decimal(int.from_bytes(digest[:8], "big")) / _TWO_64


def _step(x: Decimal) -> Decimal:
    if x < 1000:
        return Decimal(10)
    if x < 10000:
        return Decimal(50)
    return Decimal(100)


def price_for_fraction(u: Decimal, lo: Decimal, hi: Decimal) -> Decimal:
    """Log-uniform price in [lo, hi], rounded up to the step ladder, ending in 9.90, clamped.

    ``x = exp(ln(lo) + u * (ln(hi) - ln(lo)))``; step 10 below 1,000, 50 below 10,000, then 100;
    round up to a step, subtract 0.10, clamp. The result has exactly two decimals.
    """
    with localcontext(_context()):
        ln_lo = lo.ln()
        x = (ln_lo + u * (hi.ln() - ln_lo)).exp()
        step = _step(x)
        rounded_up = (x / step).to_integral_value(rounding=ROUND_CEILING) * step
        price = rounded_up - _TEN_CENTS
        price = min(
            max(price, lo), hi
        )  # the lower clamp is defensive: rounding up never goes below lo
        return price.quantize(_CENTS)


def price_for_sku(sku: str, lo: Decimal, hi: Decimal) -> Decimal:
    return price_for_fraction(fraction_for_sku(sku), lo, hi)


def format_amount(amount: Decimal) -> str:
    """Plain fixed-point string (``1299.90``); never locale formatting."""
    return format(amount, "f")


def stock_for_sku(sku: str) -> int:
    digest = hashlib.sha256(b"anc-stock-v1:" + sku.encode("ascii")).digest()
    if digest[0] < OUT_OF_STOCK_BELOW:
        return 0
    return 1 + int.from_bytes(digest[1:3], "big") % MAX_STOCK
