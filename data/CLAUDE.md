# data/: seed pipeline (increment 1.2)

Python project that turns Amazon Berkeley Objects (ABO, CC BY 4.0) listings into the bilingual
`catalog-import.v1` seed. Plan: `docs/plans/2026-12-09-1.2-seed-pipeline.md`. ADRs: 0003, 0005, 0006, 0009,
0010, 0011. The output format is `contracts/seed/catalog-import.v1.schema.json` (final; never change it from here).

## Commands

Use the Task tasks (`task data:test`, `data:typecheck`, `data:validate`, `data:profile`, `data:eval`,
`data:build` (agents: `task --yes data:build`), `data:seed`). They set `PYTHONUTF8=1`, `UV_PYTHON_DOWNLOADS=never`, `UV_PYTHON_PREFERENCE=only-system` and run
uv through `mise exec`. Run the same thing by hand from `data/` (PowerShell: set the variables with `$env:`):

```
mise exec -- uv sync --locked --all-groups
mise exec -- uv run --locked --no-sync python -c "import sys; assert sys.version_info[:3] == (3, 14, 11), sys.version"
mise exec -- uv run --locked pytest -q
mise exec -- ruff check . ; mise exec -- ruff format --check .
mise exec -- uv run --locked python -m anc_data <fetch|profile|build|eval|validate> [--help]
```

- `fetch [--abo-only]`: downloads the inputs in `config/sources.yaml` into `$ANC_DATA_CACHE/abo/` and the
  OPUS-MT zip into `$ANC_DATA_CACHE/models/<dir>/` (SHA-256 pinned, https only), then converts the model to
  CTranslate2 int8 and deletes the zip and the `.npz`. A converted model is never downloaded again.
- `profile`: writes `eval/abo-profile.md` (committed, generated). `config/categories.yaml` is finalized from it.
- `build [--translator mt|fake] [--out DIR] [--intra-threads N] [--run-stats FILE]`: select, clean, price,
  translate (default `mt`; cached per segment), assemble, validate into `data/seed`. `--translator fake` needs
  `--out` (fake output is refused for `data/seed`).
- `eval [--translator mt|fake] [--out-dir DIR] [--seed-dir DIR]`: MT evaluation against native `tr_TR`
  (ADR-0011) into `eval/mt/report.md` + `metrics.json`. Exits non-zero below 100 name pairs (owner decision)
  or when the smoke floor fails (MT chrF ≥ identity + 15 on **bullets**; names are report-only, ADR-0011
  amendment 2026-12-10). Never in CI.
- `--tm FILE` (build, eval): use another translation cache. An empty one re-measures a cold run for
  `run-stats.json`; pair it with a scratch `--out`/`--out-dir` so the committed outputs are not rewritten.
- `validate [--seed-dir DIR] [--no-notice]`: JSON Schema (Draft 2020-12 with format checks), invariants, slugs,
  counts, file hygiene, manifest checksum and MT outcome counts, and `NOTICE.md`.

## Paths and cache

- `ANC_DATA_CACHE` (read only in `cli.py`; default `data/cache`, gitignored) holds `abo/` (downloads),
  `models/opus-mt-tc-big-en-tr/` (`ct2-int8/`, `source.spm`, `target.spm`, `model.json`) and `mt/tm.sqlite3`
  (the translation cache). Worktree agents point it at the main checkout's `data/cache` so nothing downloads
  or translates twice. Intermediate outputs go to `data/out/` (gitignored). Never commit downloads, model
  files or the translation cache.
- Committed outputs: `eval/abo-profile.md`, `seed/catalog.v1.json`, `seed/manifest.json`, `seed/NOTICE.md`
  (hand-written), `eval/mt/report.md`, `eval/mt/metrics.json`, `eval/mt/run-stats.json`. A warm rebuild
  (`task --yes data:build` with the cache) must leave `git status` clean; `run-stats.json` is rewritten only
  by a run with cache misses.

## Interpreter

Python **3.14.11** exactly. A machine may also have another 3.14 on `PATH` (the owner's has 3.14.7 at
`C:\Python314`), so uv never downloads or prefers a managed Python and always runs through `mise exec`. A version
bump touches all three pins together: `mise.toml` (`python`), `DATA_PYTHON` in `Taskfile.yml`, and
`data/.python-version`. The build backend is `uv_build` (src layout installed as a plain editable `.pth`, which
pyright relies on); do not switch to a setuptools editable finder or set `tool.uv.package = false`.

## Rules

