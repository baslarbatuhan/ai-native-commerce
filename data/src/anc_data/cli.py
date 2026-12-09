"""``python -m anc_data {fetch,profile,build,eval,validate}``.

This module is the only place that reads ``ANC_DATA_CACHE`` (default ``data/cache``, gitignored).
Paths default to the ``data/`` project (the package is installed in editable mode by ``uv sync``)
and the repository around it.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from collections.abc import Sequence
from pathlib import Path

from anc_data import abo, assemble, fetch, images, profile, select, validate
from anc_data.config import Config, load_config
from anc_data.translator import FakeTranslator, Translator

DATA_DIR = Path(__file__).resolve().parents[2]
REPO_ROOT = DATA_DIR.parent
DEFAULT_CONFIG_DIR = DATA_DIR / "config"
DEFAULT_SEED_DIR = DATA_DIR / "seed"
DEFAULT_PROFILE_OUT = DATA_DIR / "eval" / "abo-profile.md"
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
    target = cache_dir() / cfg.sources.abo_dir
    for source in cfg.sources.all_files():
        path, downloaded = fetch.fetch_file(source, target)
        _log(
            f"{'downloaded' if downloaded else 'cached    '} {path.name} "
            f"({path.stat().st_size:,} bytes, sha256 ok)"
        )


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


def _translator(kind: str) -> Translator:
    if kind == "fake":
        return FakeTranslator()
    raise CliError("--translator mt is added in 1.2 T4 (OPUS-MT via CTranslate2, ADR-0009)")


def cmd_build(args: argparse.Namespace) -> None:
    out_dir: Path = args.out.resolve()
    if args.translator == "fake" and _same_path(out_dir, DEFAULT_SEED_DIR):
        raise CliError(
            "refusing to write fake translations to data/seed; pass --out (e.g. data/out/fake)"
        )
    translator = _translator(args.translator)
    cfg = _load(args.config_dir)
    cache = cache_dir()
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
    document = assemble.build_document(selection, cfg.categories, cfg.glossary, translations)
    catalog_bytes = assemble.render_json(document)
    manifest = assemble.build_manifest(
        document=document,
        catalog_bytes=catalog_bytes,
        selection=selection,
        categories=cfg.categories,
        inputs=cfg.sources.all_files(),
        translator={"kind": translator.name},
        translations=translations,
    )
    assemble.write_outputs(out_dir, catalog_bytes, manifest)
    # NOTICE.md is a committed, hand-maintained file of data/seed (1.2 T4), so a build checks
    # everything else.
    errors = _validate_dir(cfg, out_dir, check_notice=False)
    if errors:
        raise CliError("the built seed is invalid:\n  " + "\n  ".join(errors))
    _log(
        f"build ok: {manifest['counts']['categories']} categories, "
        f"{manifest['counts']['products']} products, "
        f"{manifest['translation']['segments']} segments ({translator.name}), catalog sha256 "
        f"{manifest['catalog']['sha256']}, {len(catalog_bytes):,} bytes -> {out_dir} "
        f"in {time.monotonic() - started:.1f} s"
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


def cmd_eval(_args: argparse.Namespace) -> None:
    raise CliError("eval is added in 1.2 T4 (MT evaluation against native tr_TR, ADR-0011)")


def parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(
        prog="python -m anc_data", description="ABO -> bilingual seed pipeline"
    )
    root.add_argument(
        "--config-dir", type=Path, default=DEFAULT_CONFIG_DIR, help="directory with the YAML config"
    )
    sub = root.add_subparsers(dest="command", required=True)

    sub.add_parser(
        "fetch", help="download the ABO inputs into $ANC_DATA_CACHE (SHA-256 pinned)"
    ).set_defaults(func=cmd_fetch)
    p = sub.add_parser("profile", help="count product types, languages and the tr_TR pairing shape")
    p.add_argument("--out", type=Path, default=DEFAULT_PROFILE_OUT)
    p.set_defaults(func=cmd_profile)

    b = sub.add_parser("build", help="select, clean, translate, assemble and validate the seed")
    b.add_argument("--translator", choices=["fake", "mt"], default="mt")
    b.add_argument(
        "--out", type=Path, default=DEFAULT_SEED_DIR, help="output directory (default data/seed)"
    )
    b.set_defaults(func=cmd_build)

    sub.add_parser("eval", help="evaluate MT against native tr_TR (1.2 T4)").set_defaults(
        func=cmd_eval
    )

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
    except (CliError, fetch.FetchError, abo.AboFormatError) as exc:
        print(f"error: {exc}", file=sys.stderr, flush=True)
        return 1
    return 0
