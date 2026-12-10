"""MT evaluation against ABO's native ``tr_TR`` listings (ADR-0011): pairing, metrics, report.

**Pairing** reuses ``profile``'s EN/TR name pairing exactly (``profile.pair_rank``, same-record
records first, the cross-record shape through the item's best English record), so the eval and the
profile count the same pairs. Units: names (1:1) and bullets (index-aligned, only when the English
and Turkish bullet counts of the pair's records are equal). Both sides are cleaned like the seed
(``clean.full_name`` / bullet cleaning) but **never cut**: a pair where either side would have been
truncated by the seed caps (200 / 300 characters) is dropped and counted. Identical EN/TR text is an
untranslated reference: dropped and counted.

**Sample**: names by ``sha256("anc-mt-eval-v1:" + item_id)``, bullets by
``sha256("anc-mt-eval-v1:" + item_id + ":bullet:" + index)``, ascending; at most 500 names and
1,500 bullets; independent of the input order and of the catalog selection.

**Metrics** (sacrebleu): BLEU (13a), chrF and chrF++ (``word_order=2``) per unit, each with a
1,000-sample bootstrap 95% CI (sacrebleu's default fixed seed; ``SACREBLEU_SEED`` is never set),
for the MT output and the identity baseline (the English copied as the "translation"). The CI is
sacrebleu's own: the bootstrap mean ± half the width of the 2.5–97.5 percentile range, so it is
symmetric and centred on the bootstrap mean (not on the corpus score). sacrebleu exposes these two
numbers only as the private ``Score._mean``/``Score._ci``, which is why ``sacrebleu`` is pinned
exactly (2.6.0) and a version bump must re-check ``score()``.

**Gate**: fewer than 100 name pairs -> "insufficient pairs" and a non-zero exit, without the
floor. Otherwise the smoke floor: MT chrF on **bullets** must beat the identity baseline by >= 15
points. Names are **report-only** (ADR-0011 amendment, 2026-12-10): ABO's native tr_TR names are
often not translations of the English name and are brand/model-code heavy, so they stay in the
report with their CIs but never gate.

**Determinism**: every number is rendered as a fixed-point string with 2 decimals; the report and
``metrics.json`` hold no timestamps, durations or host facts (those go to ``run-stats.json``).
"""

from __future__ import annotations

import hashlib
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any

from anc_data import abo, clean, profile
from anc_data.mt import brand
from anc_data.mt.translate import SegmentTranslator

EVAL_VERSION = "anc-mt-eval-v1"
MAX_NAMES = 500
MAX_BULLETS = 1500
MIN_NAME_PAIRS = profile.MIN_EVAL_NAME_PAIRS
N_BOOTSTRAP = 1000
SMOKE_MARGIN = Decimal("15")
EXAMPLES = 30
# Context row from the model card (Helsinki-NLP/opus-mt-tc-big-en-tr, flores101-devtest eng-tur).
FLORES101 = {"bleu": "31.40", "chrf": "62.80"}

NAME = "names"
BULLET = "bullets"
SAME_RECORD = "same-record"
CROSS_RECORD = "cross-record"

# The unit the smoke floor is checked on, and the units that are reported but never gate.
FLOOR_UNIT = BULLET
REPORT_ONLY_UNITS = (NAME,)

STATUS_OK = "ok"
STATUS_FLOOR_FAILED = "smoke_floor_failed"
STATUS_INSUFFICIENT = "insufficient_pairs"

METRICS = ("bleu", "chrf", "chrfpp")
METRIC_LABELS = {"bleu": "BLEU", "chrf": "chrF", "chrfpp": "chrF++"}


@dataclass(frozen=True)
class Pair:
    item_id: str
    index: int  # bullet index; 0 for names
    product_type: str
    brand: str | None
    en: str
    tr: str
    shape: str


@dataclass
class PairSet:
    names: list[Pair]
    bullets: list[Pair]
    # Profile-equivalent name pairs before the eval's own filters (truncation, empty after the
    # Amazon Brand phrase rule); equals the profile's "EN/TR name pairs available".
    name_pairs_before_filters: int
    dropped: Counter[str] = field(default_factory=Counter)


