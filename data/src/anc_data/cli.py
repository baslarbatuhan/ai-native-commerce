"""``python -m anc_data {fetch,profile,build,eval,validate}``.

This module is the only place that reads ``ANC_DATA_CACHE`` (default ``data/cache``, gitignored).
Paths default to the ``data/`` project (the package is installed in editable mode by ``uv sync``)
and the repository around it.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import sys
import time
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

from anc_data import abo, assemble, evaluate, fetch, images, profile, select, validate
from anc_data.config import Config, load_config
from anc_data.mt import ct2_adapter, memory, model, translate
from anc_data.mt.cache import TranslationCache
from anc_data.translator import FakeTranslator

DATA_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = DATA_DIR.parent
DEFAULT_CONFIG_DIR = DATA_DIR / "config"
DEFAULT_SEED_DIR = DATA_DIR / "seed"
DEFAULT_PROFILE_OUT = DATA_DIR / "eval" / "abo-profile.md"
DEFAULT_EVAL_DIR = DATA_DIR / "eval" / "mt"
REPORT_FILE = "report.md"
METRICS_FILE = "metrics.json"
RUN_STATS_FILE = "run-stats.json"
SCHEMA_PATH = REPO_ROOT / "contracts" / "seed" / "catalog-import.v1.schema.json"
COMMERCE_FIXTURES = (
    REPO_ROOT
    / "services"
    / "commerce"
    / "src"
    / "main"
    / "resources"
    / "catalog"
    / "sample-catalog.json",
    REPO_ROOT
    / "services"
    / "commerce"
    / "src"
    / "test"
    / "resources"
    / "catalog"
    / "test-catalog.json",
)
CACHE_ENV = "ANC_DATA_CACHE"
TM_PATH = Path("mt") / "tm.sqlite3"


class CliError(RuntimeError):
    """A user-facing failure: printed without a traceback, exit code 1."""


def cache_dir() -> Path:
    value = os.environ.get(CACHE_ENV)
    return Path(value).resolve() if value else DATA_DIR / "cache"


def _log(message: str) -> None:
    print(message, flush=True)


def _load(config_dir: Path) -> Config:
    return load_config(config_dir)


def _verified_inputs(cfg: Config, cache: Path) -> None:
    problems = fetch.verify(cfg.sources.all_files(), cache / cfg.sources.abo_dir)
    if problems:
        raise CliError("inputs are not in the cache:\n  " + "\n  ".join(problems))


def cmd_fetch(args: argparse.Namespace) -> None:
    cfg = _load(args.config_dir)
    cache = cache_dir()
    target = cache / cfg.sources.abo_dir
    for source in cfg.sources.all_files():
        path, downloaded = fetch.fetch_file(source, target)
        _log(
            f"{'downloaded' if downloaded else 'cached    '} {path.name} "
            f"({path.stat().st_size:,} bytes, sha256 ok)"
        )
    if cfg.sources.model is None or args.abo_only:
        return
    started = time.monotonic()
    paths, built = model.ensure_model(
        cfg.sources.model, cache, compute_type=cfg.mt.compute_type, log=_log
    )
    if built:
        _log(
            f"model ready in {time.monotonic() - started:.1f} s "
            f"(peak RSS {memory.peak_rss_bytes() / 2**20:,.0f} MiB)"
        )
    else:
        _log(f"cached     model {paths.ct2_dir} (converted from the pinned zip)")


def cmd_profile(args: argparse.Namespace) -> None:
    cfg = _load(args.config_dir)
    cache = cache_dir()
    _verified_inputs(cfg, cache)
    started = time.monotonic()
    index = images.load_index(cfg.sources.images_path(cache))
    records = (r.record for r in abo.iter_records(cfg.sources.listing_paths(cache)))
    result = profile.build_profile(
        records, cfg.categories, cfg.glossary, index, cfg.sources.image_url_base
    )
    text = profile.render(result, cfg.categories)
    assemble.write_bytes_atomic(args.out, text.encode("utf-8"))
    _log(text)
    _log(f"profile written to {args.out} in {time.monotonic() - started:.1f} s")


def _same_path(a: Path, b: Path) -> bool:
    """Path equality that survives case differences on Windows, symlinks and ``..`` segments."""
    return os.path.normcase(os.path.realpath(a)) == os.path.normcase(os.path.realpath(b))


def _intra_threads(cfg: Config, override: int | None) -> int:
    return cfg.mt.intra_threads if override is None else override


def _unknown_pieces(spm_dir: Path) -> Callable[[str], Sequence[str]]:
    """The post-cache ``unk_mismatch`` check tokenizes with the model's ``source.spm``, so even a
    warm build (no model load) needs it; a missing file is a clear error, not a traceback."""
    loaded: list[Callable[[str], Sequence[str]]] = []

    def pieces(text: str) -> Sequence[str]:
        if not loaded:
            spm = spm_dir / ct2_adapter.SOURCE_SPM
            if not spm.exists():
                raise CliError(
                    f"{spm} is missing: a warm build still reads it for the unk_mismatch check "
                    "(run `python -m anc_data fetch`)"
                )
            loaded.append(ct2_adapter.load_unknown_pieces(spm_dir))
        return loaded[0](text)

    return pieces


def _translator(
    kind: str, cfg: Config, cache: Path, intra_threads: int | None, tm: Path | None = None
) -> translate.QaTranslator:
    if kind == "fake":
        return translate.fake_translator(FakeTranslator(), cfg.mt)
    source = cfg.sources.model
    if source is None:
        raise CliError("config/sources.yaml has no models.opus_mt entry")
    paths = model.model_paths(source, cache, cfg.mt.compute_type)
    threads = _intra_threads(cfg, intra_threads)

    def engine() -> translate.Engine:
        if not model.is_ready(source, paths):
            raise CliError(f"the MT model is not in {paths.root} (run `python -m anc_data fetch`)")
        _log(f"loading {paths.ct2_dir} ({cfg.mt.compute_type}, intra_threads={threads})")
        return ct2_adapter.load_engine(
            paths.ct2_dir, paths.spm_dir, compute_type=cfg.mt.compute_type, intra_threads=threads
        )

    description = model.describe(source, cfg.mt)
    return translate.QaTranslator(
        engine,
        cfg.mt,
        fingerprint=description["fingerprint"],
        description=description,
        cache=TranslationCache(tm if tm is not None else cache / TM_PATH),
        unknown_pieces=_unknown_pieces(paths.spm_dir),
        log=_log,
    )


def write_run_stats(
    path: Path,
    section: str,
    translator: translate.QaTranslator,
    *,
    wall_seconds: float,
    intra_threads: int,
) -> bool:
    """Rewrite ``section`` of ``run-stats.json`` with this run's facts, only after cache misses."""
    stats = translator.stats
    if stats.misses == 0:
        _log(f"{path.name}: unchanged (no cache misses)")
        return False
    existing: dict[str, Any] = {}
    if path.exists():
        loaded = json.loads(path.read_bytes().decode("utf-8"))
        existing = loaded if isinstance(loaded, dict) else {}
    seconds = stats.translate_seconds
    existing[section] = {
        "wallSeconds": round(wall_seconds, 1),
        "translateSeconds": round(seconds, 1),
        "segmentsRequested": stats.requested,
        "cacheHits": stats.hits,
        "cacheMisses": stats.misses,
        "retries": stats.retries,
        "sourceTokens": stats.source_tokens,
        "targetTokens": stats.target_tokens,
        "targetTokensPerSecond": round(stats.target_tokens / seconds, 1) if seconds else None,
        "segmentsPerSecond": round(stats.misses / seconds, 2) if seconds else None,
        "outcomes": dict(sorted(stats.outcomes.items())),
        "peakRssMiB": round(memory.peak_rss_bytes() / 2**20, 1),
        "intraThreads": intra_threads,
        "cpuCount": os.cpu_count(),
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        **ct2_adapter.versions(),
    }
    ordered = dict(sorted(existing.items()))
    assemble.write_bytes_atomic(path, assemble.render_json(ordered))
    _log(f"{path.name}: {section} section rewritten")
    return True


