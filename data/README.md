# Seed pipeline (`data/`)

Turns [Amazon Berkeley Objects](https://amazon-berkeley-objects.s3.amazonaws.com/index.html) listings (CC BY 4.0)
into the bilingual (EN/TR) seed catalog that commerce imports (`catalog-import.v1`, ADR-0010): 8 root categories
× 250 products, cleaned English text, deterministic synthetic TRY prices and stock, and Turkish text from a local
MT model. Plan: `docs/plans/2026-12-09-1.2-seed-pipeline.md`.

```
config/sources.yaml ──▶ fetch ──▶ $ANC_DATA_CACHE/abo/ (16 listings_*.json.gz + images.csv.gz, SHA-256 pinned)
                          │
                          └────▶ $ANC_DATA_CACHE/models/opus-mt-tc-big-en-tr/ (OPUS-MT zip ─▶ CTranslate2 int8)
                                        │
                     profile ◀──────────┤──▶ eval/abo-profile.md ──▶ config/categories.yaml (by hand)
                                        ▼
build:  select (eligibility, record dedupe, SKU collisions, variant cap, quotas; hash-ranked)
          ─▶ clean (names, bullets, HTML descriptions, attributes, images)
          ─▶ translate (OPUS-MT on CTranslate2: brand prefix kept, QA + one retry + English fallback,
                        per-segment cache $ANC_DATA_CACHE/mt/tm.sqlite3)
          ─▶ assemble (catalog.v1.json + manifest.json, deterministic bytes)
          ─▶ validate (schema + invariants + slugs + counts + MT outcome counts)
                                        ▼
                            seed/ (committed) ──▶ task data:seed ──▶ commerce import
eval:   native tr_TR pairs (names, bullets) ─▶ seeded sample ─▶ MT (same cache) ─▶ sacrebleu
          ─▶ eval/mt/report.md + metrics.json (committed, deterministic) + run-stats.json
```

## Stages

| Command | What it does |
|---|---|
| `python -m anc_data fetch` | Downloads the ABO inputs and the OPUS-MT zip (https only, `.part` + SHA-256 check + atomic rename; verified files are skipped), then converts the model to CTranslate2 int8 and deletes the zip. `--abo-only` skips the model. |
| `python -m anc_data profile` | Counts per product type, language and `tr_TR` pairing shape; writes `eval/abo-profile.md`. |
| `python -m anc_data build` | Full pipeline with MT into `seed/` (`--intra-threads N` overrides `config/mt.yaml`). |
| `python -m anc_data build --translator fake --out out/fake` | Full pipeline without MT (refuses to write fake text to `seed/`). |
| `python -m anc_data validate` | Validates `seed/` (or `--seed-dir`). |
| `python -m anc_data eval` | MT evaluation against native `tr_TR` into `eval/mt/` (ADR-0011). |

Run them through Task (`task data:profile`, `task data:validate`, …) or by hand as described in `CLAUDE.md`.

## Sizes and timings (2026-12-10, owner's laptop, Windows)

| Item | Size / time |
|---|---|
| ABO listings (16 files) | 87.5 MB (5.35–5.58 MB each) |
| `images.csv.gz` | 6.4 MB |
| ABO records / unique items | 147,702 / 145,615 |
| `profile` | ~66 s |
| `build --translator fake` | ~31 s, 2,000 products, 34 categories, 4.5 MB `catalog.v1.json` |
| OPUS-MT zip (download once, deleted after conversion) | 872 MB (~52 s); `.npz` inside 939 MB |
| Conversion to CTranslate2 int8 (`fetch`) | 18 s, peak RSS 1.26 GB; `ct2-int8/` 246 MB |
| `build` with MT, cold cache (`intra_threads=0`, 20 logical CPUs) | 510.6 s (8.5 min), 8,899 unique segments, 148,577 target tokens (301.8 tok/s), peak RSS 1,028 MiB, `catalog.v1.json` 4.6 MB |
| `eval` right after it, on the same cache | 186.7 s, 1,544 of 1,664 segments translated (120 hits from the build), 171.4 tok/s, peak RSS 945 MiB |
| warm `task --yes data:build` (all cache hits, no model load) | ~1 min, byte-identical outputs |

The two MT rows are `eval/mt/run-stats.json`: one cold run of `build` then `eval` on one empty `--tm` cache
(scratch outputs). Throughput depends on what else runs on the laptop: an idle run measured 345 tok/s for
the build, and the first cold build of the seed took 28.6 min (89 tok/s) while other jobs shared the CPU.
Any later build with cache misses (even a few re-translated segments) rewrites its section, so re-measure
with an empty `--tm` before committing `run-stats.json`.

## Machine translation (ADR-0009)

- **Model:** the official OPUS-MT release behind `Helsinki-NLP/opus-mt-tc-big-en-tr` (CC BY 4.0), converted
  by CTranslate2's OPUS-MT converter (Python API) to int8. Only `mt/ct2_adapter.py` imports `ctranslate2`
  and `sentencepiece`; no torch, no transformers. Settings: `config/mt.yaml`.
- **Segments:** names (without a leading brand: `Rivet Mid-Century Sofa` translates `Mid-Century Sofa` and
  keeps `Rivet ` verbatim), bullets, description sentences (`segment.py`) and unique attribute values that
  the colour glossary does not cover. Each unique segment is translated once.
- **Source and output handling:** the model's own `preprocess.sh` punctuation normalization is ported;
  `<n> by <n>` becomes `<n> x <n>` in the MT input (the model dropped `by`: `35 by 35 by 35 cm` →
  `3535 cm`; the English catalog text keeps `by`); characters outside the model's vocabulary (`°`, `®`,
  the multiplication sign) are copied back in order instead of SentencePiece's `⁇`; the output goes
  through the full `clean` (never a case change).
