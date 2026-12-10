"""MT pieces without a model: adapter (stub ``translate_batch``), model setup, QA, brand, cache,
the QA/retry/fallback translator and peak memory."""

from __future__ import annotations

import ast
import json
import sqlite3
import sys
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

import pytest
from mt_stubs import (
    SpaceTokenizer,
    StubBatchTranslator,
    StubEngine,
    copy_like_the_model,
    never_called,
    settings,
    turkish,
)

from anc_data.config import ModelSource, SourceFile
from anc_data.mt import brand, ct2_adapter, memory, model, qa, translate
from anc_data.mt.cache import Entry, TranslationCache
from anc_data.mt.translate import Translated

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "anc_data"
SETTINGS = settings()
QA = SETTINGS.qa


# --- the adapter boundary -------------------------------------------------------------------------


def _imported_modules(path: Path) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_bytes().decode("utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name.split(".")[0] for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module.split(".")[0])
    return names


def test_only_the_adapter_imports_ctranslate2_and_sentencepiece() -> None:
    importers = sorted(
        str(p.relative_to(PACKAGE)).replace("\\", "/")
        for p in PACKAGE.rglob("*.py")
        if {"ctranslate2", "sentencepiece"} & _imported_modules(p)
    )
    assert importers == ["mt/ct2_adapter.py"]


def test_model_module_reaches_the_converter_only_through_the_adapter() -> None:
    imported = _imported_modules(PACKAGE / "mt" / "model.py")
    assert "ctranslate2" not in imported
    source = (PACKAGE / "mt" / "model.py").read_bytes().decode("utf-8")
    assert "ct2_adapter.convert_opus_mt" in source


def test_no_torch_or_transformers_anywhere() -> None:
    for path in PACKAGE.rglob("*.py"):
        assert not {"torch", "transformers"} & _imported_modules(path), path


# --- Ct2Engine with stubs -------------------------------------------------------------------------


def test_round_trip_through_the_adapter() -> None:
    stub = StubBatchTranslator()
    engine = ct2_adapter.Ct2Engine(stub, SpaceTokenizer())
    out = engine.translate(["Hello  wide   world", "Machine washable at 30 °C."], SETTINGS.decoding)
    # The stub model returns "<unk>" for the out-of-vocabulary "°" (like the real one); the engine
    # copies the source piece back, so the round trip gives the text back instead of a "⁇".
    assert any("<unk>" in copy_like_the_model(tokens) for batch in stub.batches for tokens in batch)
    assert [o.text for o in out] == ["Hello wide world", "Machine washable at 30 °C."]
    assert [o.source_tokens for o in out] == [3, 7]
    assert [o.target_tokens for o in out] == [3, 7]


def test_the_engine_normalizes_its_input_like_preprocess_sh() -> None:
    stub = StubBatchTranslator()
    engine = ct2_adapter.Ct2Engine(stub, SpaceTokenizer())
    fullwidth = chr(0xFF08) + "x" + chr(0xFF09) + chr(0xFF11) + chr(0xFF12) + chr(0xFF05)
    out = engine.translate([f"Women’s “classic” {fullwidth}"], SETTINGS.decoding)
    assert stub.batches == [[["▁Women's", '▁"classic"', "▁(x)12%"]]]  # what the model saw
    assert [o.text for o in out] == ['Women\'s "classic" (x)12%']


def test_batches_are_sorted_by_length_and_results_restored_to_input_order() -> None:
    stub = StubBatchTranslator(rule=lambda pieces: [*pieces, "▁!"])
    engine = ct2_adapter.Ct2Engine(stub, SpaceTokenizer())
    segments = [" ".join(["w"] * n) + f" s{n}" for n in (5, 1, 9, 3, 7, 2, 8, 4, 6)]
    decoding = ct2_adapter.Decoding(beam_size=4, max_decoding_length=256, max_batch_size=4)
    out = engine.translate(segments, decoding)
    assert [o.text for o in out] == [s + " !" for s in segments]
    lengths = [len(t) for batch in stub.batches for t in batch]
    assert lengths == sorted(lengths)
    assert [len(b) for b in stub.batches] == [4, 4, 1]
    assert stub.options[0] == {
        "max_batch_size": 4,
        "beam_size": 4,
        "max_decoding_length": 256,
        "repetition_penalty": 1.0,
        "no_repeat_ngram_size": 0,
    }


def test_retry_decoding_options_reach_translate_batch() -> None:
    stub = StubBatchTranslator()
    ct2_adapter.Ct2Engine(stub, SpaceTokenizer()).translate(["a b c"], SETTINGS.retry)
    assert stub.options[0]["beam_size"] == 5
    assert stub.options[0]["repetition_penalty"] == pytest.approx(1.2)
    assert stub.options[0]["no_repeat_ngram_size"] == 3


def test_unknown_tokens_are_restored_in_order_and_extras_dropped() -> None:
    assert ct2_adapter.detokenize(["▁30", "▁", "<unk>", "C"], ["°"]) == "30 °C"
    assert ct2_adapter.detokenize(["▁a", "<unk>", "▁b", "<unk>"], ["\u00d7", "®"]) == "a\u00d7 b®"
    assert ct2_adapter.detokenize(["▁a", "<unk>", "<unk>"], ["°"]) == "a°"
    assert ct2_adapter.detokenize([], []) == ""


def test_source_normalization_ports_preprocess_sh() -> None:
    fullwidth = "\uff08x\uff09\uff11\uff12\uff05"  # (x)12% in full-width forms
    assert ct2_adapter.normalize_source(f"“A” ’n’ B…  {fullwidth}") == "\"A\" 'n' B... (x)12%"
    assert ct2_adapter.normalize_source("İş ŞEKER ığdır") == "İş ŞEKER ığdır"  # never a case change


def test_versions_are_read_without_importing() -> None:
    assert "ctranslate2" not in sys.modules and "sentencepiece" not in sys.modules
    versions = ct2_adapter.versions()
    assert "ctranslate2" not in sys.modules and "sentencepiece" not in sys.modules
    assert set(versions) == {"ctranslate2", "sentencepiece"}
    assert "not-installed" not in versions.values()  # the mt group is part of the test env
    assert all(versions.values())


# --- model download, extraction and conversion ----------------------------------------------------


def _model_zip(
    path: Path, *, decoder: str | None = None, extra: dict[str, bytes] | None = None
) -> str:
    members = {
        "decoder.yml": (
            decoder
            or "models:\n  - model.npz\nvocabs:\n  - vocab.yml\n  - vocab.yml\nbeam-size: 4\n"
        ).encode(),
        "model.npz": b"weights",
        "vocab.yml": b"a: 0\n",
        "source.spm": b"src",
        "target.spm": b"tgt",
        "README.md": b"readme",
        **(extra or {}),
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


class _Opener:
    def __init__(self, data: bytes) -> None:
        self.data = data
        self.calls = 0

    def __call__(self, _request: Any) -> Any:
        import io

        self.calls += 1
        data = self.data

        class Response(io.BytesIO):
            def __enter__(self) -> Response:
                return self

        return Response(data)


def _source(sha: str) -> ModelSource:
    return ModelSource(SourceFile("m.zip", "https://example.invalid/m.zip", sha), "opus")


def test_ensure_model_downloads_extracts_converts_and_cleans_up(tmp_path: Path) -> None:
    sha = _model_zip(tmp_path / "upstream.zip")
    opener = _Opener((tmp_path / "upstream.zip").read_bytes())
    seen: dict[str, Any] = {}

    def converter(model_dir: Path, output_dir: Path, *, quantization: str) -> Path:
        seen["files"] = sorted(p.name for p in model_dir.iterdir())
        seen["quantization"] = quantization
        output_dir.mkdir(parents=True)
        (output_dir / "model.bin").write_bytes(b"ct2")
        return output_dir

    cache = tmp_path / "cache"
    paths, built = model.ensure_model(
        _source(sha), cache, compute_type="int8", opener=opener, converter=converter
    )
    assert built and opener.calls == 1
    # Only the members decoder.yml names (plus the SentencePiece models) are extracted.
    assert seen == {
        "files": ["decoder.yml", "model.npz", "source.spm", "target.spm", "vocab.yml"],
        "quantization": "int8",
    }
    assert sorted(p.name for p in paths.root.iterdir()) == [
        "ct2-int8",
        "model.json",
        "source.spm",
        "target.spm",
    ]  # the zip and the extracted .npz are gone
    marker = json.loads((paths.root / "model.json").read_bytes())
    assert marker["zipSha256"] == sha and marker["ct2Dir"] == "ct2-int8"
    assert model.is_ready(_source(sha), paths)

    # Ready: never downloaded or converted again.
    again, built_again = model.ensure_model(
        _source(sha), cache, compute_type="int8", opener=never_called, converter=never_called
    )
    assert again == paths and not built_again
    # A different pinned zip is not "ready".
    assert not model.is_ready(_source("0" * 64), paths)


@pytest.mark.parametrize(
    ("decoder", "message"),
    [
        ("models:\n  - ../evil.npz\nvocabs:\n  - vocab.yml\n", "not a plain file name"),
        ("models:\n  - missing.npz\nvocabs:\n  - vocab.yml\n", "the zip lacks missing.npz"),
        ("models: []\nvocabs:\n  - vocab.yml\n", "models must be a non-empty list"),
    ],
)
def test_unexpected_zip_contents_fail(tmp_path: Path, decoder: str, message: str) -> None:
    sha = _model_zip(tmp_path / "upstream.zip", decoder=decoder)
    opener = _Opener((tmp_path / "upstream.zip").read_bytes())
    with pytest.raises(model.ModelError, match=message):
        model.ensure_model(
            _source(sha),
            tmp_path / "cache",
            compute_type="int8",
            opener=opener,
            converter=never_called,
        )


def test_fingerprint_covers_versions_settings_and_the_zip(monkeypatch: pytest.MonkeyPatch) -> None:
    source = _source("a" * 64)
    base = model.describe(source, SETTINGS)["fingerprint"]
    assert model.describe(source, SETTINGS)["fingerprint"] == base  # stable
    assert model.describe(_source("b" * 64), SETTINGS)["fingerprint"] != base
    other_qa = settings()
    from dataclasses import replace

    changed = replace(other_qa, qa=replace(other_qa.qa, min_chars=21))
    assert model.describe(source, changed)["fingerprint"] != base
    # intra_threads is machine-specific and never part of the fingerprint.
    assert model.describe(source, replace(SETTINGS, intra_threads=8))["fingerprint"] == base
    real = ct2_adapter.versions()
    monkeypatch.setattr(ct2_adapter, "versions", lambda: {**real, "sentencepiece": "0.0.0-other"})
    assert model.describe(source, SETTINGS)["fingerprint"] != base


# --- QA flags -------------------------------------------------------------------------------------

LONG = "Solid wood dining table for six people"  # 38 characters, 7 words


@pytest.mark.parametrize(
    ("source", "output", "expected"),
    [
        (LONG, None, (qa.EMPTY,)),
        ("Red", None, (qa.EMPTY,)),  # empty applies to short segments too
        (LONG, "Altı kişilik masif ahşap yemek masası", ()),
        (LONG, "Masa", (qa.LENGTH_RATIO,)),  # too short
        (LONG, "Altı kişilik masif ahşap yemek masası " * 3, (qa.LENGTH_RATIO, qa.REPETITION)),
        (LONG, "masa masa masa masa masa masa masa masa", (qa.REPETITION,)),
        (LONG, LONG, (qa.UNTRANSLATED,)),
        (LONG.replace("six", "6"), "6 kişilik masif ahşap yemek masası tek", ()),
        (LONG.replace("six", "6"), "8 kişilik masif ahşap yemek masası tek", (qa.DIGITS,)),
        ("Short 12 text", "Kısa 13", ()),  # under min_chars: only `empty` applies
    ],
)
def test_qa_flags(source: str, output: str | None, expected: tuple[str, ...]) -> None:
    assert qa.flags(source, output, QA) == expected


def test_repetition_in_the_source_is_not_a_loop() -> None:
    source = "go go go go team, the best team in the league"
    assert qa.flags(source, "hadi hadi hadi hadi takım, ligin en iyi takımı", QA) == ()


def test_brand_or_model_text_may_stay_untranslated() -> None:
    assert (
        qa.flags("Rivet XL-2000 / 4500", "Rivet XL-2000 / 4500", QA) == ()
    )  # < 3 alphabetic words


def test_decimal_comma_keeps_the_digits() -> None:
    assert (
        qa.flags("Approx. 2.5 cm thick wooden board", "Yaklaşık 2,5 cm kalın ahşap tahta", QA) == ()
    )


# --- brand prefix ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "brand_value", "prefix", "remainder"),
    [
        ("Rivet Mid-Century Sofa", "Rivet", "Rivet ", "Mid-Century Sofa"),
        ("RIVET mid-century sofa", "Rivet", "RIVET ", "mid-century sofa"),
        ("Rivet - Mid-Century Sofa", "Rivet", "Rivet - ", "Mid-Century Sofa"),
        ("find. Women's Loafer", "find.", "find. ", "Women's Loafer"),
        # The brand's trailing punctuation is ignored (QA review: "Bul" names).
        ("FIND Women's Sandals", "find.", "FIND ", "Women's Sandals"),
        ("FIND- Cleansing Milk", "find.", "FIND- ", "Cleansing Milk"),
        ("Find. Chelsea Boots", "find.", "Find. ", "Chelsea Boots"),
        ("Finding 118AL1841 Boots", "find.", "", "Finding 118AL1841 Boots"),
        ("Mid-Century Sofa by Rivet", "Rivet", "", "Mid-Century Sofa by Rivet"),  # not a prefix
        ("Rivets and Bolts Set", "Rivet", "", "Rivets and Bolts Set"),  # not at a word boundary
        ("Rivet", "Rivet", "Rivet", ""),  # brand-only name: nothing to translate
        ("Mid-Century Sofa", None, "", "Mid-Century Sofa"),
    ],
)
def test_brand_prefix_detach(
    name: str, brand_value: str | None, prefix: str, remainder: str
) -> None:
    parts = brand.split_name(name, brand_value)
    assert (parts.prefix, parts.remainder) == (prefix, remainder)
    assert parts.prefix + parts.remainder == name


# --- cache ----------------------------------------------------------------------------------------


def test_cache_round_trip_and_fingerprint_isolation(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "mt" / "tm.sqlite3")
    entry = Entry("Kanepe", translate.RETRIED, (qa.REPETITION, qa.DIGITS))
    cache.put_many("fp1", {"Sofa": entry, "Şık": Entry("Şık", translate.OK, ())})
    assert cache.get_many("fp1", ["Sofa", "Şık", "Chair"]) == {
        "Sofa": entry,
        "Şık": Entry("Şık", translate.OK, ()),
    }
    assert cache.get_many("fp2", ["Sofa"]) == {}
    with sqlite3.connect(tmp_path / "mt" / "tm.sqlite3") as db:
        (count,) = db.execute("SELECT COUNT(*) FROM tm").fetchone()
    assert count == 2


# --- QaTranslator ---------------------------------------------------------------------------------


def _translator(
    engine: StubEngine | None, cache: TranslationCache | None = None, fingerprint: str = "fp"
) -> translate.QaTranslator:
    return translate.QaTranslator(
        (lambda: engine) if engine is not None else never_called,
        SETTINGS,
        fingerprint=fingerprint,
        description={"kind": "stub"},
        cache=cache,
    )


def test_cache_hit_never_calls_the_engine(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "tm.sqlite3")
    engine = StubEngine(SETTINGS)
    first = _translator(engine, cache).translate(["Sofa", "Chair", "Sofa"])
    assert [r.tr for r in first] == ["tr Sofa", "tr Chair", "tr Sofa"]
    assert engine.translated == ["Sofa", "Chair"]  # unique, sorted by length
    warm = _translator(None, cache)  # loading the engine would fail
    assert warm.translate(["Chair", "Sofa"]) == [first[1], first[0]]
    assert (warm.stats.hits, warm.stats.misses) == (2, 0)


def test_a_new_fingerprint_misses(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "tm.sqlite3")
    _translator(StubEngine(SETTINGS), cache, "old").translate(["Sofa"])
    engine = StubEngine(SETTINGS)
    _translator(engine, cache, "new").translate(["Sofa"])
    assert engine.translated == ["Sofa"]


LOOP = "masa " * 12


def test_a_flagged_segment_is_retried_with_the_retry_decoding_and_cached(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "tm.sqlite3")
    engine = StubEngine(SETTINGS, first=lambda s: LOOP if s == LONG else turkish(s))
    translator = _translator(engine, cache)
    result = translator.translate([LONG, "Chair"])
    assert result[0] == Translated(turkish(LONG), translate.RETRIED, (qa.REPETITION,))
    assert result[1] == Translated(turkish("Chair"), translate.OK, ())
    assert [(segments, decoding) for segments, decoding in engine.calls] == [
        (["Chair", LONG], SETTINGS.decoding),
        ([LONG], SETTINGS.retry),
    ]
    assert translator.stats.retries == 1
    # The cache holds the post-retry output and its outcome.
    assert cache.get_many("fp", [LONG])[LONG] == Entry(
        turkish(LONG), translate.RETRIED, (qa.REPETITION,)
    )


def test_flags_left_after_the_retry_keep_the_retry_output() -> None:
    engine = StubEngine(SETTINGS, first=lambda s: LOOP, retry=lambda s: "masa masa masa masa x")
    (result,) = _translator(engine).translate([LONG])
    assert result == Translated("masa masa masa masa x", translate.FLAGGED, (qa.REPETITION,))


def test_an_empty_retry_keeps_a_non_empty_first_output() -> None:
    engine = StubEngine(SETTINGS, first=lambda s: LOOP, retry=lambda s: "")
    (result,) = _translator(engine).translate([LONG])
    assert result == Translated(LOOP.strip(), translate.FLAGGED, (qa.REPETITION,))


@pytest.mark.parametrize("empty", ["", "\u200b", " \u200b\u200d\ufeff "])
def test_empty_output_twice_falls_back_to_english(empty: str) -> None:
    engine = StubEngine(SETTINGS, first=lambda s: empty, retry=lambda s: empty)
    translator = _translator(engine)
    (result,) = translator.translate(["Red"])
    assert result == Translated("Red", translate.FALLBACK_EN, (qa.EMPTY,))
    assert [d for _, d in engine.calls] == [SETTINGS.decoding, SETTINGS.retry]
    assert translator.stats.outcomes == {translate.FALLBACK_EN: 1}


def test_an_empty_first_output_recovers_on_retry() -> None:
    engine = StubEngine(SETTINGS, first=lambda s: "\u200b", retry=lambda s: "Kırmızı")
    (result,) = _translator(engine).translate(["Red"])
    assert result == Translated("Kırmızı", translate.RETRIED, (qa.EMPTY,))


def test_mt_output_goes_through_the_full_clean() -> None:
    decomposed = "  Ka\u0301nepe\u200b \t ve\u00a0 masa  "
    engine = StubEngine(SETTINGS, first=lambda s: decomposed)
    (result,) = _translator(engine).translate(["Sofa"])
    assert result.tr == "Kánepe ve masa"
    assert unicodedata.is_normalized("NFC", result.tr)


def test_turkish_output_is_never_case_changed() -> None:
    engine = StubEngine(SETTINGS, first=lambda s: "İSTANBUL ışık ŞİŞE")
    (result,) = _translator(engine).translate(["x"])
    assert result.tr == "İSTANBUL ışık ŞİŞE"


def test_segments_are_cached_chunk_by_chunk(tmp_path: Path) -> None:
    cache = TranslationCache(tmp_path / "tm.sqlite3")
    calls = 0

    def crash_on_second_chunk(segment: str) -> str:
        nonlocal calls
        calls += 1
        if calls > 2:
            raise RuntimeError("interrupted")
        return turkish(segment)

    translator = translate.QaTranslator(
        lambda: StubEngine(settings(chunk_size=2), first=crash_on_second_chunk),
        settings(chunk_size=2),
        fingerprint="fp",
        description={"kind": "stub"},
        cache=cache,
    )
    with pytest.raises(RuntimeError, match="interrupted"):
        translator.translate(["a", "b", "c", "d"])
    assert sorted(cache.get_many("fp", ["a", "b", "c", "d"])) == ["a", "b"]  # resumable


def test_peak_memory_is_positive() -> None:
    assert memory.peak_rss_bytes() > 1_000_000
