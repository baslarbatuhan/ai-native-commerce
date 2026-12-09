"""End to end: synthetic ABO cache -> ``build --translator fake`` -> valid, byte-deterministic seed.

The determinism check runs two more builds in subprocesses with ``PYTHONHASHSEED=0`` and ``=1``. The
subprocesses get the socket guard through a ``sitecustomize.py`` on their ``PYTHONPATH``; a canary
subprocess proves it is active there.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import netguard
import pytest
from pipeline_fixtures import Workspace, make_workspace

from anc_data import assemble, cli, validate
from anc_data.config import load_config
from anc_data.translator import FAKE_PREFIX


@pytest.fixture(scope="module")
def workspace(tmp_path_factory: pytest.TempPathFactory) -> Workspace:
    return make_workspace(tmp_path_factory.mktemp("ws"))


@pytest.fixture(scope="module")
def guard_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("guard")
    (directory / "sitecustomize.py").write_bytes(netguard.SITECUSTOMIZE_SOURCE.encode("utf-8"))
    return directory


def subprocess_env(workspace: Workspace, guard_dir: Path, hash_seed: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"PYTHONHASHSEED", "PYTHONPATH", cli.CACHE_ENV}
    }
    env.update(
        {
            "PYTHONPATH": str(guard_dir),
            "PYTHONHASHSEED": hash_seed,
            "PYTHONUTF8": "1",
            cli.CACHE_ENV: str(workspace.cache_dir),
        }
    )
    return env


def build_in_process(workspace: Workspace, out: Path, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    return cli.main(
        [
            "--config-dir",
            str(workspace.config_dir),
            "build",
            "--translator",
            "fake",
            "--out",
            str(out),
        ]
    )


def test_build_produces_a_valid_seed(
    workspace: Workspace, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    out = tmp_path / "out"
    assert build_in_process(workspace, out, monkeypatch) == 0

    cfg = load_config(workspace.config_dir)
    errors = validate.validate_seed_dir(
        out,
        schema=validate.load_schema(cli.SCHEMA_PATH),
        image_url_base=cfg.sources.image_url_base,
        bounds=cfg.categories.validation,
        fixtures=validate.fixture_slugs(cli.COMMERCE_FIXTURES),
        check_notice=False,
    )
    assert errors == []

    document = json.loads((out / assemble.CATALOG_FILE).read_bytes().decode("utf-8"))
    assert [c["key"] for c in document["categories"]] == [
        "furniture",
        "furniture/chairs",
        "furniture/sofas",
        "shoes",
    ]
    products = document["products"]
    skus = [p["sku"] for p in products]
    assert skus == sorted(skus)
    assert len(products) == 10
    assert sum(p["categoryKey"].startswith("furniture/") for p in products) == 5
    assert "B0CASE0001" not in skus and "B0LAMP0001" not in skus and "B0NOIMG001" not in skus
    chair = next(p for p in products if p["categoryKey"] == "furniture/chairs")
    assert chair["name"]["en"].startswith("Rivet ")  # "Amazon Brand - " removed
    # The brand prefix is detached before MT and put back verbatim (never translated).
    assert chair["brand"] == "Rivet"
    assert chair["name"]["tr"] == "Rivet " + FAKE_PREFIX + chair["name"]["en"].removeprefix(
        "Rivet "
    )
    assert chair["attributes"]["color"] == {
        "en": "Black",
        "tr": "Siyah",
    }  # standardized value + glossary
    assert chair["attributes"]["material"] == {
        "en": "Wood, Metal",
        "tr": f"{FAKE_PREFIX}Wood, {FAKE_PREFIX}Metal",
    }
    sofa = next(p for p in products if p["categoryKey"] == "furniture/sofas")
    assert (
        sofa["description"]["en"]
        == "A roomy sofa for the living room. Approx. 2.5 m wide. Seats three & more"
    )
    assert sofa["description"]["tr"] == (
        f"{FAKE_PREFIX}A roomy sofa for the living room. {FAKE_PREFIX}Approx. 2.5 m wide. "
        f"{FAKE_PREFIX}Seats three & more"
    )
    for product in products:
        assert len(product["highlights"]["en"]) == len(product["highlights"]["tr"])
        assert product["price"]["amount"].endswith("9.90")
        assert (
            "UK record" not in product["name"]["en"]
        )  # the amazon.com record of B0SHOE0000 always wins

    manifest = json.loads((out / assemble.MANIFEST_FILE).read_bytes().decode("utf-8"))
    assert manifest["counts"]["perRoot"] == {"furniture": 5, "shoes": 5}
    assert manifest["translator"] == {"kind": "fake"}
    assert manifest["translation"]["outcomes"] == {
        "ok": 25,
        "retried": 0,
        "flagged": 0,
        "fallback_en": 0,
    }
    # 3 "Rivet ..." chairs + 5 "find. ..." shoes; the "Stone & Beam" sofas carry the brand "Rivet".
    assert manifest["translation"]["brandPrefixedNames"] == 8


def test_builds_are_byte_identical_across_hash_seeds(
    workspace: Workspace, guard_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    in_process = tmp_path / "in-process"
    assert build_in_process(workspace, in_process, monkeypatch) == 0
    outputs = [in_process]
    for seed in ("0", "1"):
        out = tmp_path / f"seed-{seed}"
        result = subprocess.run(
            [sys.executable, "-m", "anc_data", "--config-dir", str(workspace.config_dir), "build",
             "--translator", "fake", "--out", str(out)],
            env=subprocess_env(workspace, guard_dir, seed),
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=False,
        )  # fmt: skip
        assert result.returncode == 0, result.stderr
        outputs.append(out)
    for name in (assemble.CATALOG_FILE, assemble.MANIFEST_FILE):
        contents = {(o / name).read_bytes() for o in outputs}
        assert len(contents) == 1, f"{name} differs between builds"


def test_the_guard_is_active_in_subprocesses(workspace: Workspace, guard_dir: Path) -> None:
    canary = "import socket; socket.create_connection(('127.0.0.1', 9), timeout=1)"
    result = subprocess.run(
        [sys.executable, "-c", canary],
        env=subprocess_env(workspace, guard_dir, "0"),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert result.returncode != 0
    assert netguard.GUARD_MESSAGE in result.stderr


def test_build_refuses_fake_translations_in_data_seed(
    workspace: Workspace, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    code = cli.main(["--config-dir", str(workspace.config_dir), "build", "--translator", "fake"])
    assert code == 1
    assert "refusing to write fake translations to data/seed" in capsys.readouterr().err


def test_mt_build_needs_the_model_entry(
    workspace: Workspace,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    config = ["--config-dir", str(workspace.config_dir)]
    assert cli.main([*config, "build", "--translator", "mt", "--out", str(tmp_path)]) == 1
    assert "config/sources.yaml has no models.opus_mt entry" in capsys.readouterr().err


def test_build_without_cached_inputs_fails_without_downloading(
    tmp_path: Path,
    workspace: Workspace,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.setenv(cli.CACHE_ENV, str(tmp_path / "empty-cache"))
    code = cli.main(
        [
            "--config-dir",
            str(workspace.config_dir),
            "build",
            "--translator",
            "fake",
            "--out",
            str(tmp_path / "o"),
        ]
    )
    assert code == 1
    err = capsys.readouterr().err
    assert "listings_b.json.gz: missing (run `python -m anc_data fetch`)" in err