- **QA and retry:** `empty` for every segment; for segments of ≥ 20 characters also a TR/EN length ratio
  outside [0.6, 2.0], a word 3-gram repeated 3 times (and more often than in the source), output equal to
  the input (≥ 3 words) and a different multiset of digit runs. A flagged segment is translated once more
  with beam 5, repetition penalty 1.2 and no repeated 3-grams. Stored outcomes: `ok`, `retried` (the
  retry is clean), `flagged` (flags left: the retry's output, or the first one if the retry was empty) and
  `fallback_en` (empty twice: the English text).
- **After the cache** (on every read, so the cache never changes): Turkish percent spacing (`% 100` →
  `%100`, `dayanıklı% 100` → `dayanıklı %100`, a number before `%` left alone); inch marks reattached
  to a number the English marks as inches (`"`, `”`, `″`), glued to a single dimension letter and spaced
  before a word (`82 "W` → `82"W`, `18 "altın` → `18" altın`, `20 "x 30"` → `20" x 30"`), so a real
  quotation mark after another number stays (`2 "Love" kupa`); a `flagged` result whose digit runs still differ from
  the source becomes `fallback_en` (a wrong number is worse than English); an output that lost an
  out-of-vocabulary symbol counts as `flagged` (`unk_mismatch`). The manifest counts the final outcomes,
  the corrections (`postCache`) and what is left (`knownLimits`).
- **Cache:** `$ANC_DATA_CACHE/mt/tm.sqlite3`, keyed by the model fingerprint and the MT input's SHA-256,
  holding the post-retry result. A warm build loads no model and rewrites the seed byte for byte, but it
  still reads the model's `source.spm` (the `unk_mismatch` check tokenizes with it; a missing file is a
  clear error). A cold build's int8 output can differ slightly with the batch composition, which depends
  on what is cached.
- **Run facts:** `eval/mt/run-stats.json` (wall time, tokens/s, peak memory, threads, CPU), rewritten only
  by a run with cache misses; never part of the determinism claim. To re-measure on a warm machine, run with
  an empty `--tm` cache file and a scratch `--out`/`--out-dir`.
- **Evaluation (ADR-0011):** `eval/mt/report.md` + `metrics.json`. The smoke floor (MT chrF ≥ identity
  baseline + 15) is checked on bullets; names are report-only, because ABO's native Turkish names are often
  not translations of the English name (amendment of 2026-12-10).

## Known limits of the Turkish text