@dataclass(frozen=True)
class _View:
    """The fields of one ABO record that pairing needs (whole records would cost GBs of RAM)."""

    product_type: str | None
    en_name: str | None
    tr_name: str | None
    en_bullets: tuple[str, ...]
    tr_bullets: tuple[str, ...]
    brand: str | None  # the English brand value
    any_brand: str | None  # the first brand value in any language


@dataclass(frozen=True)
class _Best:
    key: tuple[Any, ...]
    view: _View


def _clean_bullet(value: str) -> str | None:
    text = clean.clean_text(value)
    return None if text is None else clean.clean_text(clean.strip_amazon_brand(text))


def _view(record: abo.Record) -> _View:
    return _View(
        product_type=abo.product_type(record),
        en_name=abo.english_value(record, "item_name"),
        tr_name=next((v for v in abo.tr_values(record, "item_name") if clean.clean_text(v)), None),
        en_bullets=tuple(abo.english_values(record, "bullet_point")),
        tr_bullets=tuple(abo.tr_values(record, "bullet_point")),
        brand=abo.english_value(record, "brand"),
        any_brand=next(
            (
                v
                for e in record.get("brand", [])
                if isinstance(e, dict) and isinstance(v := e.get("value"), str) and v.strip()
            ),
            None,
        )
        if isinstance(record.get("brand"), list)
        else None,
    )


def _pair_brand(en_view: _View, tr_view: _View, item_brand: str | None) -> str | None:
    """The pair's brand, so names exercise the brand-detach path: the English brand of the pair's
    record, else the item's English brand from any of its records (smallest pair rank), else
    the first brand value of either record in any language.
    tr_TR records rarely carry an English brand value."""
    candidates = (
        en_view.brand,
        item_brand,
        tr_view.any_brand,
        en_view.any_brand,
    )
    return next((b for c in candidates if (b := clean.clean_brand(c))), None)


def collect_pairs(records: Iterable[abo.Record]) -> PairSet:
    """EN/TR name and bullet pairs (module docstring); independent of the input order."""
    english_best: dict[str, _Best] = {}
    english_brand: dict[str, tuple[str, str]] = {}  # item -> (pair rank, English brand)
    tr_best: dict[str, _Best] = {}
    for record in records:
        item = abo.item_id(record) or ""
        en_tag = abo.english_tag(record, "item_name")
        en_name = clean.clean_text(abo.english_value(record, "item_name"))
        tr_name = next(
            (t for v in abo.tr_values(record, "item_name") if (t := clean.clean_text(v))), None
        )
        if en_name is None and tr_name is None:
            continue
        rank = profile.pair_rank(record)
        en_brand = clean.clean_brand(abo.english_value(record, "brand"))
        if en_brand is not None and (item not in english_brand or rank < english_brand[item][0]):
            english_brand[item] = (rank, en_brand)
        tag_rank = abo.english_rank(en_tag) if en_tag is not None else None
        view: _View | None = None
        if en_name is not None and tag_rank is not None:
            key = (*tag_rank, rank)
            if item not in english_best or key < english_best[item].key:
                view = _view(record)
                english_best[item] = _Best(key, view)
        if tr_name is not None:
            key = (0 if en_name is not None else 1, rank)
            if item not in tr_best or key < tr_best[item].key:
                tr_best[item] = _Best(key, view or _view(record))

    result = PairSet([], [], 0)
    for item in sorted(tr_best):
        tr_view = tr_best[item].view
        same = tr_best[item].key[0] == 0
        if same:
            en_view = tr_view
        elif (en_best := english_best.get(item)) is not None:
            en_view = en_best.view
        else:
            result.dropped["tr_without_english"] += 1
            continue
        shape = SAME_RECORD if same else CROSS_RECORD
        product_type = tr_view.product_type or en_view.product_type or "(none)"
        brand_value = _pair_brand(en_view, tr_view, english_brand.get(item, (None, None))[1])
        _add_name(result, item, en_view, tr_view, product_type, brand_value, shape)
        _add_bullets(result, item, en_view, tr_view, product_type, brand_value, shape)
    return result


