---
number: 11
title: Machine-translation evaluation against ABO's native tr_TR listings (report-only, with a smoke floor)
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [data, ai, eval]
---

# ADR-0011: Machine-translation evaluation against ABO's native tr_TR listings (report-only, with a smoke floor)

## Context

SPEC §2 / §8 (1.2): evaluate the local MT (ADR-0009) against ABO's ~2,172 native `tr_TR` listings and report
chrF/BLEU on a sample. ADR-0003 warns that the native Turkish **itself looks machine-translated and is sometimes
inconsistent**, so it is a noisy reference. The eval must be $0, CPU-only, reproducible, and must not block CI
(CI never runs the model).

## Options considered

### Option A: Reference-based metrics, report-only, with a smoke floor
- Pros: cheap (sacrebleu 2.6.0, Apache-2.0); standard, comparable to the model card's FLORES numbers; a floor
  still catches a broken pipeline (wrong tokenizer, untranslated output).
- Cons: a noisy reference caps and biases the scores; no absolute quality claim.
- Cost: $0, a few minutes of CPU.

### Option B: Reference-based metrics with a hard quality bar (e.g. chrF ≥ 55)
- Cons: with a machine-like, inconsistent reference, a bar measures the reference as much as our MT; failures
  would not be actionable.

### Option C: Neural metrics (COMET) or human evaluation at scale
- Cons: COMET needs torch plus a multi-GB checkpoint (against ADR-0009); human rating of hundreds of segments is
  not affordable for a 5–10 h/week owner.

## Decision

**Option A.**

- **Pairing:** a listing pair is an item with English text (`en_*`, preferring `en_US`) and native `tr_TR` text,
  either in the same record or across records joined by `item_id` (the T3 profile step reports which shape ABO
  uses; both are supported). Units: **names** (1:1) and **bullets** (aligned by index only when both sides have the
  same count). Descriptions are excluded (rare, HTML, unaligned). Both sides go through the seed's cleaning
  **without length caps**; a pair where either side would be truncated is dropped, never cut. Pairs whose TR side
  equals the EN side (untranslated references) are dropped and counted.
- **Sample:** seeded hash ranking (`sha256("anc-mt-eval-v1:" + item_id)`), up to 500 names and up to 1,500 bullets,
  independent of the catalog selection. The report shows the sample's product-type mix. **At least 100 name pairs**
  are required; below that the report says "insufficient pairs", `eval` exits non-zero without applying the floor,
  and the owner decides how to proceed.
- **Metrics** (sacrebleu, signatures printed): corpus BLEU (13a), chrF, chrF++ (`word_order=2`), each with a
  1,000-sample bootstrap 95% CI, per unit. Context rows: an **identity baseline** (EN copied as the "translation":
  brand names and numbers give it a non-zero floor) and the model card's FLORES-101 scores.
- **QA counters** from the seed run: segments flagged by length ratio, repetition loops, untranslated output or
  missing digits; brand preservation in names.
- **Smoke floor (the only gate, in `anc_data eval`, never in CI):** MT chrF on names must beat the identity
  baseline by **≥ 15 points**; otherwise `eval` exits non-zero and the seed is not committed.
- **Report:** `data/eval/mt/report.md` (generated, committed) + `metrics.json`, with the caveat about the
  reference, the signatures, and 30 side-by-side examples (EN / MT / native TR) for a human spot-check, chosen as
  the 30 best-ranked pairs by the `anc-mt-eval-v1` hash rank (never at random). It quotes ABO text, so its header
  carries the CC BY 4.0 attribution and links `data/seed/NOTICE.md`.
- **Deterministic output:** metrics are rounded to fixed decimals, the bootstrap keeps sacrebleu's default fixed
  seed (`SACREBLEU_SEED` is never set), and the report and `metrics.json` carry no timestamps or run facts, so a
  warm-cache rerun reproduces them byte for byte.

## Consequences

- Positive: an honest, reproducible quality signal at $0; the AI-engineering artifact for 1.2.
- Negative / accepted trade-offs: absolute scores are not comparable to clean test sets; no automatic quality gate.
- Follow-ups: 1.2 T4 runs it and commits the report; 1.5 reuses the report layout for the search eval.

## Revisit when

The owner's spot-check finds systematic errors the metrics missed, or Phase 5 introduces LLM post-editing (then
compare MT vs MT+post-edit on the same sample).

## Amendment (2026-12-10): the smoke floor is checked on bullets; names are report-only

Decided by the owner after the first full run (1.2 T4). The decision text above is kept as it was accepted.

**Measured** (500 name pairs, 1,500 bullet pairs, chrF with 1,000-sample bootstrap 95% CIs, `data/eval/mt/`):

| Unit | MT chrF | Identity baseline chrF | Difference |
|---|---:|---:|---:|
| Names | 40.18 (38.77–41.63) | 29.48 | +10.70 |
| Bullets | 54.52 (53.31–55.79) | 17.09 | +37.43 |

**Why names cannot gate:** ABO's native `tr_TR` names are often not translations of the English name of the
same item (a different variant, a much shorter or longer title, an "Amazon Markası –" prefix), and product names
are heavy with brands and model codes that both sides share, which inflates the identity baseline. Cleaner
references do not close the gap: without the "Amazon Marka" references and with a TR/EN length ratio of
0.67–1.5, MT still beats the identity baseline by only +11.8 on names. The MT output itself reads as a plausible
literal translation in the 30 side-by-side examples. Bullets are much closer to parallel text and separate a
working pipeline from a broken one clearly.

**New rule:** the smoke floor (MT chrF ≥ identity baseline + 15) is checked on **bullets**. Names stay in the
report with their scores and CIs but are **report-only** and never gate. The minimum of 100 name pairs (below
it: "insufficient pairs", non-zero exit, owner decides) is unchanged.