Measured on the seed's 2,000 products (15,377 EN/TR text fields: names, bullets, descriptions, attribute
values) for the first seed (2026-12-10), the first post-cache rules (PR #20 review) and the current seed. The
manifest (`translation.postCache`, `translation.knownLimits`) and `eval/mt/report.md` ("Known limits") carry
the segment-level counts of every build; they measure the final text, not what a rule claims to have done.

| Artefact class (fields) | First seed | First rules | Now | How |
|---|---:|---:|---:|---|
| `%` spacing (`% 100`, `dayanıklı% 100`) | 570 | 0 | 0 | respaced to `%100`; a number before `%` (`50% 3`) is left alone |
| inch mark detached (`Kolye, 18 "`, `82 "W`) | 498 | 2 | 3 | reattached when the English marks the same number as inches (`"`, `”`, `″`); the 3 left have a malformed English number (`14. 5"`, `.9"`, `20 " x 30"`) |
| inch mark glued to a word (`18"altın dolu zincir`) | 0 | 67 | 0 | a space before a word; a single dimension letter stays glued (`82"W`) |
| space before a dimension letter (`0.28" W` for `0.28"W`) | 98 | 96 | 96 | accepted, not changed |
| curly or double-prime inch marks in the English (`12”`, `12″`) | 10 | 10 | 10 | now recognised by the inch rule |
| digit runs differ (`60⁰C` → `600C`, `0.10oz` → `10.10oz`, `3535 cm`, `g/m²` → `m2`) | 33 | 0 | 0 | flagged segments with wrong numbers keep their English text (16 segments) |
| `<n> by <n>` dimensions (the model dropped `by`) | 74 segments | 0 | 0 | given to the model as `<n> x <n>` (76 segments now, incl. `35 cm by 35 cm`); years and `by 3M` are left |
| superscript-zero degree (`60⁰C`) in the English | 10 | 0 | 0 | English clean rule |
| degree spacing (`60 °C'ye`) | 8 | 16 | 16 | standard Turkish typography (`60 °C`), listed, not changed |
| names starting with a translated `find` (`Bul`, `BUL-`, `bul.`) | 7 | 5 | 5 | relaxed brand match (1,607 → 1,611 names keep their brand prefix); the 5 left have **no brand value**, so there is nothing to detach |
| brand inside a name, not at its start (`… by Stone & Beam`) | 4 | 1 | 1 | not corrected |
| brand inside a bullet (`Mama Bear` → `Anne Ayı`, `Stone & Beam` → `Taş ve Işın`) | 18 | 18 | 18 | **not corrected**: counted as highlight instances, not unique segments |

The Turkish is unedited MT: beyond these classes it contains literal or wrong word choices (the 30 examples in
`eval/mt/report.md` show typical ones).

## Selection in short

- Eligible listing: English name (`en_US`, then `en_GB`, then other `en_*`) of 10–250 characters after cleaning,
  at least one image in `images.csv.gz`, at least 2 English bullets or a description, a mapped product type
  (`CELLULAR_PHONE_CASE` excluded), and a SKU (`item_id` uppercased, non-alphanumerics removed) matching
  `^[A-Z0-9]{3,40}$`.
- One record per item, chosen among the item's **eligible** records only (amazon.com first, then the smallest
  record rank), at most 2 items per variant key, 250 per root split evenly over its leaves (shortfalls
  refilled by item rank). A root below 200 fails the build.
- Listings whose name contains `(Renewed)`, `(Refurbished)` or a `(Certified …)` form of them are never
  selected (a new-goods store).
- Roots and leaves may list `excluded_name_terms` in `config/categories.yaml` (see below).

## Modifications to the ABO text

Every rule below is narrow and tested; T4's `seed/NOTICE.md` lists them as modifications.

- **Subset:** 8 root categories × 250 products (26 leaves, quota split evenly, shortfalls refilled by hash
  rank) from mapped ABO product types; one record per item (eligible records only, amazon.com first);
  at most 2 items per variant key (name without colours, digits and size tokens). Categories and their
  product types: `config/categories.yaml`; the counts behind them: `eval/abo-profile.md`.
- **Excluded entirely:** `CELLULAR_PHONE_CASE`; unmapped product types; refurbished listings, i.e. names
  containing `(Renewed)`, `(Refurbished)`, `(Certified Renewed)` or `(Certified Refurbished)`; listings
  hit by a name exclusion (table below).
- **All text:** HTML entities decoded (`&amp;`, `&eacute;`, `&quot;`); control and format characters
  (zero-width, soft hyphen, bidi controls, BOM) removed; NFC; a superscript zero used as a degree sign
  becomes the degree sign (`60⁰C` → `60°C`, also `⁰F`); whitespace collapsed; leading bullet markers
  stripped; values containing URLs dropped; case never changed.
