# NOTICE: seed catalog (`data/seed/`)

Catalog data and images: Amazon Berkeley Objects © Amazon.com, licensed under CC BY 4.0, modified
(subset, translated, synthetic prices). Not affiliated with or endorsed by Amazon. Trademarks belong to
their owners.

## Source

- **Dataset:** Amazon Berkeley Objects (ABO), listings metadata and image metadata,
  <https://amazon-berkeley-objects.s3.amazonaws.com/index.html>. The exact input files and their SHA-256
  are listed in `manifest.json` (`inputs`) and pinned in `data/config/sources.yaml`.
- **Licence:** Creative Commons Attribution 4.0 International (CC BY 4.0),
  <https://creativecommons.org/licenses/by/4.0/>.
- **Citation:** Jasmine Collins et al. "ABO: Dataset and Benchmarks for Real-World 3D Object
  Understanding". CVPR 2022. [arXiv:2110.06199](https://arxiv.org/abs/2110.06199).
- **Images:** not copied. `catalog.v1.json` links to ABO's public small-image (256 px) bucket,
  `https://amazon-berkeley-objects.s3.amazonaws.com/images/small/`.

## Modifications

`catalog.v1.json` is a derived, modified subset of ABO. The rules below are the list in `data/README.md`
("Modifications to the ABO text"); they are implemented and tested in `data/src/anc_data/`.

- **Subset:** 8 root categories × 250 products (26 leaves, quota split evenly, shortfalls refilled by hash
  rank) from mapped ABO product types (`data/config/categories.yaml`); one record per item (eligible records
  only, amazon.com first); at most 2 items per variant key (name without colours, digits and size tokens).
- **Excluded entirely:** `CELLULAR_PHONE_CASE`; unmapped product types; refurbished listings (names containing
  `(Renewed)`, `(Refurbished)`, `(Certified Renewed)` or `(Certified Refurbished)`); listings hit by a name
  exclusion:
  - `kitchen-dining/kitchen-tools`: vacuum cleaner, vacuum dust bag, robot vacuum, wet and dry vacuum;
  - `kitchen-dining/cookware`: grill cover, barbecue cover, bbq cover;
  - `kitchen-dining/drinkware`: feeder, waterer;
  - `bed-bath/home-textiles`: finial, curtain rod, shower rod;
  - `jewelry`: `[Find] Amazon Collection …` names and the garbled romanised-Japanese names (full term list in
    `data/config/categories.yaml`);
  - `beauty-personal-care/skin-care`: whitening, lightening, fairness;
  - `sports-outdoors/sports-gear`: amazon gear, t-shirt, tee shirt, polo, hat.
- **All text:** HTML entities decoded; control and format characters (zero-width, soft hyphen, bidi controls,
  BOM) removed; NFC; a superscript zero used as a degree sign becomes the degree sign (`60⁰C` → `60°C`,
  also `⁰F`); whitespace collapsed; leading bullet markers stripped; values containing URLs dropped; case
  never changed.
- **`Amazon Brand` phrase** (names, brands, bullets and descriptions): every standalone `Amazon Brand` phrase,
  also `An Amazon Brand`, `Amazon Brand's`, `[Amazon Brand]` and `(Amazon Brand)`, is removed with its adjacent
  separator (`-`, `–`, `—`, `:`, `|`), e.g. `An Amazon Brand - Movian Ribe …` → `Movian Ribe …`. A bullet or
  description left empty is dropped.
- **Names:** the phrase rule above; cut at 200 characters at a word boundary.
- **Brands:** the phrase rule, then `<X> by Amazon(.com)` → `<X>`. `Amazon Basics`, `AmazonBasics`,
  `Amazon Essentials` and `Amazon Collection` are brand names and stay unchanged. Brands are never translated.
- **Bullets:** the phrase rule; brand taglines (`An Amazon Brand`, `Amazon Brand`, `by Amazon`) and
  provenance-only bullets (`Imported`, `Import`, `Domestic`, `Made in <place>`) dropped; at most 5,
  deduplicated, each at most 300 characters, cut at a sentence end.
- **Descriptions:** HTML converted to text; the phrase rule; dropped when a placeholder (`nan`, `none`,
  `null`), a brand tagline, shorter than 20 characters, or repeating the bullets; at most 1,000 characters,
  cut at a sentence end.
- **Attributes:** only colour, material, fabric type, finish type, shape (from `item_shape`), style and
  pattern; the standardized colour value is preferred; values over 80 characters dropped; several values
  joined with `, ` (up to 80 characters).
- **Images:** the main image and up to 3 others, linked on ABO's small-image (256 px) base; width and height
  derived from the original size.
- **Translated:** all Turkish (`tr`) product text was machine translated from the English text by the local
  OPUS-MT model `opus-mt-tc-big-en-tr` (Helsinki-NLP / Tatoeba Translation Challenge, CC BY 4.0), run with
  CTranslate2 (int8). A leading brand is kept verbatim; `<n> by <n>` is given to the model as `<n> x <n>`.
  The Turkish output gets deterministic spacing fixes (`% 100` → `%100`, inch marks reattached to their
  number). Segments that came back empty twice, or whose numbers were still wrong after a retry, keep their
  English text (counted in `manifest.json`, `translation.outcomes.fallback_en`). Brands inside bullets may be
  translated (a known limit, counted in `translation.knownLimits`). The Turkish text has not been post-edited
  by a human.
- **Generated:** prices (TRY) and stock quantities are synthetic, derived deterministically from each SKU;
  they are not ABO data and not real prices. All products have the status `ACTIVE`. Turkish colour names and
  category names are hand-written.

## Machine translation model

- **Model:** `Helsinki-NLP/opus-mt-tc-big-en-tr`, from the official OPUS-MT release
  `opusTCv20210807+bt_transformer-big_2022-02-25.zip`
  (<https://object.pouta.csc.fi/Tatoeba-MT-models/eng-tur/opusTCv20210807+bt_transformer-big_2022-02-25.zip>),
  licensed under CC BY 4.0, <https://creativecommons.org/licenses/by/4.0/>. Converted to CTranslate2 int8
  (ADR-0009); the model itself is not redistributed here.
- **Citation:** Jörg Tiedemann and Santhosh Thottingal. "OPUS-MT – Building open translation services for the
  World". Proceedings of the 22nd Annual Conference of the European Association for Machine Translation
  (EAMT 2020), Lisbon, Portugal, 2020.

The MT evaluation against ABO's native `tr_TR` listings (`data/eval/mt/report.md`) quotes ABO text under the same
licence and attribution.

Not affiliated with or endorsed by Amazon.