def cmd_build(args: argparse.Namespace) -> None:
    out_dir: Path = args.out.resolve()
    if args.translator == "fake" and _same_path(out_dir, DEFAULT_SEED_DIR):
        raise CliError(
            "refusing to write fake translations to data/seed; pass --out (e.g. data/out/fake)"
        )
    cfg = _load(args.config_dir)
    cache = cache_dir()
    translator = _translator(args.translator, cfg, cache, args.intra_threads, args.tm)
    _verified_inputs(cfg, cache)
    started = time.monotonic()

    index = images.load_index(cfg.sources.images_path(cache))
    records = (r.record for r in abo.iter_records(cfg.sources.listing_paths(cache)))
    try:
        selection = select.select(
            records, cfg.categories, cfg.glossary, index, cfg.sources.image_url_base
        )
    except select.SelectionError as exc:
        raise CliError(str(exc)) from exc
    for warning in selection.warnings:
        _log(f"warning: {warning}")
    _log(f"selected {len(selection.items)} products: {selection.per_root}")
    _log(f"rejected records: {selection.rejections}; variant drops: {selection.variant_drops}")

    translations = assemble.translate_all(selection.items, translator, cfg.glossary)
    stats = translator.stats
    _log(
        f"translation: {len(translations.texts)} unique segments, {stats.hits} cache hits, "
        f"{stats.misses} translated, {stats.retries} retried; outcomes {translations.outcomes}; "
        f"first-pass flags {translations.flags}"
    )
    document = assemble.build_document(selection, cfg.categories, cfg.glossary, translations)
    catalog_bytes = assemble.render_json(document)
    manifest = assemble.build_manifest(
        document=document,
        catalog_bytes=catalog_bytes,
        selection=selection,
        categories=cfg.categories,
        inputs=cfg.sources.all_files(),
        translator=translator.describe(),
        translations=translations,
    )
    assemble.write_outputs(out_dir, catalog_bytes, manifest)
    # NOTICE.md is a committed, hand-maintained file of data/seed, so a build checks everything
    # else.
    errors = _validate_dir(cfg, out_dir, check_notice=False)
    if errors:
        raise CliError("the built seed is invalid:\n  " + "\n  ".join(errors))
    wall = time.monotonic() - started
    if args.translator == "mt":
        write_run_stats(
            args.run_stats,
            "build",
            translator,
            wall_seconds=wall,
            intra_threads=_intra_threads(cfg, args.intra_threads),
        )
    _log(
        f"build ok: {manifest['counts']['categories']} categories, "
        f"{manifest['counts']['products']} products, "
        f"{manifest['translation']['segments']} segments ({translator.name}), catalog sha256 "
        f"{manifest['catalog']['sha256']}, {len(catalog_bytes):,} bytes -> {out_dir} "
        f"in {wall:.1f} s (peak RSS {memory.peak_rss_bytes() / 2**20:,.0f} MiB)"
    )