- **`Amazon Brand` phrase** (names, brands, bullets and descriptions): every standalone `Amazon Brand`
  phrase, also `An Amazon Brand`, `Amazon Brand's`, `[Amazon Brand]` and `(Amazon Brand)`, is removed with
  its adjacent separator (`-`, `–`, `—`, `:`, `|`), e.g. `An Amazon Brand - Movian Ribe …` → `Movian Ribe …`,
  `Solimo Amazon Brand Flask` → `Solimo Flask`. A bullet or description left empty is dropped.
- **Names:** the phrase rule above; cut at 200 characters at a word boundary.
- **Brands:** the phrase rule (`Amazon Brand - Solimo` → `Solimo`), then `<X> by Amazon(.com)` → `<X>`.
  `Amazon Basics`, `AmazonBasics`, `Amazon Essentials` and `Amazon Collection` are brand names and stay
  unchanged. Brands are never translated (ADR-0005).
- **Bullets:** the phrase rule; brand taglines (`An Amazon Brand`, `Amazon Brand`, `by Amazon`) and
  provenance-only bullets (`Imported`, `Import`, `Domestic`, `Made in <place>`) are dropped (case and
  trailing punctuation ignored); at most 5, deduped, each ≤ 300 characters cut at a sentence end (never
  inside `2.5` or after `approx.`).
- **Descriptions:** HTML to text; the phrase rule; dropped when a placeholder (`nan`, `none`, `null`), a
  brand tagline, shorter than 20 characters, or repeating the bullets; ≤ 1,000 characters at a sentence
  end. A dropped description never counts toward eligibility.
- **Attributes:** only `color`, `material`, `fabric_type`, `finish_type`, `shape` (from `item_shape`),
  `style` and `pattern`; the standardized colour value is preferred over the free-text one; values over 80
  characters are dropped and several values are joined with `, ` (up to 80 characters); colour values
  are translated from the hand-written `config/glossary.tr.yaml`, other values by MT (T4).
- **Images:** the main image and up to 3 others on ABO's small-image (256 px) base; width and height
  derived from the original size.
- **Name exclusions** (`excluded_name_terms`, whole-word match, checked against the real names):

  | Category | Terms | Why |
  |---|---|---|
  | `kitchen-dining/kitchen-tools` | vacuum cleaner, vacuum dust bag, robot vacuum, wet and dry vacuum | vacuum cleaners filed under `KITCHEN` |
  | `kitchen-dining/cookware` | grill cover, barbecue cover, bbq cover | grill covers filed under `SAUTE_FRY_PAN` |
  | `kitchen-dining/drinkware` | feeder, waterer | pet feeders filed under `BOTTLE` |
  | `bed-bath/home-textiles` | finial, curtain rod, shower rod | curtain hardware (curtains stay) |
  | `jewelry` (all leaves) | [find] amazon collection | the whole `[Find] Amazon Collection …` prefix (169 items), mostly garbled romanised Japanese; it also drops 57 readable `[Find] Amazon Collection …` names (accepted) |
  | `jewelry` (all leaves) | amazon collection (find), amazon collection amazon collection, plus 27 romanised-Japanese words (nekkuresu, piasu, ringusiruba, howaitogo, pinkugo, …; full list in `categories.yaml`) | the remaining garbled names (115 items, incl. the `[An AJC Collection]` family); readable `Amazon Collection …`/`AJC Collection …` names stay (store brands) |
  | `beauty-personal-care/skin-care` | whitening, lightening, fairness | skin whitening products |
  | `sports-outdoors/sports-gear` | amazon gear, t-shirt, tee shirt, polo, hat | Amazon Gear apparel |

- **Translated:** all Turkish product text by the local OPUS-MT model (section above), leading brands kept
  verbatim, English kept for segments that came back empty twice; not post-edited by a human.
- **Generated:** prices and stock (synthetic, deterministic per SKU, TRY); hand-written Turkish colour and
  category names.

## Attribution

Catalog data and images: Amazon Berkeley Objects © Amazon.com, licensed under CC BY 4.0, modified (subset,
translated, synthetic prices). Not affiliated with or endorsed by Amazon. Trademarks belong to their owners.