def _add_name(
    result: PairSet,
    item: str,
    en_view: _View,
    tr_view: _View,
    product_type: str,
    brand_value: str | None,
    shape: str,
) -> None:
    en_raw, tr_raw = en_view.en_name, tr_view.tr_name
    if clean.clean_text(en_raw) == clean.clean_text(tr_raw):
        result.dropped["name_identical"] += 1
        return
    result.name_pairs_before_filters += 1
    en, tr = clean.full_name(en_raw), clean.full_name(tr_raw)
    if en is None or tr is None:
        result.dropped["name_empty_after_cleaning"] += 1
    elif len(en) > clean.NAME_MAX or len(tr) > clean.NAME_MAX:
        result.dropped["name_would_be_truncated"] += 1
    elif en == tr:
        result.dropped["name_identical"] += 1
    else:
        result.names.append(Pair(item, 0, product_type, brand_value, en, tr, shape))


def _add_bullets(
    result: PairSet,
    item: str,
    en_view: _View,
    tr_view: _View,
    product_type: str,
    brand_value: str | None,
    shape: str,
) -> None:
    en_bullets, tr_bullets = en_view.en_bullets, tr_view.tr_bullets
    if not en_bullets or not tr_bullets:
        return
    if len(en_bullets) != len(tr_bullets):
        result.dropped["bullet_lists_unaligned"] += 1
        return
    for index, (en_raw, tr_raw) in enumerate(zip(en_bullets, tr_bullets, strict=True)):
        en, tr = _clean_bullet(en_raw), _clean_bullet(tr_raw)
        if en is None or tr is None or clean.is_brand_tagline(en) or clean.is_provenance_only(en):
            result.dropped["bullet_empty_or_tagline"] += 1
        elif len(en) > clean.BULLET_MAX or len(tr) > clean.BULLET_MAX:
            result.dropped["bullet_would_be_truncated"] += 1
        elif en == tr:
            result.dropped["bullet_identical"] += 1
        else:
            result.bullets.append(Pair(item, index, product_type, brand_value, en, tr, shape))


def _rank(*parts: object) -> str:
    return hashlib.sha256(":".join(map(str, (EVAL_VERSION, *parts))).encode("utf-8")).hexdigest()


def name_rank(pair: Pair) -> tuple[str, str]:
    return (_rank(pair.item_id), pair.item_id)


def bullet_rank(pair: Pair) -> tuple[str, str, int]:
    return (_rank(pair.item_id, "bullet", pair.index), pair.item_id, pair.index)


def sample(pairs: PairSet) -> tuple[list[Pair], list[Pair]]:
    """The seeded sample: the best-ranked names and bullets (never a random pick)."""
    return (
        sorted(pairs.names, key=name_rank)[:MAX_NAMES],
        sorted(pairs.bullets, key=bullet_rank)[:MAX_BULLETS],
    )


# --- translation and metrics ----------------------------------------------------------------------


def translate_names(pairs: Sequence[Pair], translator: SegmentTranslator) -> list[str]:
    """Names are translated like in the seed: a leading brand stays verbatim (``mt.brand``)."""
    parts = [brand.split_name(p.en, p.brand) for p in pairs]
    segments = sorted({p.remainder for p in parts if p.remainder})
    results = dict(zip(segments, translator.translate(segments), strict=True))
    return [p.join(results[p.remainder].tr) if p.remainder else p.prefix for p in parts]


def translate_bullets(pairs: Sequence[Pair], translator: SegmentTranslator) -> list[str]:
    segments = sorted({p.en for p in pairs})
    results = dict(zip(segments, translator.translate(segments), strict=True))
    return [results[p.en].tr for p in pairs]


def fixed(value: float | Decimal) -> str:
    """Two decimals, half-even, as a fixed-point string (never locale formatting)."""
    exact = value if isinstance(value, Decimal) else Decimal(repr(float(value)))
    return format(exact.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN), "f")


def score(hypotheses: Sequence[str], references: Sequence[str]) -> dict[str, dict[str, str]]:
    """BLEU, chrF and chrF++ with a 1,000-sample bootstrap 95% CI and signatures."""
    from sacrebleu.metrics.bleu import BLEU
    from sacrebleu.metrics.chrf import CHRF

    out: dict[str, dict[str, str]] = {}
    for key, metric in (("bleu", BLEU()), ("chrf", CHRF()), ("chrfpp", CHRF(word_order=2))):
        result = metric.corpus_score(list(hypotheses), [list(references)], n_bootstrap=N_BOOTSTRAP)
        mean = Decimal(repr(float(result._mean)))
        half = Decimal(repr(float(result._ci)))
        out[key] = {
            "score": fixed(result.score),
            "mean": fixed(mean),
            "ciLow": fixed(mean - half),
            "ciHigh": fixed(mean + half),
            "signature": metric.get_signature().format(),
        }
    return out


