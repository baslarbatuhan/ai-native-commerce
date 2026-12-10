"""The OPUS-MT model in the cache: download, extract, convert (via ``ct2_adapter``), fingerprint.

``$ANC_DATA_CACHE/models/<dir>/`` ends up holding ``ct2-<compute type>/`` (the converted model),
``source.spm``, ``target.spm`` and ``model.json`` (the zip SHA-256 it was converted from). The zip
and the extracted ``.npz`` (~0.9 GB each) are deleted after a successful conversion; a ready model
is never downloaded again. This module never imports ``ctranslate2``: conversion goes through the
adapter (tested).
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from anc_data import fetch
from anc_data.config import ModelSource, MtSettings
from anc_data.mt import ct2_adapter, translate

MODEL_NAME = "opus-mt-tc-big-en-tr"
MARKER = "model.json"
DECODER_YML = "decoder.yml"
EXTRACT_DIR = "extract"

Converter = Callable[..., Path]


class ModelError(RuntimeError):
    """The model zip is not the expected OPUS-MT release or could not be converted."""


@dataclass(frozen=True)
class ModelPaths:
    root: Path
    ct2_dir: Path
    spm_dir: Path


def model_paths(source: ModelSource, cache_dir: Path, compute_type: str) -> ModelPaths:
    root = source.model_dir(cache_dir)
    return ModelPaths(root, root / f"ct2-{compute_type}", root)


def is_ready(source: ModelSource, paths: ModelPaths) -> bool:
    marker = paths.root / MARKER
    if not marker.exists():
        return False
    try:
        recorded = json.loads(marker.read_bytes().decode("utf-8"))
    except UnicodeDecodeError, json.JSONDecodeError:
        return False
    return (
        isinstance(recorded, dict)
        and recorded.get("zipSha256") == source.file.sha256
        and recorded.get("ct2Dir") == paths.ct2_dir.name
        and (paths.ct2_dir / "model.bin").exists()
        and (paths.spm_dir / ct2_adapter.SOURCE_SPM).exists()
        and (paths.spm_dir / ct2_adapter.TARGET_SPM).exists()
    )


def _plain_member(name: Any, where: str) -> str:
    if (
        not isinstance(name, str)
        or not name
        or name != os.path.basename(name)
        or name in {".", ".."}
    ):
        raise ModelError(f"{where}: {name!r} is not a plain file name in the zip")
    return name


def required_members(archive: zipfile.ZipFile) -> list[str]:
    """``decoder.yml``, the model and vocab files it names, and the two SentencePiece models."""
    try:
        decoder = yaml.safe_load(archive.read(DECODER_YML).decode("utf-8"))
    except KeyError as exc:
        raise ModelError(f"the zip has no {DECODER_YML}") from exc
    if not isinstance(decoder, dict):
        raise ModelError(f"{DECODER_YML} is not a mapping")
    names = [DECODER_YML, ct2_adapter.SOURCE_SPM, ct2_adapter.TARGET_SPM]
    for key in ("models", "vocabs"):
        values = decoder.get(key)
        if not isinstance(values, list) or not values:
            raise ModelError(f"{DECODER_YML}: {key} must be a non-empty list")
        names += [_plain_member(v, f"{DECODER_YML}: {key}") for v in values]
    members = set(archive.namelist())
    unique = sorted(set(names))
    missing = [n for n in unique if n not in members]
    if missing:
        raise ModelError(f"the zip lacks {', '.join(missing)}")
    return unique


def extract(zip_path: Path, dest: Path) -> list[str]:
    """Extract only the required members, by plain name (no paths from the archive are used)."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    with zipfile.ZipFile(zip_path) as archive:
        names = required_members(archive)
        for name in names:
            with archive.open(name) as src, (dest / name).open("wb") as out:
                shutil.copyfileobj(src, out, fetch.CHUNK)
    return names


def ensure_model(
    source: ModelSource,
    cache_dir: Path,
    *,
    compute_type: str,
    opener: fetch.Opener | None = None,
    converter: Converter | None = None,
    log: Callable[[str], None] = lambda _m: None,
) -> tuple[ModelPaths, bool]:
    """A ready converted model in the cache; returns (paths, whether it was (re)built now)."""
    paths = model_paths(source, cache_dir, compute_type)
    if is_ready(source, paths):
        return paths, False
    zip_path, downloaded = (
        fetch.fetch_file(source.file, paths.root)
        if opener is None
        else fetch.fetch_file(source.file, paths.root, opener)
    )
    log(
        f"{'downloaded' if downloaded else 'cached    '} {zip_path.name} "
        f"({zip_path.stat().st_size:,} bytes, sha256 ok)"
    )
    extract_dir = paths.root / EXTRACT_DIR
    names = extract(zip_path, extract_dir)
    log(f"extracted {', '.join(names)}")
    tmp = paths.ct2_dir.with_name(paths.ct2_dir.name + ".tmp")
    if tmp.exists():
        shutil.rmtree(tmp)
    convert = converter or ct2_adapter.convert_opus_mt
    convert(extract_dir, tmp, quantization=compute_type)
    if not (tmp / "model.bin").exists():
        raise ModelError(f"the conversion wrote no model.bin into {tmp}")
    for spm in (ct2_adapter.SOURCE_SPM, ct2_adapter.TARGET_SPM):
        os.replace(extract_dir / spm, paths.spm_dir / spm)
    if paths.ct2_dir.exists():
        shutil.rmtree(paths.ct2_dir)
    os.replace(tmp, paths.ct2_dir)
    marker = {
        "model": MODEL_NAME,
        "zipSha256": source.file.sha256,
        "ct2Dir": paths.ct2_dir.name,
        "quantization": compute_type,
        **ct2_adapter.versions(),
    }
    (paths.root / MARKER).write_bytes((json.dumps(marker, indent=2) + "\n").encode("utf-8"))
    shutil.rmtree(extract_dir)
    zip_path.unlink()
    size = sum(f.stat().st_size for f in paths.ct2_dir.iterdir() if f.is_file())
    log(f"converted to {paths.ct2_dir} ({size:,} bytes, {compute_type}); zip and .npz deleted")
    return paths, True


def describe(source: ModelSource, settings: MtSettings) -> dict[str, Any]:
    """The manifest's translator block: model, tool versions, settings and the fingerprint."""
    facts: dict[str, Any] = {
        "kind": ct2_adapter.ENGINE_NAME,
        "pipeline": translate.PIPELINE_VERSION,
        "model": MODEL_NAME,
        "zipSha256": source.file.sha256,
        **ct2_adapter.versions(),
        **settings.fingerprint_json(),
    }
    canonical = json.dumps(facts, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    facts["fingerprint"] = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
    return facts
