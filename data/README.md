# Seed pipeline (`data/`)

Turns [Amazon Berkeley Objects](https://amazon-berkeley-objects.s3.amazonaws.com/index.html) listings (CC BY 4.0)
into the bilingual (EN/TR) seed catalog that commerce imports (`catalog-import.v1`, ADR-0010): 8 root categories
× 250 products, cleaned English text, deterministic synthetic TRY prices and stock, and Turkish text from a local
MT model. Plan: `docs/plans/2026-12-09-1.2-seed-pipeline.md`.

```
config/sources.yaml ──▶ fetch ──▶ $ANC_DATA_CACHE/abo/ (16 listings_*.json.gz + images.csv.gz, SHA-256 pinned)
                                        │
                     profile ◀──────────┤──▶ eval/abo-profile.md ──▶ config/categories.yaml (by hand)
                                        ▼
build:  select (eligibility, record dedupe, SKU collisions, variant cap, quotas; hash-ranked)
          ─▶ clean (names, bullets, HTML descriptions, attributes, images)
          ─▶ translate (fake in T3; OPUS-MT/CTranslate2 + cache in T4)
          ─▶ assemble (catalog.v1.json + manifest.json, deterministic bytes)
          ─▶ validate (schema + invariants + slugs + counts)
                                        ▼
                            seed/ (committed in T4) ──▶ task data:seed ──▶ commerce import
```

## Stages

| Command | What it does |
|---|---|
| `python -m anc_data fetch` | Downloads the ABO inputs (https only, `.part` + SHA-256 check + atomic rename; verified files are skipped). |
| `python -m anc_data profile` | Counts per product type, language and `tr_TR` pairing shape; writes `eval/abo-profile.md`. |
| `python -m anc_data build --translator fake --out out/fake` | Full pipeline without MT (refuses to write fake text to `seed/`). |
| `python -m anc_data validate` | Validates `seed/` (or `--seed-dir`). |
| `python -m anc_data eval` | MT evaluation against native `tr_TR` (1.2 T4). |

Run them through Task (`task data:profile`, `task data:validate`, …) or by hand as described in `CLAUDE.md`.

## Sizes and timings (2026-12-10, owner's laptop, Windows)

| Item | Size / time |
|---|---|
| ABO listings (16 files) | 87.5 MB (5.35–5.58 MB each) |
| `images.csv.gz` | 6.4 MB |
| ABO records / unique items | 147,702 / 145,615 |
| `profile` | ~66 s |
| `build --translator fake` | ~31 s, 2,000 products, 34 categories, 4.5 MB `catalog.v1.json` |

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
  (zero-width, soft hyphen, bidi controls, BOM) removed; NFC; whitespace collapsed; leading bullet markers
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

- **Generated:** prices and stock (synthetic, deterministic per SKU, TRY); Turkish text (local MT, T4) and
  hand-written Turkish category names.

## Attribution

Catalog data and images: Amazon Berkeley Objects © Amazon.com, licensed under CC BY 4.0, modified (subset,
translated, synthetic prices). Not affiliated with or endorsed by Amazon. Trademarks belong to their owners.