@dataclass
class UnitResult:
    pairs: list[Pair]
    hypotheses: list[str]
    mt: dict[str, dict[str, str]]
    identity: dict[str, dict[str, str]]


@dataclass
class EvalResult:
    status: str
    pair_set: PairSet
    translator: dict[str, Any]
    seed_qa: Mapping[str, Any] | None
    names: UnitResult | None = None
    bullets: UnitResult | None = None
    sample_outcomes: dict[str, int] = field(default_factory=dict)

    @property
    def floor(self) -> dict[str, Any] | None:
        """The smoke floor on bullets (ADR-0011 amendment); names are report-only.

        None when there are too few name pairs (no metrics at all). Without any bullet pair the
        floor cannot be checked and fails.
        """
        if self.names is None:
            return None
        base: dict[str, Any] = {
            "unit": FLOOR_UNIT,
            "metric": "chrF",
            "margin": fixed(SMOKE_MARGIN),
            "reportOnly": list(REPORT_ONLY_UNITS),
        }
        if self.bullets is None:
            return {**base, "mt": None, "identity": None, "difference": None, "passed": False}
        mt = Decimal(self.bullets.mt["chrf"]["score"])
        identity = Decimal(self.bullets.identity["chrf"]["score"])
        return {
            **base,
            "mt": fixed(mt),
            "identity": fixed(identity),
            "difference": fixed(mt - identity),
            "passed": mt - identity >= SMOKE_MARGIN,
        }


def evaluate(
    pair_set: PairSet,
    translator: SegmentTranslator,
    *,
    seed_qa: Mapping[str, Any] | None,
) -> EvalResult:
    """Sample, translate, score and apply the gate (module docstring)."""
    if len(pair_set.names) < MIN_NAME_PAIRS:
        return EvalResult(STATUS_INSUFFICIENT, pair_set, translator.describe(), seed_qa)
    names, bullets = sample(pair_set)
    before = Counter(translator.stats.outcomes)
    name_hyps = translate_names(names, translator)
    bullet_hyps = translate_bullets(bullets, translator) if bullets else []
    result = EvalResult(
        STATUS_OK,
        pair_set,
        translator.describe(),
        seed_qa,
        names=_unit(names, name_hyps),
        bullets=_unit(bullets, bullet_hyps) if bullets else None,
        sample_outcomes=dict(sorted((Counter(translator.stats.outcomes) - before).items())),
    )
    floor = result.floor
    if floor is not None and not floor["passed"]:
        result.status = STATUS_FLOOR_FAILED
    return result


def _unit(pairs: list[Pair], hypotheses: list[str]) -> UnitResult:
    references = [p.tr for p in pairs]
    return UnitResult(
        pairs,
        hypotheses,
        mt=score(hypotheses, references),
        identity=score([p.en for p in pairs], references),
    )


# --- output ---------------------------------------------------------------------------------------


def _mix(pairs: Sequence[Pair]) -> dict[str, int]:
    counts = Counter(p.product_type for p in pairs)
    return dict(sorted(counts.items(), key=lambda kv: (-kv[1], kv[0])))


def brand_preservation(unit: UnitResult) -> dict[str, int]:
    """Sample names whose English text contains the brand (case and the brand's trailing
    punctuation ignored, like ``mt.brand``), how many of them start with it (the brand-detach
    path), and how many MT outputs keep it."""
    with_brand: list[tuple[str, Pair, str]] = []
    for p, h in zip(unit.pairs, unit.hypotheses, strict=True):
        core = (p.brand or "").rstrip(brand.BRAND_TRAILING).casefold()
        if core and core in p.en.casefold():
            with_brand.append((core, p, h))
    return {
        "namesWithBrand": len(with_brand),
        "brandPrefixed": sum(1 for _, p, _ in with_brand if brand.split_name(p.en, p.brand).prefix),
        "brandKept": sum(1 for core, _, h in with_brand if core in h.casefold()),
    }