def _validate_dir(cfg: Config, seed_dir: Path, *, check_notice: bool) -> list[str]:
    return validate.validate_seed_dir(
        seed_dir,
        schema=validate.load_schema(SCHEMA_PATH),
        image_url_base=cfg.sources.image_url_base,
        bounds=cfg.categories.validation,
        fixtures=validate.fixture_slugs(COMMERCE_FIXTURES),
        check_notice=check_notice,
    )


def cmd_validate(args: argparse.Namespace) -> None:
    cfg = _load(args.config_dir)
    errors = _validate_dir(cfg, args.seed_dir, check_notice=not args.no_notice)
    if errors:
        raise CliError(f"{args.seed_dir} is invalid:\n  " + "\n  ".join(errors))
    _log(f"{args.seed_dir}: valid")


def _seed_translation(seed_dir: Path) -> dict[str, Any] | None:
    path = seed_dir / assemble.MANIFEST_FILE
    if not path.exists():
        return None
    manifest = json.loads(path.read_bytes().decode("utf-8"))
    block = manifest.get("translation") if isinstance(manifest, dict) else None
    return block if isinstance(block, dict) else None


def cmd_eval(args: argparse.Namespace) -> None:
    out_dir: Path = args.out_dir.resolve()
    if args.translator == "fake" and _same_path(out_dir, DEFAULT_EVAL_DIR):
        raise CliError(
            "refusing to write a fake-translation report to data/eval/mt; pass --out-dir"
        )
    cfg = _load(args.config_dir)
    cache = cache_dir()
    translator = _translator(args.translator, cfg, cache, args.intra_threads, args.tm)
    _verified_inputs(cfg, cache)
    started = time.monotonic()
    records = (r.record for r in abo.iter_records(cfg.sources.listing_paths(cache)))
    pairs = evaluate.collect_pairs(records)
    _log(
        f"pairs: {len(pairs.names)} names, {len(pairs.bullets)} bullets "
        f"({pairs.name_pairs_before_filters} name pairs before the filters); "
        f"dropped {dict(sorted(pairs.dropped.items()))}"
    )
    result = evaluate.evaluate(pairs, translator, seed_qa=_seed_translation(args.seed_dir))
    assemble.write_bytes_atomic(
        out_dir / REPORT_FILE, evaluate.render_report(result).encode("utf-8")
    )
    assemble.write_bytes_atomic(
        out_dir / METRICS_FILE, assemble.render_json(evaluate.metrics_json(result))
    )
    if args.translator == "mt":
        write_run_stats(
            args.run_stats,
            "eval",
            translator,
            wall_seconds=time.monotonic() - started,
            intra_threads=_intra_threads(cfg, args.intra_threads),
        )
    if result.status == evaluate.STATUS_INSUFFICIENT:
        raise CliError(
            f"insufficient pairs: {len(pairs.names)} usable name pairs, minimum "
            f"{evaluate.MIN_NAME_PAIRS}; no smoke floor applied, the owner decides (ADR-0011)"
        )
    for unit in (result.names, result.bullets):
        if unit is not None:
            _log(
                f"{len(unit.pairs)} pairs: "
                + ", ".join(
                    f"{evaluate.METRIC_LABELS[m]} {unit.mt[m]['score']} "
                    f"[{unit.mt[m]['ciLow']}, {unit.mt[m]['ciHigh']}] "
                    f"(identity {unit.identity[m]['score']})"
                    for m in evaluate.METRICS
                )
            )
    floor = result.floor
    _log(f"smoke floor: {floor}; report -> {out_dir / REPORT_FILE}")
    if result.status == evaluate.STATUS_FLOOR_FAILED:
        raise CliError(
            f"smoke floor failed: MT chrF on {evaluate.FLOOR_UNIT} does not beat the identity "
            f"baseline by {evaluate.SMOKE_MARGIN} points (ADR-0011); do not commit the seed"
        )


