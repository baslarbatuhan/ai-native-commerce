"""Post-cache rules (``translate.finalize``) and the MT input rule (``translate.mt_source``).

The real cases come from the first full OPUS-MT run (the QA review of PR #20). Every rule runs
after the cache, so the cache never changes; ``mt_source`` changes the cache key, so only the
segments it rewrites are translated again.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from mt_stubs import StubEngine, settings, turkish

from anc_data import assemble
from anc_data.clean import clean_text
from anc_data.mt import qa, translate
from anc_data.mt.cache import Entry, TranslationCache
from anc_data.mt.translate import Translated, finalize, mt_source, postprocess_tr

FLAGGED = translate.FLAGGED


# --- S1: wrong numbers after the retry fall back to English -------------------------------------


@pytest.mark.parametrize(
    ("segment", "wrong"),
    [
        # 60⁰C: the superscript zero was read as a digit (the EN clean rule fixes the input too).
        (
            "Machine wash similar colours up to 60⁰C",
            "Benzer renklerde makine yıkama (600C'ye kadar)",
        ),
        ('7.625" Diameter x 6.5" H', '7.225" Çap x 6,5 "H'),
        (
            "Contains mini versions: Triple-Peptide Eye Cream (0.10oz), Serum (0.5oz)",
            "Mini versiyonlarını içerir: Triple-Peptide Eye Cream (10.10oz), Serum (5,0oz)",
        ),
        ("Measures 35 by 35 by 35 cm", "Ölçüler 3535 cm"),
        (
            "The Long Roof models (40-046-345801-00, & 40-048-345501-00) are designed to fit",
            "Uzun Çatı modelleri (40-046-345801-00, & 40-048-345001-00) uyacak şekilde",
        ),
        # B07D57C6Q8: the model dropped "Essentials Anti-burst Exercise Ball 65 cm 75 cm ...".
        (
            "Essentials Anti-burst Exercise Ball 65 cm 75 cm Fitness Ball with Ball Pump Pezzi "
            "Ball for Yoga Pilates Balance Exercise Core Training Maximum Load 500 kg, 75cm",
            "Yoga Pilates Denge Egzersiz Çekirdek Eğitim Maksimum Yük 500 kg, 75 cm",
        ),
        (
            "Made from 100% polyester microfibre (85 g/m²).",
            "% 100 polyester mikrofibre (85 g / m2)",
        ),
    ],
)
def test_digits_still_wrong_after_the_retry_fall_back_to_english(segment: str, wrong: str) -> None:
    result = finalize(segment, Entry(wrong, FLAGGED, (qa.DIGITS,)))
    assert result.outcome == translate.FALLBACK_EN
    assert result.tr == segment  # the original English, not the MT input
    assert translate.DIGITS_FALLBACK in result.checks


def test_a_flagged_result_with_correct_digits_is_kept() -> None:
    result = finalize(
        "Part 40-048-345501-00 for the lid",
        Entry("Kapak için 40-048-345501-00 parça kapak kapak kapak", FLAGGED, (qa.REPETITION,)),
    )
    assert result.outcome == FLAGGED
    assert result.tr.startswith("Kapak için 40-048-345501-00")


def test_ok_and_retried_results_are_never_moved() -> None:
    for outcome in (translate.OK, translate.RETRIED):
        result = finalize("Set of 2 chairs", Entry("2'li sandalye seti", outcome, ()))
        assert (result.tr, result.outcome) == ("2'li sandalye seti", outcome)


def test_a_cached_fallback_returns_the_original_segment() -> None:
    segment = "Measures 35 by 35 cm"
    result = finalize(segment, Entry(mt_source(segment), translate.FALLBACK_EN, (qa.EMPTY,)))
    assert (result.tr, result.outcome) == (segment, translate.FALLBACK_EN)


def test_superscript_zero_degree_is_cleaned_on_the_english_side() -> None:
    assert clean_text("Wash at 60⁰C or 140⁰F") == "Wash at 60°C or 140°F"
    assert clean_text("x⁰Celsius") == "x⁰Celsius"  # only a unit letter on its own
    assert clean_text(clean_text("60⁰C")) == "60°C"


# --- S2: MT input rule ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("segment", "source"),
    [
        ("Measures 35 by 35 by 35 cm", "Measures 35 x 35 x 35 cm"),
        ("Rug, 1.5 by 2.25 m", "Rug, 1.5 x 2.25 m"),
        ("Made by 3 artisans", "Made by 3 artisans"),  # needs a number on both sides
        ("Stand-by 24 hours", "Stand-by 24 hours"),
    ],
)
def test_number_by_number_becomes_x_for_the_model(segment: str, source: str) -> None:
    assert mt_source(segment) == source


def test_only_rewritten_segments_miss_the_cache(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "tm.sqlite3")
    mt = settings()
    cache.put_many("fp", {"Measures 35 by 35 cm": Entry("Ölçüler 3535 cm", FLAGGED, (qa.DIGITS,))})
    cache.put_many("fp", {"Solid wood": Entry("Masif ahşap", translate.OK, ())})
    engine = StubEngine(mt)
    translator = translate.QaTranslator(
        lambda: engine, mt, fingerprint="fp", description={"kind": "stub"}, cache=cache
    )
    by, wood = translator.translate(["Measures 35 by 35 cm", "Solid wood"])
    assert engine.translated == ["Measures 35 x 35 cm"]  # the old "by" entry is never read
    assert by == Translated(turkish("Measures 35 x 35 cm"), translate.OK, (), (translate.BY_TO_X,))
    assert wood.tr == "Masif ahşap"


# --- S2: Turkish-side spacing --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("source", "tr", "fixed", "rules"),
    [
        ("blocks 99% of UV rays", "UV ışınlarının% 99", "UV ışınlarının %99", ("percent_spacing",)),
        ("100% Linen", "% 100 Keten", "%100 Keten", ("percent_spacing",)),
        ("(100% cotton)", "(% 100 pamuk)", "(%100 pamuk)", ("percent_spacing",)),
        ("100% cotton", "%100 pamuk", "%100 pamuk", ()),
        ('82"W', '82 "W', '82"W', ("inch_marks",)),
        ('Necklace, 18"', 'Kolye, 18 "', 'Kolye, 18"', ("inch_marks",)),
        ('20" x 30" frame', '20 "x 30" çerçeve', '20" x 30" çerçeve', ("inch_marks",)),
        (
            'a "classic" look, 5 pieces',
            '5 "klasik" parça',
            '5 "klasik" parça',
            (),
        ),  # no \d" in source
    ],
)
def test_turkish_spacing_rules(source: str, tr: str, fixed: str, rules: tuple[str, ...]) -> None:
    assert postprocess_tr(source, tr) == (fixed, rules)
    assert postprocess_tr(source, fixed) == (fixed, ())  # idempotent


def test_spacing_rules_apply_to_cached_results_at_read_time() -> None:
    result = finalize("blocks 99% of UV rays", Entry("UV ışınlarının% 99", translate.OK, ()))
    assert (result.tr, result.outcome, result.checks) == (
        "UV ışınlarının %99",
        translate.OK,
        (translate.PERCENT_SPACING,),
    )


# --- N3: lost out-of-vocabulary symbols ----------------------------------------------------------


def test_a_lost_unknown_symbol_is_flagged() -> None:
    entry = Entry("Makinede 30 C'de yıkanabilir", translate.OK, ())
    result = finalize("Machine washable at 30 °C", entry, unknowns=("°",))
    assert result.outcome == FLAGGED
    assert translate.UNK_MISMATCH in result.checks
    kept = finalize(
        "Machine washable at 30 °C",
        Entry("Makinede 30 °C'de yıkanabilir", translate.OK, ()),
        unknowns=("°",),
    )
    assert (kept.outcome, kept.checks) == (translate.OK, ())


def test_unknown_mismatch_counts_each_piece() -> None:
    assert qa.unknown_mismatch("a ® b", ["®", "®"])
    assert not qa.unknown_mismatch("a ® b ®", ["®", "®"])
    assert not qa.unknown_mismatch("anything", [])
    assert not qa.unknown_mismatch("Modern çiftlik evi dekoru", ["é"])  # "décor" -> "dekor"


def test_unknown_pieces_reach_finalize_through_the_translator() -> None:
    mt = settings()
    translator = translate.QaTranslator(
        lambda: StubEngine(mt, first=lambda s: "30 C"),
        mt,
        fingerprint="fp",
        description={"kind": "stub"},
        unknown_pieces=lambda text: ["°"] if "°" in text else [],
    )
    (result,) = translator.translate(["30 °C"])
    assert result.outcome == FLAGGED and translate.UNK_MISMATCH in result.checks


# --- N4: run stats count unique segments ---------------------------------------------------------


def test_requested_and_outcomes_count_unique_segments_across_calls() -> None:
    mt = settings()
    translator = translate.QaTranslator(
        lambda: StubEngine(mt), mt, fingerprint="fp", description={"kind": "stub"}
    )
    translator.translate(["a", "b", "a"])
    translator.translate(["b", "c"])
    assert translator.stats.requested == 3
    assert translator.stats.outcomes == {translate.OK: 3}
    assert translator.stats.misses == 3


# --- known limits in the manifest ----------------------------------------------------------------


def test_artefacts_left_counts_what_the_rules_did_not_fix() -> None:
    results = {
        "blocks 99% of UV rays": Translated("UV ışınlarının %99", translate.OK, ()),
        "100% Linen": Translated("% 100 Keten", translate.OK, ()),  # (rule bypassed)
        '82"W': Translated('82 "W', translate.OK, ()),
        "Set of 2": Translated("3'lü set", translate.OK, ()),
        "Measures 35 by 35 cm": Translated("Measures 35 by 35 cm", translate.FALLBACK_EN, ()),
        "30 °C": Translated("30 C", translate.FLAGGED, (), (translate.UNK_MISMATCH,)),
    }
    assert assemble.artefacts_left(results) == {
        "byChains": 0,  # the fallback is English and never counts
        "digitMismatch": 1,
        "inchMarks": 1,
        "percentSpacing": 1,
        "unkMismatch": 1,
    }


def test_brand_losses_count_names_and_highlights_that_lost_the_brand() -> None:
    document = {
        "products": [
            {
                "brand": "find.",
                "name": {"en": "FIND Women's Sandals", "tr": "BUL Kadın Sandalet"},
                "highlights": {
                    "en": ["By find. for you", "Soft sole"],
                    "tr": ["Sizin için bul", "Yumuşak taban"],
                },
            },
            {
                "brand": "Mama Bear",
                "name": {"en": "Mama Bear Wipes", "tr": "Mama Bear Mendil"},
                "highlights": {"en": ["Mama Bear quality"], "tr": ["Anne Ayı kalitesi"]},
            },
            {"name": {"en": "No brand here", "tr": "Marka yok"}},
        ]
    }
    assert assemble.brand_losses(document) == {"brandLostInNames": 1, "brandLostInHighlights": 2}