def metrics_json(result: EvalResult) -> dict[str, Any]:
    ps = result.pair_set
    out: dict[str, Any] = {
        "evalVersion": EVAL_VERSION,
        "status": result.status,
        "pairs": {
            "names": {
                "beforeFilters": ps.name_pairs_before_filters,
                "available": len(ps.names),
                "sampled": len(result.names.pairs) if result.names else 0,
                "shapes": dict(sorted(Counter(p.shape for p in ps.names).items())),
            },
            "bullets": {
                "available": len(ps.bullets),
                "sampled": len(result.bullets.pairs) if result.bullets else 0,
            },
            "dropped": dict(sorted(ps.dropped.items())),
            "minimumNamePairs": MIN_NAME_PAIRS,
        },
        "translator": result.translator,
    }
    units: dict[str, Any] = {}
    for key, unit in ((NAME, result.names), (BULLET, result.bullets)):
        if unit is not None:
            units[key] = {
                "role": "smokeFloor" if key == FLOOR_UNIT else "reportOnly",
                "mt": unit.mt,
                "identity": unit.identity,
                "productTypes": _mix(unit.pairs),
            }
    if units:
        out["units"] = units
        out["context"] = {"flores101DevtestModelCard": FLORES101}
    if result.floor is not None:
        out["smokeFloor"] = result.floor
    qa: dict[str, Any] = {}
    if result.seed_qa is not None:
        qa["seed"] = dict(result.seed_qa)
    if result.names is not None:
        qa["sampleOutcomes"] = result.sample_outcomes
        qa["brandPreservation"] = brand_preservation(result.names)
    if qa:
        out["qa"] = qa
    return out


def _cell(text: str) -> str:
    return text.replace("\\", "\\\\").replace("|", "\\|")


def _table(
    header: Sequence[str], rows: Iterable[Sequence[str]], numeric: Sequence[bool]
) -> list[str]:
    lines = [
        "| " + " | ".join(header) + " |",
        "|" + "|".join("---:" if n else "---" for n in numeric) + "|",
    ]
    lines += ["| " + " | ".join(_cell(c) for c in row) + " |" for row in rows]
    return lines


def _metric_rows(unit: UnitResult) -> list[list[str]]:
    rows = []
    for system, scores in (
        ("MT (opus-mt-tc-big-en-tr, int8)", unit.mt),
        ("identity baseline", unit.identity),
    ):
        for metric in METRICS:
            s = scores[metric]
            rows.append([system, METRIC_LABELS[metric], s["score"], f"{s['ciLow']}–{s['ciHigh']}"])
    return rows


HEADER = [
    "# MT evaluation: OPUS-MT EN→TR against ABO's native tr_TR listings",
    "",
    "Generated by `python -m anc_data eval` (ADR-0011). Do not edit by hand.",
    "",
    "This report quotes Amazon Berkeley Objects listing text (© Amazon.com, CC BY 4.0,",
    "modified); see [`data/seed/NOTICE.md`](../../seed/NOTICE.md) for the attribution and the",
    "list of modifications. Not affiliated with or endorsed by Amazon.",
    "",
    "**Reference caveat:** ABO's native Turkish text itself often looks machine-translated and",
    "is sometimes inconsistent (ADR-0003), so it is a noisy reference: the scores below are a",
    "relative signal (MT vs the identity baseline), not an absolute quality claim.",
    "",
]


