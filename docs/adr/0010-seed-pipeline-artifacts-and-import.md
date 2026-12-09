---
number: 10
title: Seed pipeline - committed artifacts, local caches and a one-shot import through the commerce loader
status: accepted
date: 2026-12-09
deciders: [architect, owner]
tags: [data, architecture, tooling]
---

# ADR-0010: Seed pipeline - committed artifacts, local caches and a one-shot import through the commerce loader

## Context

Increment 1.2 (SPEC §8) turns ABO listings into a bilingual catalog in the `catalog-import.v1` format and imports
it with `task data:seed`, idempotently. ADR-0003 commits the derived subset; downloads and model weights must never
be committed. A fresh clone must seed **without** downloading ABO or the MT model (ADR-0009) and without
re-translating. Native Windows dev + Linux CI, so everything runs through Task + Python. Commerce already has an
idempotent, whole-batch-validated import behind `anc.catalog.import.location` (ADR-0004), loaded through Spring's
`ResourceLoader` (so `file:` locations work). Pre-commit blocks files over 1 MB (`check-added-large-files`).

## Options considered

### Import path
- **A: Existing startup loader, one-shot `seed` profile.** `spring-boot:run` with profile `seed`: no web server,
  `location=file:../../data/seed/catalog.v1.json`, and a new `anc.catalog.import.exit-after-import=true` that
  closes the context once the import is done. Pros: reuses validation, slugs, change detection and the outbox; no
  contract change; traced. Cons: a JVM start (~20 s) per seed; a small commerce change.
- **B: Dev profile imports the seed on every start.** Cons: thousands of no-op upserts on every `commerce:run`.
- **C: HTTP admin write API.** Cons: Phase 5 scope; needs auth and a contract.
- **D: Python SQL loader into `commerce.*`.** Cons: bypasses validation, slugs and the outbox (1.4 would see no
  events); a cross-schema writer that ADR-0002/0004 forbid in spirit.

### Committed artifact format
- **E: One pretty-printed UTF-8 JSON file** (~7 MB est.), sorted, deterministic bytes. Pros: the loader reads it
  as is; reviewable diffs; git compresses blobs anyway. Cons: needs a path-scoped large-file exception.
- **F: Gzipped JSON.** Cons: the loader needs a change; opaque diffs; little gain after git's own compression.
- **G: One file per category.** Cons: parents must be in the same batch, so the loader would need multi-file batches.

## Decision

**A + E.**

- **Committed** (all derived from ABO, covered by `data/seed/NOTICE.md`): `data/seed/catalog.v1.json`,
  `data/seed/manifest.json` (cache-independent facts only: inputs and their SHA-256, model fingerprint, tool
  versions, selection version, counts, QA outcome counts, SHA-256 of the catalog file), `data/seed/NOTICE.md`; and
  the MT eval report in `data/eval/mt/`. Run facts (durations, throughput, peak memory) go to
  `data/eval/mt/run-stats.json`, which is rewritten only by a run with cache misses and is outside the
  determinism guarantee.
- **Never committed** (gitignored cache, `ANC_DATA_CACHE`, default `data/cache/`): ABO listings and
  `images.csv.gz`, the OPUS-MT zip and the converted model, the translation cache (SQLite, keyed by model
  fingerprint + SHA-256 of the source segment), intermediate stage outputs (`data/out/`). Worktree agents point
  `ANC_DATA_CACHE` at the main checkout's cache to avoid re-downloading.
- **Stages** (`python -m anc_data <cmd>`): `fetch` (download + SHA-256 check, cached) → `profile` → `build`
  (select + clean + price, pure and fast; then translate, cached per segment; then assemble + validate) → `eval`.
  `validate` checks the committed file against the JSON Schema plus invariants and the manifest checksum, and,
  with a Python port of commerce's category slugger, that category slugs are unique and don't collide with the
  commerce fixtures (`sample-catalog.json`, `test-catalog.json`) that share the IT database.
- **Exit after import:** the context is closed only after the `catalog.import` observation has stopped (preferably
  on `ApplicationReadyEvent`), so the JVM exits 0 on success and non-zero on a failed import. The flag never exits
  without an import: with a blank or missing location (which disables the loader) it fails startup.
- **Tasks:** `task data:seed` = `data:validate` + the commerce one-shot import (no ABO/model download, no MT; needs
  `task dev`). `task data:build` = full rebuild (prompts first: ~1 GB download, ~1 h CPU). `task data:eval`,
  `task data:test`, `task data:typecheck`.
- **Dev profile:** stops importing the 1.1 sample catalog (it stays as a test fixture), so dev data is the ABO
  seed only. A DB that still holds the sample gets `task dev:reset` first, so the dev catalog is the seed alone.
- Pre-commit's large-file hook excludes exactly `data/seed/catalog.v1.json`; `validate` caps it at 12 MB.
  `.gitattributes` marks it `linguist-generated` so PR diffs collapse.

## Consequences

- Positive: `task data:seed` on a fresh clone needs only Docker and Maven; re-runs are no-ops (0 created/updated);
  the seed import emits outbox events for 1.4 and a `catalog.import` trace; reproducible provenance.
- Negative / accepted trade-offs: ~7 MB per seed revision in git history (rebuilds are rare); MT output is
  machine-dependent, so a rebuild elsewhere may change Turkish text; a small commerce change (exit-after-import).
- Follow-ups: 1.2 T2 (tasks/CI), T3/T4 (pipeline), T5 (commerce seed mode + committed-seed IT). 1.4: the indexer
  replays the seed's events. Phase 2: images move to S3 + CloudFront (URL rewrite in `build`).

## Revisit when

The committed seed exceeds 12 MB, a second seed revision per month becomes normal (history growth), or the
Phase 5 admin API makes an HTTP import path available.
