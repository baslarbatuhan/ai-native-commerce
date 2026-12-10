---
number: 9
title: Local EN→TR machine translation with CTranslate2 (int8) from the official OPUS-MT release
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [data, ai, i18n, cost]
---

# ADR-0009: Local EN→TR machine translation with CTranslate2 (int8) from the official OPUS-MT release

## Context

SPEC §2 and ADR-0003 call for Turkish product text produced by a **local open-source MT model**
(`Helsinki-NLP/opus-mt-tc-big-en-tr`, $0). No LLM calls in Phase 1. The job is about 2,000 products × (name +
≤5 bullets + description + attribute values), roughly 15k segments and 0.6M target tokens, on the owner's
native-Windows laptop (CPU only, limited disk/RAM) with Python 3.14.11 (ADR-0001). The run is rare (rebuilds only),
but it should finish in about an hour, not an afternoon. CI never translates (the output is committed, ADR-0010).

Verified 2026-12-09: the model exists, licence **CC BY 4.0**, Marian transformer-big, released 2022-02-25,
FLORES-101 devtest chrF 0.628 / BLEU 31.4. The HF repo ships `pytorch_model.bin` (470 MB) and `tf_model.h5`
(948 MB), **no safetensors**. The model card notes the `translation` pipeline is gone in transformers v5. The
original Marian release is `Tatoeba-MT-models/eng-tur/opusTCv20210807+bt_transformer-big_2022-02-25.zip`
(872,258,196 bytes) on `object.pouta.csc.fi`.

## Options considered

### Option A: transformers + PyTorch CPU, HF checkpoint
- Pros: the model card's own usage (`MarianMTModel` + `MarianTokenizer`); torch 2.15.0 has cp314 wheels.
- Cons: torch on Linux from PyPI is a 539 MB wheel plus CUDA packages unless the PyTorch CPU index is configured;
  Windows wheel 127 MB (~0.5 GB installed). CTranslate2's published CPU benchmark (OPUS-MT, 4 threads):
  Transformers 147 tok/s and 2.3 GB RAM vs CTranslate2 int8 696 tok/s and 0.5 GB, so roughly 3–5 h for our job.
  The `.bin` is a pickle (needs torch ≥ 2.6 safe loading).
- Cost: $0; ~470 MB model + ~0.5–1 GB torch.

### Option B: CTranslate2 int8, converted from the HF checkpoint (`ct2-transformers-converter`)
- Pros: fast int8 runtime; 470 MB download.
- Cons: conversion still needs torch + transformers on every machine that rebuilds (the same install cost as A, just
  temporary). Converter compatibility with transformers v5 not verified.
- Cost: $0; ~470 MB + temporary torch environment.

### Option C: CTranslate2 int8, converted from the official OPUS-MT Marian zip (`ct2-opus-mt-converter`)
- Pros: **no torch or transformers at all**. The converter reads `decoder.yml`, the `.npz` and the vocab YAMLs and
  only imports numpy + PyYAML. Runtime: `ctranslate2` 4.9.2 (2026-12-04) has cp314 wheels for win_amd64 (23 MB) and
  manylinux x86_64 (28 MB); `sentencepiece` 0.2.3 has cp314 wheels for both. Same weights as the HF repo (the HF repo
  is a conversion of this zip). int8 cuts weights ~4x (about 0.25 GB on disk, ~1 GB RAM at runtime, estimated).
- Cons: bigger one-off download (872 MB) and ~2 GB transient disk while converting (zip + extracted `.npz`), freed
  afterwards. int8 can cost a little quality (CTranslate2's OPUS-MT benchmark: BLEU 27.65 int8 vs 27.93 fp32); our
  eval (ADR-0011) measures it. CPU int8 output is not guaranteed bit-identical across CPUs, which is fine because
  the seed is committed and CI never translates.
- Cost: $0; 872 MB one-off download.

### Option D: Other engines or models
- Marian C++ native: no maintained Windows binaries; building it is out of proportion.
- NLLB-200 distilled 600M: **CC BY-NC 4.0** and "research model", a licence step backwards from CC BY.
- Hosted MT APIs or LLM translation: not local, needs keys and adds recurring cost; Phase 1 forbids LLM calls.

## Decision

We choose **Option C**: CTranslate2's OPUS-MT converter with int8 quantization on the official OPUS-MT zip (called
through its Python API, so no subprocess), inference with `ctranslate2.Translator(compute_type="int8")` +
`sentencepiece` (`source.spm` / `target.spm` from the same zip), beam size 4, `max_decoding_length` 256, inputs
split into sentences. Only one adapter module imports `ctranslate2` (runtime and `ctranslate2.converters`), and
it exposes both the conversion and the translator. The zip URL and its SHA-256 are pinned in
`data/config/sources.yaml`; the converted model lives in the gitignored cache (`data/cache/models/`), and the
zip and the extracted `.npz` are deleted after conversion. The model fingerprint (zip SHA-256 + `ctranslate2` and
`sentencepiece` versions + compute type + decoding and QA/retry settings) keys the translation cache, whose value
is the post-retry output, and is recorded in `data/seed/manifest.json`. Dependencies sit in an optional `mt`
dependency group, so `task data:seed` and CI never need the model.

**Fallback** (if the converter fails on this zip): Option B with a throwaway environment
(`uv run --no-project --with torch --with transformers --with ctranslate2`, PyTorch CPU index on Linux), recorded
as a deviation in the journal. Runtime stays CTranslate2.

## Consequences

- Positive: $0, no torch anywhere in the repo; small, fast, low-RAM runtime that works on native Windows and Linux.
- Negative / accepted trade-offs: 872 MB one-off download per rebuilding machine; our own conversion step to
  maintain; slight int8 quality loss; machine-dependent output (hence committed artifacts).
- Follow-ups: 1.2 (T4) pins the zip SHA-256, converts, translates and records throughput/RAM in
  `data/eval/mt/run-stats.json` (kept out of the deterministic manifest). Phase 5 (bilingual description
  generation) revisits MT vs LLM post-editing under the budget guard.

## Revisit when

The ADR-0011 eval shows MT chrF on bullets **below the identity baseline + 15 points** (the smoke floor moved from
names to bullets in the ADR-0011 amendment of 2026-12-10; names are report-only), the owner's spot-check finds
systematic errors, or CTranslate2 stops publishing wheels for the pinned Python.

## Sources

HF model card + files · Tatoeba-Challenge `models/eng-tur` · `object.pouta.csc.fi` listing · PyPI (ctranslate2,
sentencepiece, torch) · opennmt.net/CTranslate2 (OPUS-MT, quantization, benchmark) · CTranslate2 converters · NLLB card
