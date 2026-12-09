---
number: 6
title: Money representation - NUMERIC with ISO currency, decimal strings in the API
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [api, data]
---

# ADR-0006: Money representation - NUMERIC with ISO currency, decimal strings in the API

## Context

Increment 1.1 stores a price and currency per product. Later money flows through the cart and order (1.7) and
Stripe Checkout (1.8, which takes integer minor units). SPEC §9: "Prices in TRY/USD (display-only conversion,
fixed rate in config)". The storefront is TypeScript, where JSON numbers are IEEE doubles. The price-range filter
needs a single comparable currency.

## Options considered

### Option A: Integer minor units everywhere (`price_minor bigint`, `"amountMinor": 129990`)
- Pros: exact; matches Stripe; no decimal parsing.
- Cons: every consumer must know each currency's exponent; easy to show 100x prices; awkward in SQL and the admin.

### Option B: `NUMERIC(12,2)` + `char(3)` currency in the DB, `BigDecimal` value object, decimal **string** in JSON
- Pros: exact end to end; readable (`"1299.90"`); no float rounding in JS; SQL range filters are trivial.
- Cons: clients must parse strings to do arithmetic (they shouldn't do arithmetic anyway); Stripe needs a
  conversion at the adapter boundary.

### Option C: JSON number (`1299.9`)
- Cons: float precision issues in JS, and trailing zeros are lost. Rejected.

### Option D: JSR 354 (Moneta) in Java
- Pros: rich API. Cons: an extra dependency and Jackson 3 integration work for two currencies and no arithmetic
  beyond sums. Not needed now.

## Decision

We choose **Option B**.

- DB: `price_amount NUMERIC(12,2) NOT NULL CHECK (price_amount >= 0)`, `currency char(3) NOT NULL`.
- Java: a `Money(BigDecimal amount, Currency currency)` record. Its scale is the currency's default fraction
  digits (2 for TRY/USD), with `HALF_EVEN` rounding only where explicitly requested.
- API: `{"amount": "1299.90", "currency": "TRY"}`. The amount matches `^(0|[1-9][0-9]{0,9})\.[0-9]{2}$`.
  Query filters (`minPrice`, `maxPrice`) accept up to 2 decimals.
- **Single catalog currency:** every product is priced in the configured base currency
  (`anc.catalog.currency`, default **TRY**). The importer rejects other currencies, and price filters are in that
  currency. USD is display-only in the storefront at a fixed configured rate (SPEC §9). The `currency` field still
  appears on every `Money` so a future multi-currency catalog doesn't break the contract.
- Stripe (1.8): convert at the adapter with `amount.movePointRight(fractionDigits).longValueExact()`.

## Consequences

- Positive: exact, human-readable, filterable; no float bugs in the storefront.
- Negative / accepted trade-offs: string parsing in clients; a multi-currency catalog would need per-currency
  filters (out of scope).
- Follow-ups: 1.1 adds `Money` plus a Jackson (de)serializer and unit tests. 1.3 formats with `Intl.NumberFormat`.
  1.8 adds the minor-unit conversion.

## Revisit when

A product needs a price in a second currency, or a currency with a non-2 exponent enters scope.
