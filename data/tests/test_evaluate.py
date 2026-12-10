"""MT evaluation (ADR-0011): pairing, sample, metrics, gate, report and determinism."""

from __future__ import annotations

import hashlib
import json
import os
import random
import re
import subprocess
import sys
from decimal import Decimal
from pathlib import Path
from typing import Any

import netguard
import pytest
from abo_fixtures import make_record, tagged
from eval_fixtures import (
    identity_translator,
    lookup_translator,
    make_eval_workspace,
    pair_record,
    pair_records,
    reference_lookup,
)
from pipeline_fixtures import make_workspace
from test_writers import assert_hook_clean

from anc_data import abo, cli, evaluate, images, profile
from anc_data.config import load_config

TESTS_DIR = Path(__file__).resolve().parent


# --- pairing --------------------------------------------------------------------------------------


def _cross_record_pair() -> list[dict[str, Any]]:
    """The English name only on amazon.com, the Turkish one only on amazon.com.tr."""
    english = make_record(
        "B0CROSS001", product_type="LAMP", name="Rivet Brass Desk Lamp", brand="Rivet"
    )
    turkish = make_record("B0CROSS001", product_type="LAMP", domain="amazon.com.tr", brand=None)
    turkish["item_name"] = tagged("tr_TR", "Rivet Pirinç Masa Lambası")
    turkish["bullet_point"] = tagged("tr_TR", "Pirinç gövde", "Kolay montaj", "Bir kişilik")
    return [english, turkish]


def _edge_records() -> list[dict[str, Any]]:
    identical = pair_record(900)
    identical["item_name"] = [*tagged("en_US", "Rivet Sofa XL"), *tagged("tr_TR", "Rivet Sofa XL")]
    long_tr = pair_record(901)
    long_tr["item_name"] = [
        *tagged("en_US", "Rivet Modern Chair"),
        *tagged("tr_TR", "Rivet Modern Sandalye " + "çok uzun " * 25),
    ]
    unaligned = pair_record(902)
    unaligned["bullet_point"] = [
        *tagged("en_US", "One", "Two", "Three"),
        *tagged("tr_TR", "Bir", "İki"),
    ]
    bullet_edges = pair_record(903)
    bullet_edges["bullet_point"] = [
        *tagged("en_US", "Same text", "Long bullet " + "word " * 70, "Imported"),
        *tagged("tr_TR", "Same text", "Uzun madde " + "kelime " * 70, "İthal"),
    ]
    tr_only = make_record("B0TRONLY01", brand=None, domain="amazon.com.tr")
    tr_only["item_name"] = tagged("tr_TR", "Sadece Türkçe isim")
    return [identical, long_tr, unaligned, bullet_edges, tr_only]


def test_pairing_supports_both_shapes_and_counts_every_drop() -> None:
    pairs = evaluate.collect_pairs([*pair_records(3), *_cross_record_pair(), *_edge_records()])
    by_item = {p.item_id: p for p in pairs.names}
    assert by_item["B0CROSS001"].shape == evaluate.CROSS_RECORD
    assert (by_item["B0CROSS001"].en, by_item["B0CROSS001"].tr) == (
        "Rivet Brass Desk Lamp",
        "Rivet Pirinç Masa Lambası",
    )
    assert by_item["B0EVAL0000"].shape == evaluate.SAME_RECORD
    assert by_item["B0EVAL0000"].brand == "Brand0"
    assert by_item["B0EVAL0000"].product_type == "CHAIR"
    # The cross-record item has 3 English (fixture default) and 3 Turkish bullets: aligned.
    assert [(p.en, p.tr) for p in pairs.bullets if p.item_id == "B0CROSS001"] == [
        ("Solid wood frame", "Pirinç gövde"),
        ("Easy to assemble", "Kolay montaj"),
        ("Seats one adult", "Bir kişilik"),
    ]
    assert "B0EVAL0900" not in by_item and "B0EVAL0901" not in by_item
    assert not [p for p in pairs.bullets if p.item_id == "B0EVAL0902"]  # 3 vs 2 bullets
    assert [p.en for p in pairs.bullets if p.item_id == "B0EVAL0903"] == []
    assert dict(pairs.dropped) == {
        "name_identical": 1,
        "name_would_be_truncated": 1,  # dropped, never cut
        "bullet_lists_unaligned": 1,
        "bullet_identical": 1,
        "bullet_would_be_truncated": 1,
        "bullet_empty_or_tagline": 1,  # "Imported" is provenance-only
        "tr_without_english": 1,
    }
    assert pairs.name_pairs_before_filters == 3 + 1 + 1 + 1 + 1  # incl. the truncated one
    assert len(pairs.names) == 3 + 1 + 1 + 1