def render_report(result: EvalResult) -> str:
    metrics = metrics_json(result)
    ps = result.pair_set
    lines = list(HEADER)
    lines += ["## Status", ""]
    if result.status == STATUS_INSUFFICIENT:
        lines += [
            f"**insufficient pairs**: {len(ps.names)} usable name pairs, below the minimum of "
            f"{MIN_NAME_PAIRS}. No metrics and no smoke floor; the owner decides how to proceed "
            "(ADR-0011).",
            "",
        ]
    else:
        floor = result.floor or {}
        verdict = "passed" if floor.get("passed") else "FAILED"
        lines += [
            f"Smoke floor ({floor.get('metric')} on {floor.get('unit')}: MT ≥ identity + "
            f"{floor.get('margin')}): **{verdict}** (MT {floor.get('mt')}, identity "
            f"{floor.get('identity')}, difference {floor.get('difference')}).",
            "",
            "Names are **report-only** (ADR-0011 amendment, 2026-12-10): ABO's native tr_TR",
            "names are often not translations of the English name and are brand/model-code heavy,",
            "which inflates the identity baseline. Their scores and CIs are reported below but do",
            "not gate.",
            "",
        ]
    lines += ["## Pairs", ""]
    pair_rows = [
        [
            "name pairs (profile pairing, before the eval filters)",
            str(ps.name_pairs_before_filters),
        ],
        ["usable name pairs", str(len(ps.names))],
        ["usable bullet pairs", str(len(ps.bullets))],
        ["sampled names", str(metrics["pairs"]["names"]["sampled"])],
        ["sampled bullets", str(metrics["pairs"]["bullets"]["sampled"])],
    ]
    pair_rows += [
        [f"name pairs, {k}", str(v)] for k, v in metrics["pairs"]["names"]["shapes"].items()
    ]
    pair_rows += [[f"dropped: {k}", str(v)] for k, v in metrics["pairs"]["dropped"].items()]
    lines += _table(["Measure", "Count"], pair_rows, [False, True])
    lines += [
        "",
        f'Sample: the best-ranked pairs by `sha256("{EVAL_VERSION}:" + item_id)` (bullets: '
        f'`+ ":bullet:" + index`), at most {MAX_NAMES} names and {MAX_BULLETS} bullets. Pairs are '
        "cleaned like the seed but never cut: a pair the seed caps would truncate is dropped.",
        "",
    ]
    if result.names is not None:
        lines += ["## Scores", ""]
        for title, unit in (("Names", result.names), ("Bullets", result.bullets)):
            if unit is None:
                continue
            role = "smoke floor" if title.casefold() == FLOOR_UNIT else "report-only"
            lines += [f"### {title} ({len(unit.pairs)} pairs, {role})", ""]
            lines += _table(
                ["System", "Metric", "Score", "95% CI (bootstrap mean ± half-width)"],
                _metric_rows(unit),
                [False, False, True, False],
            )
            lines += [""]
        lines += [
            "The 95% CI is sacrebleu's bootstrap estimate (1,000 resamples, default seed): the "
            "bootstrap mean ± half the width of its 2.5–97.5 percentile range, symmetric and "
            "centred on the bootstrap mean, not on the corpus score.",
            "",
            "Context: the model card reports BLEU "
            f"{FLORES101['bleu']} / chrF {FLORES101['chrf']} on FLORES-101 devtest (eng-tur, clean "
            "news-style text, fp32), not comparable with the noisy product-text reference above.",
            "",
            "Signatures:",
            "",
        ]
        signatures = sorted({s["signature"] for s in result.names.mt.values()})
        lines += [f"- `{s}`" for s in signatures]
        lines += ["", "## Product-type mix of the sample", ""]
        for title, unit in (("Names", result.names), ("Bullets", result.bullets)):
            if unit is None:
                continue
            lines += [f"{title}:", ""]
            lines += _table(
                ["Product type", "Pairs"],
                [[k, str(v)] for k, v in _mix(unit.pairs).items()],
                [False, True],
            )
            lines += [""]
        lines += ["## QA counters", ""]
        qa_rows: list[list[str]] = []
        if result.seed_qa is not None:
            seed = result.seed_qa
            qa_rows += [["seed: unique segments", str(seed.get("segments", ""))]]
            qa_rows += [
                [f"seed: outcome {k}", str(v)] for k, v in dict(seed.get("outcomes", {})).items()
            ]
            qa_rows += [
                [f"seed: first-pass flag {k}", str(v)]
                for k, v in dict(seed.get("firstPassFlags", {})).items()
            ]
            qa_rows += [
                [
                    "seed: names with a detached brand prefix",
                    str(seed.get("brandPrefixedNames", "")),
                ]
            ]
        qa_rows += [
            [f"eval sample: outcome {k}", str(v)] for k, v in result.sample_outcomes.items()
        ]
        kept = brand_preservation(result.names)
        qa_rows += [
            ["eval sample: names containing their brand", str(kept["namesWithBrand"])],
            ["... starting with it (brand prefix detached)", str(kept["brandPrefixed"])],
            ["... whose MT output keeps the brand", str(kept["brandKept"])],
        ]
        lines += _table(["Counter", "Count"], qa_rows, [False, True])
        lines += [
            "",
            "Outcomes: `ok` (no QA flag), `retried` (flagged, clean after one retry), `flagged` "
            "(flags left after the retry, or a lost out-of-vocabulary symbol), `fallback_en` "
            "(empty twice, or digits still wrong after the retry: English kept).",
            "",
            *_known_limits(result.seed_qa),
            f"## {EXAMPLES} side-by-side examples (names)",
            "",
            f"The {EXAMPLES} best-ranked name pairs of the sample (same hash rank; never a random "
            "pick).",
            "",
        ]
        rows = [
            [str(i), p.product_type, p.en, h, p.tr]
            for i, (p, h) in enumerate(
                zip(result.names.pairs[:EXAMPLES], result.names.hypotheses[:EXAMPLES], strict=True),
                start=1,
            )
        ]
        lines += _table(
            ["#", "Type", "English", "MT", "Native tr_TR"], rows, [True, False, False, False, False]
        )
        lines += [""]
    lines += ["## Model", ""]
    lines += _table(
        ["Field", "Value"],
        [[k, _plain(v)] for k, v in sorted(result.translator.items())],
        [False, False],
    )
    lines += [""]
    return "\n".join(lines)


