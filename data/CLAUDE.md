# data/: seed pipeline (increment 1.2)

Python project that turns Amazon Berkeley Objects (ABO, CC BY 4.0) listings into the bilingual
`catalog-import.v1` seed. Plan: `docs/plans/2026-12-09-1.2-seed-pipeline.md`. ADRs: 0003, 0005, 0006, 0009,
0010, 0011. The output format is `contracts/seed/catalog-import.v1.schema.json` (final; never change it from here).

## Commands

Use the Task tasks (`task data:test`, `data:typecheck`, `data:validate`, `data:profile`, `data:build`,
`data:seed`). They set `PYTHONUTF8=1`, `UV_PYTHON_DOWNLOADS=never`, `UV_PYTHON_PREFERENCE=only-system` and run
uv through `mise exec`. Run the same thing by hand from `data/` (PowerShell: set the variables with `$env:`):

```
mise exec -- uv sync --locked --all-groups
mise exec -- uv run --locked --no-sync python -c "import sys; assert sys.version_info[:3] == (3, 14, 11), sys.version"
mise exec -- uv run --locked pytest -q
mise exec -- ruff check . ; mise exec -- ruff format --check .
mise exec -- uv run --locked python -m anc_data <fetch|profile|build|eval|validate> [--help]
```

- `fetch`: downloads the inputs in `config/sources.yaml` into `$ANC_DATA_CACHE/abo/` (SHA-256 pinned, https only).
- `profile`: writes `eval/abo-profile.md` (committed, generated). `config/categories.yaml` is finalized from it.
- `build --translator fake --out out/<name>`: the whole pipeline without MT (select, clean, price, assemble,
  validate). Fake output is refused for `data/seed`. `--translator mt` and `eval` are added in 1.2 T4.
- `validate [--seed-dir DIR] [--no-notice]`: JSON Schema (Draft 2020-12 with format checks), invariants, slugs,
  counts, file hygiene, manifest checksum and `NOTICE.md`.

## Paths and cache

- `ANC_DATA_CACHE` (read only in `cli.py`; default `data/cache`, gitignored) holds downloads and later the
  model and translation cache. Worktree agents point it at the main checkout's `data/cache` so nothing downloads
  twice. Intermediate outputs go to `data/out/` (gitignored). Never commit downloads or model files.
- Committed outputs: `eval/abo-profile.md` (T3), `seed/*` and `eval/mt/*` (T4).

## Interpreter

Python **3.14.11** exactly. A machine may also have another 3.14 on `PATH` (the owner's has 3.14.7 at
`C:\Python314`), so uv never downloads or prefers a managed Python and always runs through `mise exec`. A version
bump touches all three pins together: `mise.toml` (`python`), `DATA_PYTHON` in `Taskfile.yml`, and
`data/.python-version`. The build backend is `uv_build` (src layout installed as a plain editable `.pth`, which
pyright relies on); do not switch to a setuptools editable finder or set `tool.uv.package = false`.

## Rules

- **Tests never touch the network or the model.** `tests/conftest.py` patches `socket.socket.connect` and
  `socket.create_connection`; subprocess tests get the same guard through a `sitecustomize.py` on `PYTHONPATH`.
  Fixtures are synthetic ABO-shaped files written by the tests (`tests/abo_fixtures.py`,
  `tests/pipeline_fixtures.py`).
- **Determinism.** Every choice is decided by a SHA-256 rank (`select.py`): record rank picks one record per
  `item_id` (amazon.com records first), item rank orders items per root (variants, quotas, SKU collisions). Never
  depend on input, set or dict order; sort before output; listing files are read in `sources.yaml` order. The
  e2e test builds with `PYTHONHASHSEED=0` and `=1` and compares bytes.
- **Money is `Decimal`** in an explicit `localcontext(prec=28)`; `Decimal.ln()/exp()` only, never float math.
  Format with `format(d, "f")`. Prices are TRY only (ADR-0006). The price/stock golden tests must stay green.
- **Encoding and locale.** Open every file with `encoding="utf-8"`; write JSON and Markdown as bytes with `\n`
  (`assemble.render_json`, `assemble.write_bytes_atomic`). No locale-dependent calls. Never change the case of
  Turkish text (`"İ".lower()` is two code points); English-only keys use `casefold()`.
- **Generated files are hook-clean**: LF only, no trailing whitespace, exactly one final newline
  (`tests/test_writers.py` checks every writer). Otherwise pre-commit rewrites them and a rerun dirties git.
- **Store neutrality (names, bullets, brands).** Narrow, tested rules in `clean.py`; don't widen them without a
  decision:
  - names: a leading `Amazon Brand -/–/—` or `[Amazon Brand]` (any spacing, optional dash) is removed;
  - bullets that are only a brand tagline (`An Amazon Brand`, `Amazon Brand`, `by Amazon`; case and trailing
    punctuation ignored) are dropped, and the existing eligibility rules then apply unchanged;
  - brands: `<X> by Amazon` / `<X> by Amazon.com` becomes `<X>` (X non-empty). `Amazon Basics`,
    `AmazonBasics` and `Amazon Essentials` are real brand values and stay as they are. Brands are never
    translated.
- **Name exclusions are config, not code**: a leaf's `excluded_name_terms` in `config/categories.yaml` (e.g.
  vacuum cleaners under `kitchen-dining/kitchen-tools`) match a casefolded name at a word start. Keep the
  phrases specific (`vacuum cleaner`, not `vacuum`, which would hit vacuum-insulated mugs).
- **`slugs.py` is a port of commerce's `Slugger`**
  (`services/commerce/src/main/java/com/ainativecommerce/commerce/catalog/internal/Slugger.java`). Change both
  together and copy new golden cases from `SluggerTest` into `tests/test_slugs.py`.
- **No LLM calls** (Phase 1). MT is local (OPUS-MT on CTranslate2, ADR-0009, T4).