def test_pair_brand_falls_back_to_the_english_record_or_any_language() -> None:
    # Same-record pair without an English brand, but the item's English record has one.
    tr_record = pair_record(1, domain="amazon.com.tr")
    tr_record["brand"] = tagged("tr_TR", "Brand1")
    tr_record["item_name"] = [*tagged("en_US", "Brand1 Classic Metal Table, Model 1"),
                              *tagged("tr_TR", "Brand1 Klasik Metal Masa, Model 1")]  # fmt: skip
    del tr_record["brand"]
    english = make_record("B0EVAL0001", name="Brand1 Classic Metal Table", brand="Brand1")
    # Same-record pair whose only brand value is in another language.
    other = pair_record(2)
    other["brand"] = tagged("de_DE", "Brand2")
    # No brand anywhere.
    none = pair_record(3)
    del none["brand"]
    pairs = {p.item_id: p for p in evaluate.collect_pairs([tr_record, english, other, none]).names}
    assert pairs["B0EVAL0001"].brand == "Brand1"
    assert pairs["B0EVAL0002"].brand == "Brand2"
    assert pairs["B0EVAL0003"].brand is None


def test_pair_count_matches_the_profile(tmp_path: Path) -> None:
    workspace = make_workspace(tmp_path / "ws")
    cfg = load_config(workspace.config_dir)
    records = [r.record for r in abo.iter_records(cfg.sources.listing_paths(workspace.cache_dir))]
    records += [*pair_records(5), *_cross_record_pair(), *_edge_records()]
    index = images.load_index(cfg.sources.images_path(workspace.cache_dir))
    result = profile.build_profile(
        records, cfg.categories, cfg.glossary, index, cfg.sources.image_url_base
    )
    pairs = evaluate.collect_pairs(records)
    assert result.name_pairs == pairs.name_pairs_before_filters
    assert result.name_pairs_identical == pairs.dropped["name_identical"]


def test_sample_and_examples_are_stable_under_reordering() -> None:
    records = [*pair_records(160), *_cross_record_pair()]
    expected = evaluate.sample(evaluate.collect_pairs(records))
    for seed in (1, 2, 3):
        shuffled = list(records)
        random.Random(seed).shuffle(shuffled)
        assert evaluate.sample(evaluate.collect_pairs(shuffled)) == expected
    names, bullets = expected
    assert names == sorted(names, key=evaluate.name_rank)
    assert bullets == sorted(bullets, key=evaluate.bullet_rank)