def _translator_args(p: argparse.ArgumentParser, default: str) -> None:
    p.add_argument("--translator", choices=["fake", "mt"], default=default)
    p.add_argument(
        "--intra-threads",
        type=int,
        default=None,
        help="CTranslate2 intra_threads (default: config/mt.yaml; 0 = CTranslate2's default)",
    )
    p.add_argument(
        "--run-stats",
        type=Path,
        default=DEFAULT_EVAL_DIR / RUN_STATS_FILE,
        help="run facts, rewritten only after cache misses (default data/eval/mt/run-stats.json)",
    )
    p.add_argument(
        "--tm",
        type=Path,
        default=None,
        help="translation cache file (default $ANC_DATA_CACHE/mt/tm.sqlite3); an empty one "
        "re-measures a cold run (pair it with a scratch --out/--out-dir)",
    )


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="python -m anc_data", description="ABO -> bilingual seed pipeline"
    )
    root.add_argument(
        "--config-dir", type=Path, default=DEFAULT_CONFIG_DIR, help="directory with the YAML config"
    )
    sub = root.add_subparsers(dest="command", required=True)

    f = sub.add_parser(
        "fetch",
        help="download the ABO inputs and the OPUS-MT model into $ANC_DATA_CACHE (SHA-256 pinned)",
    )
    f.add_argument("--abo-only", action="store_true", help="skip the MT model")
    f.set_defaults(func=cmd_fetch)
    p = sub.add_parser("profile", help="count product types, languages and the tr_TR pairing shape")
    p.add_argument("--out", type=Path, default=DEFAULT_PROFILE_OUT)
    p.set_defaults(func=cmd_profile)

    b = sub.add_parser("build", help="select, clean, translate, assemble and validate the seed")
    _translator_args(b, "mt")
    b.add_argument(
        "--out", type=Path, default=DEFAULT_SEED_DIR, help="output directory (default data/seed)"
    )
    b.set_defaults(func=cmd_build)

    e = sub.add_parser("eval", help="evaluate MT against native tr_TR (ADR-0011)")
    _translator_args(e, "mt")
    e.add_argument(
        "--out-dir", type=Path, default=DEFAULT_EVAL_DIR, help="report directory (data/eval/mt)"
    )
    e.add_argument(
        "--seed-dir", type=Path, default=DEFAULT_SEED_DIR, help="seed whose QA counts to report"
    )
    e.set_defaults(func=cmd_eval)

    v = sub.add_parser("validate", help="validate a seed directory")
    v.add_argument("--seed-dir", type=Path, default=DEFAULT_SEED_DIR)
    v.add_argument(
        "--no-notice", action="store_true", help="skip the NOTICE.md check (build outputs)"
    )
    v.set_defaults(func=cmd_validate)
    return root


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        args.func(args)
    except (CliError, fetch.FetchError, abo.AboFormatError, model.ModelError) as exc:
        print(f"error: {exc}", file=sys.stderr, flush=True)
        return 1
    return 0