- **Tests never touch the network or the model.** `tests/conftest.py` patches `socket.socket.connect`,
  `socket.create_connection` and `socket.getaddrinfo`; subprocess tests get the same guard through a
  `sitecustomize.py` on `PYTHONPATH`. Fixtures are synthetic ABO-shaped files written by the tests
  (`tests/abo_fixtures.py`, `tests/pipeline_fixtures.py`).
- **Determinism.** Every choice is decided by a SHA-256 rank (`select.py`): record rank picks one record per
  `item_id` among its **eligible** records only (an ineligible amazon.com record never hides a good record of
  the same item), amazon.com records first, then the smallest record rank; item rank orders items per root
  (variants, quotas, SKU collisions); the EN/TR name pairing in `profile.py` uses `pair_rank` (documented
  there; T4's eval pairing must reuse it). Never depend on input, set or dict order; sort before output;
  listing files are read in `sources.yaml` order. The e2e test builds with `PYTHONHASHSEED=0` and `=1` and
  compares bytes.
- **Money is `Decimal`** in a fresh `localcontext(Context(prec=28, rounding=ROUND_HALF_EVEN))`, never the
  caller's context; `Decimal.ln()/exp()` only, never float math. Format with `format(d, "f")`. Prices are
  TRY only (ADR-0006). The price/stock golden tests must stay green.
- **Encoding and locale.** Open every file with `encoding="utf-8"`; write JSON and Markdown as bytes with `\n`
  (`assemble.render_json`, `assemble.write_bytes_atomic`). No locale-dependent calls. Never change the case of
  Turkish text (`"İ".lower()` is two code points); English-only keys use `casefold()`.
- **Generated files are hook-clean**: LF only, no trailing whitespace, exactly one final newline
  (`tests/test_writers.py` checks every writer). Otherwise pre-commit rewrites them and a rerun dirties git.
- **Content rules are narrow, tested and decided by the owner/coordinator**; don't widen them without a
  decision. The full list (it is what T4's `NOTICE.md` "modifications" cites) is in `README.md`, section
  "Modifications to the ABO text". Code: `clean.py` (text, names, bullets, descriptions, brands) and
  `select.py` (eligibility, refurbished, name exclusions).
- **Name exclusions are config, not code**: `excluded_name_terms` on a root (inherited by its leaves) or a
  leaf in `config/categories.yaml`. A term matches the casefolded, whitespace-collapsed name as whole words
  (plural `s`/`es` allowed; punctuation kept). Check every new term against the real names first and keep it
  specific (`vacuum cleaner`, not `vacuum`, which would hit vacuum-insulated mugs; `curtain rod` does not hit
  "curtain, Rod pocket").
- **`slugs.py` is a port of commerce's `Slugger`**
  (`services/commerce/src/main/java/com/ainativecommerce/commerce/catalog/internal/Slugger.java`). Change both
  together and copy new golden cases from `SluggerTest` into `tests/test_slugs.py`.
- **No LLM calls** (Phase 1). MT is local (OPUS-MT on CTranslate2, ADR-0009). No torch or transformers.
- **MT boundaries.** Only `mt/ct2_adapter.py` imports `ctranslate2` or `sentencepiece` (lazily, inside its
  functions), so everything else, including every test, runs without the model (tested by an import scan).
  Tests use the stubs in `tests/mt_stubs.py` (an `Engine` stub and a `translate_batch` stub).
- **Translation cache.** Keyed by `model.describe()["fingerprint"]` (zip SHA-256, `ctranslate2` and
  `sentencepiece` versions, compute type, decoding, retry and QA settings, and `translate.PIPELINE_VERSION`)
  plus the SHA-256 of the segment; the value is the post-retry text, its outcome (`ok`, `retried`, `flagged`,
  `fallback_en`) and the first-pass QA flags. **Bump `PIPELINE_VERSION`** when code that shapes a cached
  result changes (QA rules, outcome resolution, source normalization, detokenization), otherwise stale
  results are reused. `intra_threads` is machine-specific and never part of the fingerprint.
- **Post-cache rules** (`translate.finalize`: Turkish `%`/inch spacing, digits-after-retry → `fallback_en`,
  `unk_mismatch`) run on every read and never change the cache, so they need no `PIPELINE_VERSION` bump;
  `translate.mt_source` (`<n> by <n>` → `<n> x <n>`) changes the cache key itself, so only the segments it
  rewrites are translated again.
- **Eval determinism.** `report.md` and `metrics.json` hold fixed two-decimal strings and no time or host
  facts; the bootstrap uses sacrebleu's default seed (never set `SACREBLEU_SEED`). Run facts go to
  `run-stats.json` only.
