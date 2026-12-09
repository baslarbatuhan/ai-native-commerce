"""Typed loaders and validation for ``config/*.yaml``.

Every check that protects the seed's correctness fails loudly with ``ConfigError``: a product type
mapped to two roots or to no/two leaves of a root with leaves, unquoted or malformed price bounds,
``min >= max``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Any

import yaml

SOURCES_FILE = "sources.yaml"
CATEGORIES_FILE = "categories.yaml"
GLOSSARY_FILE = "glossary.tr.yaml"
MT_FILE = "mt.yaml"

_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_FILE_NAME = re.compile(r"^[A-Za-z0-9._-]+$")
_KEY_SEGMENT = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_PRICE = re.compile(r"^(0|[1-9][0-9]{0,9})\.[0-9]{2}$")


class ConfigError(ValueError):
    """A config file is missing, malformed or inconsistent."""


def _load_yaml(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as handle:
            return yaml.safe_load(handle)
    except FileNotFoundError as exc:
        raise ConfigError(f"{path}: not found") from exc
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path}: invalid YAML ({exc})") from exc


def _mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise ConfigError(f"{where}: expected a mapping")
    return value


def _list(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise ConfigError(f"{where}: expected a list")
    return value


def _str(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where}: expected a non-empty string")
    return value


def _int(value: Any, where: str, minimum: int = 0) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ConfigError(f"{where}: expected an integer >= {minimum}")
    return value


# --- sources.yaml ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class SourceFile:
    name: str
    url: str
    sha256: str


@dataclass(frozen=True)
class ModelSource:
    """The OPUS-MT zip (ADR-0009) and the cache directory it is converted into."""

    file: SourceFile
    dir: str

    def model_dir(self, cache_dir: Path) -> Path:
        return cache_dir / MODELS_DIR / self.dir


MODELS_DIR = "models"


@dataclass(frozen=True)
class Sources:
    listings: tuple[SourceFile, ...]
    images: SourceFile
    image_url_base: str
    abo_dir: str = "abo"
    # Absent in test workspaces that never translate with the model.
    model: ModelSource | None = None

    def all_files(self) -> tuple[SourceFile, ...]:
        return (*self.listings, self.images)

    def listing_paths(self, cache_dir: Path) -> list[Path]:
        """Listing files in ``sources.yaml`` order (never directory order)."""
        return [cache_dir / self.abo_dir / f.name for f in self.listings]

    def images_path(self, cache_dir: Path) -> Path:
        return cache_dir / self.abo_dir / self.images.name


def _source_file(raw: Any, where: str) -> SourceFile:
    entry = _mapping(raw, where)
    name = _str(entry.get("name"), f"{where}.name")
    url = _str(entry.get("url"), f"{where}.url")
    sha = _str(entry.get("sha256"), f"{where}.sha256")
    if not _FILE_NAME.match(name):
        raise ConfigError(f"{where}.name: {name!r} is not a plain file name")
    if not url.startswith("https://"):
        raise ConfigError(f"{where}.url: only https URLs are allowed ({url!r})")
    if not _SHA256.match(sha):
        raise ConfigError(f"{where}.sha256: expected 64 lowercase hex characters")
    return SourceFile(name, url, sha)


def load_sources(path: Path) -> Sources:
    raw = _mapping(_load_yaml(path), str(path))
    abo = _mapping(raw.get("abo"), f"{path}: abo")
    listings = tuple(
        _source_file(entry, f"{path}: abo.listings[{i}]")
        for i, entry in enumerate(_list(abo.get("listings"), f"{path}: abo.listings"))
    )
    if not listings:
        raise ConfigError(f"{path}: abo.listings is empty")
    images = _source_file(abo.get("images"), f"{path}: abo.images")
    names = [f.name for f in (*listings, images)]
    if len(set(names)) != len(names):
        raise ConfigError(f"{path}: duplicate file names in abo")
    base = _str(abo.get("image_url_base"), f"{path}: abo.image_url_base")
    if not base.startswith("https://") or not base.endswith("/"):
        raise ConfigError(f"{path}: abo.image_url_base must be an https URL ending in '/'")
    model: ModelSource | None = None
    if "models" in raw:
        models = _mapping(raw.get("models"), f"{path}: models")
        opus = _mapping(models.get("opus_mt"), f"{path}: models.opus_mt")
        model_dir = _str(opus.get("dir"), f"{path}: models.opus_mt.dir")
        if not _FILE_NAME.match(model_dir):
            raise ConfigError(f"{path}: models.opus_mt.dir {model_dir!r} is not a plain name")
        model = ModelSource(
            _source_file(opus.get("file"), f"{path}: models.opus_mt.file"), model_dir
        )
    return Sources(listings, images, base, model=model)


# --- categories.yaml ------------------------------------------------------------------------------


@dataclass(frozen=True)
class LocalizedName:
    en: str
    tr: str


@dataclass(frozen=True)
class Leaf:
    key: str  # full key, "<root>/<leaf>"
    position: int
    name: LocalizedName
    product_types: tuple[str, ...]
    # Casefolded name phrases that exclude a listing from this leaf (matched at a word start).
    excluded_name_terms: tuple[str, ...] = ()


@dataclass(frozen=True)
class Root:
    key: str
    position: int
    name: LocalizedName
    product_types: tuple[str, ...]
    price_min: Decimal
    price_max: Decimal
    leaves: tuple[Leaf, ...]
    # Name exclusion terms that apply to every product of the root (and all its leaves).
    excluded_name_terms: tuple[str, ...] = ()


@dataclass(frozen=True)
class Selection:
    version: str
    quota: int
    min_per_root: int
    excluded_product_types: frozenset[str]


@dataclass(frozen=True)
class Validation:
    per_root_min: int
    per_root_max: int
    total_min: int
    total_max: int
    max_file_bytes: int


@dataclass(frozen=True)
class Placement:
    root: str
    category_key: str  # the leaf key, or the root key when the root has no leaves


@dataclass(frozen=True)
class Categories:
    selection: Selection
    validation: Validation
    roots: tuple[Root, ...]
    placements: Mapping[str, Placement] = field(repr=False)

    def root(self, key: str) -> Root:
        for root in self.roots:
            if root.key == key:
                return root
        raise KeyError(key)

    def excluded_name_terms(self, category_key: str) -> tuple[str, ...]:
        """Name exclusion terms for a placement: the root's terms, then the leaf's."""
        root_key = category_key.split("/", 1)[0]
        for root in self.roots:
            if root.key == root_key:
                leaf_terms = next(
                    (leaf.excluded_name_terms for leaf in root.leaves if leaf.key == category_key),
                    (),
                )
                return (*root.excluded_name_terms, *leaf_terms)
        return ()


def _name(raw: Any, where: str) -> LocalizedName:
    entry = _mapping(raw, where)
    return LocalizedName(_str(entry.get("en"), f"{where}.en"), _str(entry.get("tr"), f"{where}.tr"))


def parse_price_bound(value: Any, where: str) -> Decimal:
    """Price bounds are quoted strings (``"799.90"``) ending in ``9.90``; YAML floats fail."""
    if not isinstance(value, str):
        raise ConfigError(
            f"{where}: price bounds must be quoted strings (got {type(value).__name__} {value!r})"
        )
    if not _PRICE.match(value):
        raise ConfigError(f"{where}: {value!r} is not a decimal amount with two decimals")
    if not value.endswith("9.90"):
        raise ConfigError(f"{where}: {value!r} must end in 9.90")
    return Decimal(value)


def _types(raw: Any, where: str) -> tuple[str, ...]:
    values = tuple(_str(v, where) for v in _list(raw, where))
    if len(set(values)) != len(values):
        raise ConfigError(f"{where}: duplicate product types")
    return values


def _name_terms(raw: Any, where: str) -> tuple[str, ...]:
    """Name exclusion phrases: non-empty, casefolded, whitespace-collapsed, unique."""
    terms = tuple(" ".join(_str(v, where).casefold().split()) for v in _list(raw, where))
    if len(set(terms)) != len(terms):
        raise ConfigError(f"{where}: duplicate terms")
    return terms


def _key_segment(raw: Any, where: str) -> str:
    key = _str(raw, where)
    if not _KEY_SEGMENT.match(key):
        raise ConfigError(f"{where}: {key!r} is not a valid key segment")
    return key


def parse_categories(raw_doc: Any, where: str = "categories") -> Categories:
    doc = _mapping(raw_doc, where)
    sel = _mapping(doc.get("selection"), f"{where}: selection")
    selection = Selection(
        version=_str(sel.get("version"), f"{where}: selection.version"),
        quota=_int(sel.get("quota"), f"{where}: selection.quota", 1),
        min_per_root=_int(sel.get("min_per_root"), f"{where}: selection.min_per_root", 1),
        excluded_product_types=frozenset(
            _types(
                sel.get("excluded_product_types", []), f"{where}: selection.excluded_product_types"
            )
        ),
    )
    if selection.min_per_root > selection.quota:
        raise ConfigError(f"{where}: selection.min_per_root must be <= quota")
    val = _mapping(doc.get("validation"), f"{where}: validation")
    per_root = _list(val.get("per_root"), f"{where}: validation.per_root")
    total = _list(val.get("total"), f"{where}: validation.total")
    if len(per_root) != 2 or len(total) != 2:
        raise ConfigError(f"{where}: validation.per_root and validation.total are [min, max] pairs")
    validation = Validation(
        per_root_min=_int(per_root[0], f"{where}: validation.per_root[0]"),
        per_root_max=_int(per_root[1], f"{where}: validation.per_root[1]"),
        total_min=_int(total[0], f"{where}: validation.total[0]"),
        total_max=_int(total[1], f"{where}: validation.total[1]"),
        max_file_bytes=_int(val.get("max_file_mb"), f"{where}: validation.max_file_mb", 1)
        * 1024
        * 1024,
    )

    roots: list[Root] = []
    placements: dict[str, Placement] = {}
    seen_keys: set[str] = set()
    for position, raw_root in enumerate(_list(doc.get("roots"), f"{where}: roots")):
        rw = f"{where}: roots[{position}]"
        entry = _mapping(raw_root, rw)
        key = _key_segment(entry.get("key"), f"{rw}.key")
        if key in seen_keys:
            raise ConfigError(f"{rw}: duplicate root key {key!r}")
        seen_keys.add(key)
        price = _mapping(entry.get("price"), f"{rw}.price")
        lo = parse_price_bound(price.get("min"), f"{rw}.price.min")
        hi = parse_price_bound(price.get("max"), f"{rw}.price.max")
        if lo >= hi:
            raise ConfigError(f"{rw}.price: min {lo} must be < max {hi}")
        types = _types(entry.get("product_types"), f"{rw}.product_types")
        if not types:
            raise ConfigError(f"{rw}.product_types: at least one product type is required")
        for t in types:
            if t in selection.excluded_product_types:
                raise ConfigError(
                    f"{rw}: product type {t} is excluded by selection.excluded_product_types"
                )
            if t in placements:
                raise ConfigError(
                    f"{rw}: product type {t} is mapped to more than one root "
                    f"({placements[t].root!r}, {key!r})"
                )
            placements[t] = Placement(key, key)

        leaves: list[Leaf] = []
        leaf_of: dict[str, str] = {}
        leaf_keys: set[str] = set()
        for leaf_position, raw_leaf in enumerate(_list(entry.get("leaves", []), f"{rw}.leaves")):
            lw = f"{rw}.leaves[{leaf_position}]"
            leaf_entry = _mapping(raw_leaf, lw)
            leaf_key = f"{key}/{_key_segment(leaf_entry.get('key'), f'{lw}.key')}"
            if leaf_key in leaf_keys:
                raise ConfigError(f"{lw}: duplicate leaf key {leaf_key!r}")
            leaf_keys.add(leaf_key)
            leaf_types = _types(leaf_entry.get("product_types"), f"{lw}.product_types")
            for t in leaf_types:
                if t not in types:
                    raise ConfigError(f"{lw}: product type {t} is not listed in root {key!r}")
                if t in leaf_of:
                    raise ConfigError(
                        f"{lw}: product type {t} is mapped to more than one leaf "
                        f"({leaf_of[t]!r}, {leaf_key!r})"
                    )
                leaf_of[t] = leaf_key
            leaves.append(
                Leaf(
                    leaf_key,
                    leaf_position,
                    _name(leaf_entry.get("name"), f"{lw}.name"),
                    leaf_types,
                    _name_terms(
                        leaf_entry.get("excluded_name_terms", []), f"{lw}.excluded_name_terms"
                    ),
                )
            )
        if len(leaves) > 4:
            raise ConfigError(f"{rw}: at most 4 leaves per root")
        if leaves:
            for t in types:
                if t not in leaf_of:
                    raise ConfigError(
                        f"{rw}: product type {t} is mapped to no leaf of root {key!r}"
                    )
                placements[t] = Placement(key, leaf_of[t])
        roots.append(
            Root(
                key,
                position,
                _name(entry.get("name"), f"{rw}.name"),
                types,
                lo,
                hi,
                tuple(leaves),
                _name_terms(entry.get("excluded_name_terms", []), f"{rw}.excluded_name_terms"),
            )
        )
    if not roots:
        raise ConfigError(f"{where}: roots is empty")
    return Categories(selection, validation, tuple(roots), placements)


def load_categories(path: Path) -> Categories:
    return parse_categories(_load_yaml(path), str(path))


# --- glossary.tr.yaml -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Glossary:
    """Hand-written Turkish for standardized colours, looked up by casefolded English value."""

    colors: Mapping[str, str]

    def color(self, english: str) -> str | None:
        return self.colors.get(english.casefold())


def parse_glossary(raw_doc: Any, where: str = "glossary") -> Glossary:
    doc = _mapping(raw_doc, where)
    colors: dict[str, str] = {}
    for en, tr in _mapping(doc.get("colors"), f"{where}: colors").items():
        en_s = _str(en, f"{where}: colors key")
        key = en_s.casefold()
        if key in colors:
            raise ConfigError(f"{where}: colors has {en_s!r} twice (keys are case-insensitive)")
        colors[key] = _str(tr, f"{where}: colors[{en_s!r}]")
    return Glossary(colors)


def load_glossary(path: Path) -> Glossary:
    return parse_glossary(_load_yaml(path), str(path))


# --- mt.yaml --------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Decoding:
    """CTranslate2 ``translate_batch`` options (the retry overrides some of them)."""

    beam_size: int
    max_decoding_length: int
    max_batch_size: int
    repetition_penalty: Fraction = Fraction(1)
    no_repeat_ngram_size: int = 0

    def as_json(self) -> dict[str, Any]:
        return {
            "beamSize": self.beam_size,
            "maxDecodingLength": self.max_decoding_length,
            "maxBatchSize": self.max_batch_size,
            "repetitionPenalty": _fraction_text(self.repetition_penalty),
            "noRepeatNgramSize": self.no_repeat_ngram_size,
        }


@dataclass(frozen=True)
class QaSettings:
    min_chars: int
    ratio_min: Fraction
    ratio_max: Fraction
    repeat_ngram: int
    repeat_times: int
    untranslated_min_words: int

    def as_json(self) -> dict[str, Any]:
        return {
            "minChars": self.min_chars,
            "lengthRatio": [_fraction_text(self.ratio_min), _fraction_text(self.ratio_max)],
            "repeatNgram": self.repeat_ngram,
            "repeatTimes": self.repeat_times,
            "untranslatedMinWords": self.untranslated_min_words,
        }


@dataclass(frozen=True)
class MtSettings:
    compute_type: str
    intra_threads: int  # machine-specific; never part of the fingerprint
    chunk_size: int
    decoding: Decoding
    retry: Decoding
    qa: QaSettings

    def fingerprint_json(self) -> dict[str, Any]:
        """Settings that change the translations (so they key the cache); not ``intra_threads``."""
        return {
            "computeType": self.compute_type,
            "decoding": self.decoding.as_json(),
            "retry": self.retry.as_json(),
            "qa": self.qa.as_json(),
        }


def _fraction_text(value: Fraction) -> str:
    """Exact decimal text of a config fraction (``Fraction("1.2")`` -> ``"1.2"``)."""
    return format(Decimal(value.numerator) / Decimal(value.denominator), "f")


_DECIMAL_TEXT = re.compile(r"^[0-9]+(?:\.[0-9]+)?$")


def _fraction(value: Any, where: str) -> Fraction:
    """A decimal number written as a quoted string or a YAML number, kept exact."""
    text = value if isinstance(value, str) else str(value)
    if isinstance(value, bool) or not _DECIMAL_TEXT.match(text):
        raise ConfigError(f"{where}: expected a non-negative decimal number")
    return Fraction(text)


COMPUTE_TYPES = frozenset({"int8", "int8_float32", "int16", "float32"})


def parse_mt(raw_doc: Any, where: str = "mt") -> MtSettings:
    doc = _mapping(raw_doc, where)
    runtime = _mapping(doc.get("runtime"), f"{where}: runtime")
    compute_type = _str(runtime.get("compute_type"), f"{where}: runtime.compute_type")
    if compute_type not in COMPUTE_TYPES:
        raise ConfigError(f"{where}: runtime.compute_type {compute_type!r} is not a CPU type")
    dec = _mapping(doc.get("decoding"), f"{where}: decoding")
    decoding = Decoding(
        beam_size=_int(dec.get("beam_size"), f"{where}: decoding.beam_size", 1),
        max_decoding_length=_int(
            dec.get("max_decoding_length"), f"{where}: decoding.max_decoding_length", 1
        ),
        max_batch_size=_int(dec.get("max_batch_size"), f"{where}: decoding.max_batch_size", 1),
    )
    ret = _mapping(doc.get("retry"), f"{where}: retry")
    retry = Decoding(
        beam_size=_int(ret.get("beam_size"), f"{where}: retry.beam_size", 1),
        max_decoding_length=decoding.max_decoding_length,
        max_batch_size=decoding.max_batch_size,
        repetition_penalty=_fraction(
            ret.get("repetition_penalty", "1"), f"{where}: retry.repetition_penalty"
        ),
        no_repeat_ngram_size=_int(
            ret.get("no_repeat_ngram_size", 0), f"{where}: retry.no_repeat_ngram_size"
        ),
    )
    qa = _mapping(doc.get("qa"), f"{where}: qa")
    ratio = _list(qa.get("length_ratio"), f"{where}: qa.length_ratio")
    if len(ratio) != 2:
        raise ConfigError(f"{where}: qa.length_ratio is a [min, max] pair")
    ratio_min = _fraction(ratio[0], f"{where}: qa.length_ratio[0]")
    ratio_max = _fraction(ratio[1], f"{where}: qa.length_ratio[1]")
    if not 0 < ratio_min < ratio_max:
        raise ConfigError(f"{where}: qa.length_ratio needs 0 < min < max")
    return MtSettings(
        compute_type=compute_type,
        intra_threads=_int(runtime.get("intra_threads", 0), f"{where}: runtime.intra_threads"),
        chunk_size=_int(runtime.get("chunk_size"), f"{where}: runtime.chunk_size", 1),
        decoding=decoding,
        retry=retry,
        qa=QaSettings(
            min_chars=_int(qa.get("min_chars"), f"{where}: qa.min_chars", 1),
            ratio_min=ratio_min,
            ratio_max=ratio_max,
            repeat_ngram=_int(qa.get("repeat_ngram"), f"{where}: qa.repeat_ngram", 1),
            repeat_times=_int(qa.get("repeat_times"), f"{where}: qa.repeat_times", 2),
            untranslated_min_words=_int(
                qa.get("untranslated_min_words"), f"{where}: qa.untranslated_min_words", 1
            ),
        ),
    )


def load_mt(path: Path) -> MtSettings:
    return parse_mt(_load_yaml(path), str(path))


@dataclass(frozen=True)
class Config:
    sources: Sources
    categories: Categories
    glossary: Glossary
    mt: MtSettings


def load_config(config_dir: Path) -> Config:
    return Config(
        load_sources(config_dir / SOURCES_FILE),
        load_categories(config_dir / CATEGORIES_FILE),
        load_glossary(config_dir / GLOSSARY_FILE),
        load_mt(config_dir / MT_FILE),
    )