def test_sample_caps(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(evaluate, "MAX_NAMES", 10)
    monkeypatch.setattr(evaluate, "MAX_BULLETS", 15)
    pairs = evaluate.collect_pairs(pair_records(40))
    names, bullets = evaluate.sample(pairs)
    assert (len(names), len(bullets)) == (10, 15)
    assert names == sorted(pairs.names, key=evaluate.name_rank)[:10]


# --- metrics and gate -----------------------------------------------------------------------------


def test_identical_hypotheses_score_100() -> None:
    refs = ["Modern Ahşap Sandalye", "Klasik Metal Masa, Model 4", "Büyük Pamuk Halı"]
    scores = evaluate.score(refs, refs)
    assert {m: scores[m]["score"] for m in evaluate.METRICS} == {
        "bleu": "100.00",
        "chrf": "100.00",
        "chrfpp": "100.00",
    }
    assert "nrefs:1|bs:1000|seed:12345" in scores["bleu"]["signature"]
    assert "tok:13a" in scores["bleu"]["signature"]
    assert "nw:2" in scores["chrfpp"]["signature"]
    assert "SACREBLEU_SEED" not in os.environ  # the code never sets it


def test_fewer_than_100_name_pairs_is_insufficient_without_a_floor() -> None:
    records = pair_records(evaluate.MIN_NAME_PAIRS - 1)
    result = evaluate.evaluate(
        evaluate.collect_pairs(records), lookup_translator(reference_lookup(records)), seed_qa=None
    )
    assert result.status == evaluate.STATUS_INSUFFICIENT
    assert result.floor is None and result.names is None
    report = evaluate.render_report(result)
    assert "**insufficient pairs**: 99 usable name pairs" in report
    assert "Smoke floor" not in report
    assert evaluate.metrics_json(result)["status"] == "insufficient_pairs"


def test_good_mt_passes_and_identity_fails_the_floor() -> None:
    records = pair_records(120)
    pairs = evaluate.collect_pairs(records)
    good = evaluate.evaluate(pairs, lookup_translator(reference_lookup(records)), seed_qa=None)
    assert good.status == evaluate.STATUS_OK
    assert good.names is not None and good.names.mt["chrf"]["score"] == "100.00"
    assert good.floor is not None and good.floor["passed"] is True
    bad = evaluate.evaluate(pairs, identity_translator(), seed_qa=None)
    assert bad.status == evaluate.STATUS_FLOOR_FAILED
    assert bad.floor is not None and bad.floor["passed"] is False
    assert bad.floor["difference"] == "0.00"  # MT == the identity baseline


def test_names_below_the_margin_pass_when_bullets_pass() -> None:
    """ADR-0011 amendment: names are report-only; the floor is checked on bullets."""
    records = pair_records(120)
    result = evaluate.evaluate(
        evaluate.collect_pairs(records),
        lookup_translator(reference_lookup(records, names=False)),  # names stay untranslated
        seed_qa=None,
    )
    assert result.names is not None and result.bullets is not None
    names_gap = Decimal(result.names.mt["chrf"]["score"]) - Decimal(
        result.names.identity["chrf"]["score"]
    )
    assert names_gap < evaluate.SMOKE_MARGIN  # would fail a floor on names
    assert result.status == evaluate.STATUS_OK
    assert result.floor is not None
    assert (result.floor["unit"], result.floor["passed"]) == ("bullets", True)
    assert result.floor["reportOnly"] == ["names"]


def test_bullets_below_the_floor_fail_even_with_perfect_names() -> None:
    records = pair_records(120)
    result = evaluate.evaluate(
        evaluate.collect_pairs(records),
        lookup_translator(reference_lookup(records, bullets=False)),  # bullets stay untranslated
        seed_qa=None,
    )
    assert result.names is not None and result.names.mt["chrf"]["score"] == "100.00"
    assert result.status == evaluate.STATUS_FLOOR_FAILED
    assert result.floor is not None
    assert (result.floor["unit"], result.floor["difference"]) == ("bullets", "0.00")


def test_without_bullet_pairs_the_floor_cannot_pass() -> None:
    records = pair_records(120)
    for record in records:
        del record["bullet_point"]
    result = evaluate.evaluate(
        evaluate.collect_pairs(records),
        lookup_translator(reference_lookup(records, bullets=False)),
        seed_qa=None,
    )
    assert result.bullets is None
    assert result.names is not None and result.names.mt["chrf"]["score"] == "100.00"
    assert result.status == evaluate.STATUS_FLOOR_FAILED


def test_names_keep_their_brand_prefix_in_the_eval_too() -> None:
    records = pair_records(120)
    translator = lookup_translator(reference_lookup(records))
    result = evaluate.evaluate(evaluate.collect_pairs(records), translator, seed_qa=None)
    assert result.names is not None
    assert all(h.startswith("Brand") for h in result.names.hypotheses)
    assert evaluate.brand_preservation(result.names) == {
        "namesWithBrand": 120,
        "brandPrefixed": 120,
        "brandKept": 120,
    }


# --- report ---------------------------------------------------------------------------------------

SEED_QA = {
    "segments": 10,
    "outcomes": {"ok": 7, "retried": 1, "flagged": 1, "fallback_en": 1},
    "firstPassFlags": {"empty": 1, "length_ratio": 1},
    "brandPrefixedNames": 4,
}


def _report_inputs() -> tuple[str, bytes]:
    records = pair_records(130)
    result = evaluate.evaluate(
        evaluate.collect_pairs(records),
        lookup_translator(reference_lookup(records)),
        seed_qa=SEED_QA,
    )
    from anc_data import assemble

    return evaluate.render_report(result), assemble.render_json(evaluate.metrics_json(result))


def test_report_content() -> None:
    report, metrics_bytes = _report_inputs()
    assert "[`data/seed/NOTICE.md`](../../seed/NOTICE.md)" in report
    assert "CC BY 4.0" in report and "Not affiliated with or endorsed by Amazon." in report
    assert "Reference caveat" in report
    assert "Smoke floor (chrF on bullets: MT ≥ identity + 15.00): **passed**" in report
    assert "Names are **report-only**" in report
    assert "### Names (130 pairs, report-only)" in report
    assert "### Bullets (260 pairs, smoke floor)" in report
    assert "nrefs:1|bs:1000|seed:12345" in report  # signatures
    assert "| identity baseline | chrF |" in report
    assert "## Product-type mix of the sample" in report
    assert "| CHAIR | 22 |" in report  # 130 records over 6 types
    assert "| seed: outcome fallback_en | 1 |" in report
    assert "FLORES-101" in report
    metrics = json.loads(metrics_bytes)
    assert metrics["status"] == "ok"
    assert metrics["smokeFloor"]["unit"] == "bullets"
    assert metrics["smokeFloor"]["reportOnly"] == ["names"]
    assert metrics["units"]["names"]["role"] == "reportOnly"
    assert metrics["units"]["bullets"]["role"] == "smokeFloor"
    assert metrics["units"]["names"]["productTypes"]["CHAIR"] == 22
    assert metrics["qa"]["seed"] == SEED_QA
    assert set(metrics["units"]) == {"names", "bullets"}
    for unit in metrics["units"].values():
        for system in ("mt", "identity"):
            for value in unit[system].values():
                for key in ("score", "mean", "ciLow", "ciHigh"):
                    assert len(value[key].split(".")[1]) == 2  # fixed two decimals


def test_the_30_examples_are_the_30_best_ranked_name_pairs() -> None:
    records = pair_records(130)
    report, _ = _report_inputs()
    best = sorted(evaluate.collect_pairs(records).names, key=evaluate.name_rank)[
        : evaluate.EXAMPLES
    ]
    rows = report.split("## 30 side-by-side examples (names)")[1].split("## Model")[0]
    example_rows = [
        line for line in rows.splitlines() if line.startswith("| ") and line[2].isdigit()
    ]
    assert len(example_rows) == evaluate.EXAMPLES
    for number, (row, pair) in enumerate(zip(example_rows, best, strict=True), start=1):
        assert row.startswith(f"| {number} | {pair.product_type} | {pair.en} |")
        assert row.endswith(f"| {pair.tr} |")


def test_report_and_metrics_are_hook_clean_and_identical_when_rendered_twice() -> None:
    first, second = _report_inputs(), _report_inputs()
    assert first == second
    assert_hook_clean(first[0].encode("utf-8") + b"", "report.md")
    assert_hook_clean(first[1], "metrics.json")
    for text in (first[0], first[1].decode("utf-8")):
        # No time fields: no clock times or ISO timestamps, no durations.
        assert not re.search(r"\b\d{1,2}:\d{2}\b|\d{4}-\d{2}-\d{2}T", text)
        assert "seconds" not in text.casefold()


SUBPROCESS_SCRIPT = """
import hashlib, sys
sys.path.insert(0, sys.argv[1])
import test_evaluate
report, metrics = test_evaluate._report_inputs()
print(hashlib.sha256(report.encode("utf-8") + metrics).hexdigest())
"""


def test_bootstrap_cis_are_identical_in_two_separate_processes(tmp_path: Path) -> None:
    guard = tmp_path / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_bytes(netguard.SITECUSTOMIZE_SOURCE.encode("utf-8"))
    env = {k: v for k, v in os.environ.items() if k not in {"SACREBLEU_SEED", "PYTHONPATH"}}
    env.update({"PYTHONPATH": str(guard), "PYTHONUTF8": "1"})
    digests = set()
    for hash_seed in ("0", "1"):
        result = subprocess.run(
            [sys.executable, "-c", SUBPROCESS_SCRIPT, str(TESTS_DIR)],
            env={**env, "PYTHONHASHSEED": hash_seed},
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )
        assert result.returncode == 0, result.stderr
        digests.add(result.stdout.strip())
    report, metrics = _report_inputs()
    digests.add(hashlib.sha256(report.encode("utf-8") + metrics).hexdigest())
    assert len(digests) == 1


def test_the_guard_is_active_in_the_eval_subprocesses(tmp_path: Path) -> None:
    guard = tmp_path / "guard"
    guard.mkdir()
    (guard / "sitecustomize.py").write_bytes(netguard.SITECUSTOMIZE_SOURCE.encode("utf-8"))
    env = {k: v for k, v in os.environ.items() if k != "PYTHONPATH"}
    env["PYTHONPATH"] = str(guard)
    canary = "import urllib.request; urllib.request.urlopen('https://example.com', timeout=1)"
    result = subprocess.run(
        [sys.executable, "-c", canary],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode != 0
    assert netguard.GUARD_MESSAGE in result.stderr


# --- CLI ------------------------------------------------------------------------------------------


def _eval(workspace_dir: Path, out_dir: Path, *extra: str) -> int:
    return cli.main(
        [
            "--config-dir",
            str(workspace_dir / "config"),
            "eval",
            "--translator",
            "fake",
            "--out-dir",
            str(out_dir),
            "--seed-dir",
            str(workspace_dir / "no-seed"),
            *extra,
        ]
    )


def test_cli_eval_insufficient_pairs_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = make_eval_workspace(tmp_path / "ws", pair_records(20))
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    assert _eval(tmp_path / "ws", tmp_path / "out") == 1
    assert "insufficient pairs: 20 usable name pairs" in capsys.readouterr().err
    report = (tmp_path / "out" / cli.REPORT_FILE).read_bytes()
    assert b"insufficient pairs" in report
    assert_hook_clean(report, "report.md")
    assert_hook_clean((tmp_path / "out" / cli.METRICS_FILE).read_bytes(), "metrics.json")


def test_cli_eval_floor_failure_exits_non_zero(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # The fake translator ("[TR] " + English) is no better than the identity baseline.
    workspace = make_eval_workspace(tmp_path / "ws", pair_records(120))
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    assert _eval(tmp_path / "ws", tmp_path / "out") == 1
    assert "smoke floor failed: MT chrF on bullets" in capsys.readouterr().err
    metrics = json.loads((tmp_path / "out" / cli.METRICS_FILE).read_bytes())
    assert metrics["status"] == "smoke_floor_failed"
    assert not (tmp_path / "out" / cli.RUN_STATS_FILE).exists()  # fake runs write no run stats


def test_cli_eval_passes_with_a_good_translator(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    records = pair_records(120)
    workspace = make_eval_workspace(tmp_path / "ws", records)
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    monkeypatch.setattr(
        cli, "_translator", lambda *_a: lookup_translator(reference_lookup(records))
    )
    assert _eval(tmp_path / "ws", tmp_path / "out") == 0
    assert json.loads((tmp_path / "out" / cli.METRICS_FILE).read_bytes())["status"] == "ok"


def test_cli_eval_refuses_fake_output_in_data_eval_mt(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = make_eval_workspace(tmp_path / "ws", pair_records(3))
    code = cli.main(["--config-dir", str(workspace.config_dir), "eval", "--translator", "fake"])
    assert code == 1
    assert "refusing to write a fake-translation report" in capsys.readouterr().err
