"""``build --translator mt`` end to end with a stubbed CTranslate2 engine (no model is loaded).

The workspace gets a ``models.opus_mt`` entry and a "ready" model directory in its cache;
``ct2_adapter.load_engine`` is replaced by a stub engine, so the real QA, retry, fallback, cache,
manifest and run-stats code paths run.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from mt_stubs import SpaceTokenizer, StubEngine, never_called, settings, turkish
from pipeline_fixtures import Workspace, make_workspace

from anc_data import assemble, cli
from anc_data.config import load_config
from anc_data.mt import ct2_adapter, model, translate

LOOP = "döngü " * 9


def first_pass(segment: str) -> str:
    if segment == "Easy to assemble":
        return "​"  # nothing left after cleaning
    if segment == "A roomy sofa for the living room.":
        return LOOP  # a decoding loop: flagged, retried
    return turkish(segment)


def retry_pass(segment: str) -> str:
    return "" if segment == "Easy to assemble" else turkish(segment)


def mt_workspace(root: Path) -> Workspace:
    workspace = make_workspace(root)
    sources = workspace.config_dir / "sources.yaml"
    sources.write_bytes(
        sources.read_bytes()
        + (
            "models:\n"
            "  opus_mt:\n"
            "    dir: opus-test\n"
            "    file: {name: opus.zip, url: https://example.invalid/opus.zip, "
            f"sha256: {'c' * 64}}}\n"
        ).encode()
    )
    cfg = load_config(workspace.config_dir)
    assert cfg.sources.model is not None
    paths = model.model_paths(cfg.sources.model, workspace.cache_dir, cfg.mt.compute_type)
    paths.ct2_dir.mkdir(parents=True)
    (paths.ct2_dir / "model.bin").write_bytes(b"stub")
    for spm in (ct2_adapter.SOURCE_SPM, ct2_adapter.TARGET_SPM):
        (paths.spm_dir / spm).write_bytes(b"stub")
    marker = {"zipSha256": "c" * 64, "ct2Dir": paths.ct2_dir.name}
    (paths.root / model.MARKER).write_bytes(json.dumps(marker).encode())
    assert model.is_ready(cfg.sources.model, paths)
    return workspace


def build(workspace: Workspace, out: Path, run_stats: Path) -> int:
    return cli.main(
        [
            "--config-dir",
            str(workspace.config_dir),
            "build",
            "--translator",
            "mt",
            "--out",
            str(out),
            "--run-stats",
            str(run_stats),
        ]
    )


@pytest.fixture
def workspace(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Workspace:
    ws = mt_workspace(tmp_path / "ws")
    monkeypatch.setenv(cli.CACHE_ENV, str(ws.cache_dir))
    # The post-cache unk_mismatch check tokenizes with source.spm; the stub workspace has none.
    monkeypatch.setattr(
        ct2_adapter, "load_unknown_pieces", lambda _d: ct2_adapter.unknown_pieces(SpaceTokenizer())
    )
    return ws


def test_mt_build_with_qa_retry_fallback_cache_and_run_stats(
    workspace: Workspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    engines: list[StubEngine] = []

    def load_engine(*_args: Any, **kwargs: Any) -> StubEngine:
        assert kwargs == {"compute_type": "int8", "intra_threads": 0}
        engines.append(StubEngine(settings(), first=first_pass, retry=retry_pass))
        return engines[-1]

    monkeypatch.setattr(ct2_adapter, "load_engine", load_engine)
    run_stats = tmp_path / "run-stats.json"
    assert build(workspace, tmp_path / "cold", run_stats) == 0
    assert len(engines) == 1

    manifest = json.loads((tmp_path / "cold" / assemble.MANIFEST_FILE).read_bytes())
    translation = manifest["translation"]
    assert translation["outcomes"]["fallback_en"] == 1  # "Easy to assemble"
    assert translation["outcomes"]["retried"] == 1  # the looping sofa sentence
    assert translation["outcomes"]["flagged"] == 0
    assert sum(translation["outcomes"].values()) == translation["segments"]
    assert translation["firstPassFlags"]["empty"] == 1
    assert translation["firstPassFlags"]["repetition"] == 1
    assert manifest["translator"]["kind"] == "opus-mt-ct2"
    assert manifest["translator"]["zipSha256"] == "c" * 64
    assert len(manifest["translator"]["fingerprint"]) == 64
    assert "intra_threads" not in json.dumps(manifest).casefold().replace("intrathreads", "")

    document = json.loads((tmp_path / "cold" / assemble.CATALOG_FILE).read_bytes())
    for product in document["products"]:
        highlights = product["highlights"]
        assert len(highlights["en"]) == len(highlights["tr"])
        for en, tr in zip(highlights["en"], highlights["tr"], strict=True):
            assert tr == (en if en == "Easy to assemble" else turkish(en))
    sofa = next(p for p in document["products"] if p["categoryKey"] == "furniture/sofas")
    assert sofa["description"]["tr"].startswith("tr A roomy sofa for the living room. tr ")

    stats = json.loads(run_stats.read_bytes())
    assert set(stats) == {"build"}
    assert stats["build"]["cacheMisses"] == translation["segments"]
    assert stats["build"]["cacheHits"] == 0
    assert stats["build"]["retries"] == 2  # the empty bullet and the loop
    assert stats["build"]["peakRssMiB"] > 0
    assert stats["build"]["intraThreads"] == 0

    # Warm cache: the engine is never loaded, outputs are byte-identical, run-stats untouched.
    monkeypatch.setattr(ct2_adapter, "load_engine", never_called)
    before = run_stats.read_bytes()
    assert build(workspace, tmp_path / "warm", run_stats) == 0
    for name in (assemble.CATALOG_FILE, assemble.MANIFEST_FILE):
        assert (tmp_path / "warm" / name).read_bytes() == (tmp_path / "cold" / name).read_bytes()
    assert run_stats.read_bytes() == before


def test_intra_threads_override_reaches_the_engine_but_not_the_manifest(
    workspace: Workspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[int] = []

    def load_engine(*_args: Any, compute_type: str, intra_threads: int) -> StubEngine:
        seen.append(intra_threads)
        return StubEngine(settings())

    monkeypatch.setattr(ct2_adapter, "load_engine", load_engine)
    config = ["--config-dir", str(workspace.config_dir), "build", "--translator", "mt"]
    rs = ["--run-stats", str(tmp_path / "rs.json")]
    assert cli.main([*config, "--out", str(tmp_path / "a"), *rs]) == 0
    # A second cache would hit; use a fresh cache dir so the engine is loaded again.
    monkeypatch.setenv(cli.CACHE_ENV, str(mt_workspace(tmp_path / "ws2").cache_dir))
    assert cli.main([*config, "--out", str(tmp_path / "b"), "--intra-threads", "6", *rs]) == 0
    assert seen == [0, 6]
    assert (tmp_path / "a" / assemble.MANIFEST_FILE).read_bytes() == (
        tmp_path / "b" / assemble.MANIFEST_FILE
    ).read_bytes()
    assert json.loads((tmp_path / "rs.json").read_bytes())["build"]["intraThreads"] == 6


def test_mt_build_without_a_converted_model_fails_cleanly(
    workspace: Workspace, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cfg = load_config(workspace.config_dir)
    assert cfg.sources.model is not None
    (cfg.sources.model.model_dir(workspace.cache_dir) / model.MARKER).unlink()
    assert build(workspace, tmp_path / "out", tmp_path / "rs.json") == 1
    assert "the MT model is not in" in capsys.readouterr().err
    assert not (tmp_path / "rs.json").exists()


def test_an_empty_tm_remeasures_a_cold_run_without_touching_the_default_cache(
    workspace: Workspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(ct2_adapter, "load_engine", lambda *_a, **_k: StubEngine(settings()))
    run_stats = tmp_path / "run-stats.json"
    assert build(workspace, tmp_path / "cold", run_stats) == 0
    first = run_stats.read_bytes()
    # Warm: no misses, run-stats untouched.
    monkeypatch.setattr(ct2_adapter, "load_engine", never_called)
    assert build(workspace, tmp_path / "warm", run_stats) == 0
    assert run_stats.read_bytes() == first
    # An empty translation cache forces a cold, measured run (the engine is loaded again).
    loads: list[int] = []

    def counted(*_a: Any, **_k: Any) -> StubEngine:
        loads.append(1)
        return StubEngine(settings())

    monkeypatch.setattr(ct2_adapter, "load_engine", counted)
    fresh_tm = tmp_path / "scratch" / "tm.sqlite3"
    args = ["--config-dir", str(workspace.config_dir), "build", "--translator", "mt"]
    assert (
        cli.main(
            [*args, "--out", str(tmp_path / "remeasured"), "--run-stats", str(run_stats),
             "--tm", str(fresh_tm)]
        )
        == 0
    )  # fmt: skip
    assert loads == [1]
    stats = json.loads(run_stats.read_bytes())["build"]
    assert stats["cacheHits"] == 0 and stats["cacheMisses"] > 0
    for name in (assemble.CATALOG_FILE, assemble.MANIFEST_FILE):
        assert (tmp_path / "remeasured" / name).read_bytes() == (
            tmp_path / "cold" / name
        ).read_bytes()
    # The default cache is still warm.
    monkeypatch.setattr(ct2_adapter, "load_engine", never_called)
    assert build(workspace, tmp_path / "warm2", tmp_path / "other.json") == 0
    assert not (tmp_path / "other.json").exists()


def test_the_cli_translator_runs_the_unknown_symbol_check(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """``cli._translator`` wires ``unknown_pieces`` (the source.spm tokenizer) into finalize."""
    monkeypatch.setattr(
        ct2_adapter,
        "load_engine",
        lambda *_a, **_k: StubEngine(settings(), first=lambda s: "Makinede 30 C de yıkanabilir"),
    )
    cfg = load_config(workspace.config_dir)
    translator = cli._translator("mt", cfg, workspace.cache_dir, None)
    (result,) = translator.translate(["Machine washable at 30 °C"])  # SpaceTokenizer: "°" unknown
    assert translate.UNK_MISMATCH in result.checks
    assert result.outcome == translate.FLAGGED


def test_a_missing_source_spm_is_a_clear_error_even_on_a_warm_build(
    workspace: Workspace,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setattr(ct2_adapter, "load_engine", lambda *_a, **_k: StubEngine(settings()))
    assert build(workspace, tmp_path / "cold", tmp_path / "rs.json") == 0
    cfg = load_config(workspace.config_dir)
    assert cfg.sources.model is not None
    (cfg.sources.model.model_dir(workspace.cache_dir) / ct2_adapter.SOURCE_SPM).unlink()
    monkeypatch.setattr(ct2_adapter, "load_engine", never_called)  # warm: no model load
    assert build(workspace, tmp_path / "warm", tmp_path / "rs.json") == 1
    err = capsys.readouterr().err
    assert "source.spm is missing: a warm build still reads it" in err
