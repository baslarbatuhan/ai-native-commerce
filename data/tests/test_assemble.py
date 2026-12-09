from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

import pytest
from pipeline_fixtures import Workspace, make_workspace

from anc_data import abo, assemble, images, select, validate
from anc_data.cli import COMMERCE_FIXTURES, SCHEMA_PATH
from anc_data.config import Config, load_config
from anc_data.mt.translate import fake_translator
from anc_data.translator import FAKE_PREFIX, FakeTranslator

SCHEMA = validate.load_schema(SCHEMA_PATH)


@pytest.fixture(scope="module")
def built(
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]]:
    ws = make_workspace(tmp_path_factory.mktemp("assemble"))
    cfg = load_config(ws.config_dir)
    index = images.load_index(cfg.sources.images_path(ws.cache_dir))
    records = [r.record for r in abo.iter_records(cfg.sources.listing_paths(ws.cache_dir))]
    selection = select.select(
        records, cfg.categories, cfg.glossary, index, cfg.sources.image_url_base
    )
    translations = assemble.translate_all(
        selection.items, fake_translator(FakeTranslator(), cfg.mt), cfg.glossary
    )
    document = assemble.build_document(selection, cfg.categories, cfg.glossary, translations)
    data = assemble.render_json(document)
    manifest = assemble.build_manifest(
        document=document,
        catalog_bytes=data,
        selection=selection,
        categories=cfg.categories,
        inputs=cfg.sources.all_files(),
        translator={"kind": "fake"},
        translations=translations,
    )
    return cfg, ws, document, data, manifest


def test_schema_valid(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    cfg, _, document, _, _ = built
    assert validate.schema_errors(document, SCHEMA) == []
    errors = validate.validate_document(
        document,
        schema=SCHEMA,
        image_url_base=cfg.sources.image_url_base,
        bounds=cfg.categories.validation,
        fixtures=validate.fixture_slugs(COMMERCE_FIXTURES),
    )
    assert errors == []


def schema_order(definition: str) -> list[str]:
    return list(SCHEMA["$defs"][definition]["properties"])


def test_members_in_schema_order(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    _, _, document, _, _ = built
    assert list(document) == list(SCHEMA["properties"])
    for category in document["categories"]:
        order = schema_order("Category")
        assert list(category) == [k for k in order if k in category]
    product_order = schema_order("Product")
    for product in document["products"]:
        assert list(product) == [k for k in product_order if k in product]
        assert list(product["name"]) == ["en", "tr"]
        assert list(product["price"]) == ["amount", "currency"]
        assert list(product.get("attributes", {})) == sorted(product.get("attributes", {}))
        for image in product["images"]:
            assert list(image) == ["url", "width", "height"]


def test_sorted_by_key_and_sku(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    _, _, document, _, _ = built
    keys = [c["key"] for c in document["categories"]]
    skus = [p["sku"] for p in document["products"]]
    assert keys == sorted(keys)
    assert skus == sorted(skus)


def test_byte_identical_twice(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    _, _, document, data, _ = built
    assert assemble.render_json(json.loads(data.decode("utf-8"))) == data
    assert assemble.render_json(document) == data


def test_lf_trailing_newline_and_raw_utf8(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    _, _, _, data, _ = built
    assert b"\r" not in data
    assert data.endswith(b"}\n")
    assert not data.endswith(b"\n\n")
    assert "Ayakkabı".encode() in data  # raw UTF-8, never ı
    assert b"\\u" not in data


def test_turkish_s_is_written_as_raw_bytes() -> None:
    data = assemble.render_json({"tr": "ş"})
    assert b"\xc5\x9f" in data
    assert b"\\u015f" not in data
    assert data == b'{\n  "tr": "\xc5\x9f"\n}\n'


def test_written_as_bytes_without_newline_translation(tmp_path: Path) -> None:
    catalog, manifest = assemble.write_outputs(tmp_path, b'{\n  "a": 1\n}\n', {"x": 1})
    assert catalog.read_bytes() == b'{\n  "a": 1\n}\n'
    assert manifest.read_bytes() == b'{\n  "x": 1\n}\n'
    assert not list(tmp_path.glob("*.tmp"))


def test_highlights_equal_length(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    _, _, document, _, _ = built
    for product in document["products"]:
        if "highlights" in product:
            assert len(product["highlights"]["en"]) == len(product["highlights"]["tr"])


def test_manifest_counts_and_checksum(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    cfg, _, document, data, manifest = built
    assert manifest["catalog"] == {
        "file": "catalog.v1.json",
        "sha256": hashlib.sha256(data).hexdigest(),
    }
    assert manifest["counts"]["products"] == len(document["products"]) == 10
    assert manifest["counts"]["categories"] == len(document["categories"]) == 4
    assert manifest["counts"]["perRoot"] == {"furniture": 5, "shoes": 5}
    assert manifest["counts"]["perLeaf"] == {"furniture/chairs": 3, "furniture/sofas": 2}
    assert manifest["selectionVersion"] == "anc-select-v1"
    assert [i["name"] for i in manifest["inputs"]] == [
        "listings_b.json.gz",
        "listings_a.json.gz",
        "images.csv.gz",
    ]
    assert [i["sha256"] for i in manifest["inputs"]] == [f.sha256 for f in cfg.sources.all_files()]


def fixture_selection(root: Path) -> tuple[Config, select.SelectionResult]:
    workspace = make_workspace(root)
    cfg = load_config(workspace.config_dir)
    index = images.load_index(cfg.sources.images_path(workspace.cache_dir))
    records = [r.record for r in abo.iter_records(cfg.sources.listing_paths(workspace.cache_dir))]
    return cfg, select.select(
        records, cfg.categories, cfg.glossary, index, cfg.sources.image_url_base
    )


TIME_OR_MEMORY = re.compile(
    r"time|date|duration|elapsed|second|memory|rss|bytes|host|cpu|thread", re.IGNORECASE
)


def _keys(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [k for key, v in value.items() for k in (key, *_keys(v))]
    if isinstance(value, list):
        return [k for v in value for k in _keys(v)]
    return []


def test_manifest_has_no_time_or_memory_fields(
    built: tuple[Config, Workspace, dict[str, Any], bytes, dict[str, Any]],
) -> None:
    *_, manifest = built
    offending = [k for k in _keys(manifest) if TIME_OR_MEMORY.search(k)]
    assert offending == []


def test_translations_are_cleaned_and_fall_back_to_english_when_empty(tmp_path: Path) -> None:
    class BlankTranslator:
        @property
        def name(self) -> str:
            return "blank"

        def translate(self, segments: Any) -> list[str]:
            return ["​" if s.startswith("A") else f"  {FAKE_PREFIX}{s}​ " for s in segments]

    cfg, selection = fixture_selection(tmp_path)
    translations = assemble.translate_all(
        selection.items, fake_translator(BlankTranslator(), cfg.mt), cfg.glossary
    )
    assert translations.fallback_en > 0
    assert (
        translations.get("A roomy sofa for the living room.") == "A roomy sofa for the living room."
    )
    assert translations.get("Sturdy frame") == f"{FAKE_PREFIX}Sturdy frame"


def test_translator_output_count_mismatch_fails(tmp_path: Path) -> None:
    class Short:
        @property
        def name(self) -> str:
            return "short"

        def translate(self, segments: Any) -> list[str]:
            return []

    cfg, selection = fixture_selection(tmp_path)
    with pytest.raises(RuntimeError, match="returned 0 outputs"):
        assemble.translate_all(selection.items, fake_translator(Short(), cfg.mt), cfg.glossary)