def _known_limits(seed: Mapping[str, Any] | None) -> list[str]:
    """The seed's artefact classes: what the post-cache rules did and what the final text still
    shows (``translation.knownLimits`` measures the text, never a rule's own claim)."""
    if seed is None:
        return []
    post = dict(seed.get("postCache", {}))
    left = dict(seed.get("knownLimits", {}))
    strict = seed.get("brandPrefixedNamesStrictMatch", "")
    relaxed = seed.get("brandPrefixedNames", "")

    def n(key: str) -> str:
        return str(left.get(key, ""))

    rows = [
        [
            "wrong numbers (digit runs differ from the source)",
            f"{post.get('digits_fallback', 0)} flagged segments kept in English (`fallback_en`)",
            n("digitMismatch"),
        ],
        [
            "`<n> by <n>` dimensions (the model dropped `by`)",
            f"{post.get('by_to_x', 0)} given to the model as `<n> x <n>`",
            f"{n('byLeftUntouched')} left on purpose (years, `by 3M`)",
        ],
        [
            "`%` spacing (`% 100`, `dayanıklı% 100`)",
            f"{post.get('percent_spacing', 0)} respaced to `%100`",
            f"{n('percentAfterNumber')} keep the English `100%` order",
        ],
        [
            'inch mark detached from its number (`18 "`)',
            f"{post.get('inch_marks', 0)} reattached",
            n("inchDetached"),
        ],
        [
            'inch mark glued to a word (`18"altın`)',
            'a space before words; a single dimension letter stays glued (`82"W`)',
            n("inchGluedToWord"),
        ],
        [
            'space before a dimension letter (`0.28" W` for `0.28"W`)',
            "accepted, not changed",
            n("inchSpaceBeforeDimensionLetter"),
        ],
        [
            "curly or double-prime inch marks in the source (`12”`, `12″`)",
            "recognised by the inch rule",
            f"{n('inchCurlySource')} segments (informational)",
        ],
        [
            "degree spacing (`60 °C'ye` for `60°C`)",
            "standard Turkish typography, not changed",
            n("degreeSpaced"),
        ],
        [
            "out-of-vocabulary symbol lost (`unk_mismatch`)",
            "counted as `flagged`",
            n("unkMismatch"),
        ],
        [
            "brand prefix translated (`find.` -> `Bul`)",
            f"names with a kept brand prefix: {strict} -> {relaxed} (relaxed brand match)",
            f"{n('brandlessFindNames')} names without a brand value (nothing to detach)",
        ],
        [
            "brand inside a name, not at its start (`… by Stone & Beam`)",
            "not corrected",
            f"{n('brandInsideNameLost')} names",
        ],
        [
            "brand inside a bullet (`Mama Bear` -> `Anne Ayı`)",
            "not corrected",
            f"{n('brandLostInHighlights')} highlight instances",
        ],
    ]
    return [
        "## Known limits",
        "",
        "Artefact classes in the seed's Turkish text, the deterministic post-cache rule that "
        "handles each, and what the final text still shows. Counts are unique segments unless "
        "stated; the brand rows count products' names and highlight instances.",
        "",
        *_table(["Artefact", "Handled", "Left"], rows, [False, False, False]),
        "",
    ]


def _plain(value: Any) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}={_plain(v)}" for k, v in sorted(value.items()))
    if isinstance(value, list):
        return "[" + ", ".join(_plain(v) for v in value) + "]"
    return str(value)
