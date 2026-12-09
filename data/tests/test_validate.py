from __future__ import annotations

import copy
import hashlib
from pathlib import Path
from typing import Any

import pytest

from anc_data import assemble, validate
from anc_data.cli import COMMERCE_FIXTURES, SCHEMA_PATH
from anc_data.config import Validation

BASE = "https://amazon-berkeley-objects.s3.amazonaws.com/images/small/"
BOUNDS = Validation(
    per_root_min=1, per_root_max=3, total_min=2, total_max=6, max_file_bytes=12 * 1024 * 1024
)
SCHEMA = validate.load_schema(SCHEMA_PATH)
FIXTURES = validate.fixture_slugs(COMMERCE_FIXTURES)


def product(sku: str, category: str) -> dict[str, Any]:
    return {
        "sku": sku,
        "categoryKey": category,
        "status": "ACTIVE",
        "name": {"en": f"Product {sku}", "tr": f"Ürün {sku}"},
        "highlights": {"en": ["Soft", "Warm"], "tr": ["Yumuşak", "Sıcak"]},
        "brand": "Rivet",
        "price": {"amount": "1299.90", "currency": "TRY"},
        "stockQuantity": 3,
        "images": [{"url": BASE + "aa/aa11.jpg", "width": 256, "height": 200}],
    }


def document() -> dict[str, Any]:
    return {
        "formatVersion": 1,
        "categories": [
            {"key": "furniture", "position": 0, "name": {"en": "Furniture", "tr": "Mobilya"}},
            {
                "key": "furniture/seating",
                "position": 0,
                "name": {"en": "Seating", "tr": "Oturma Mobilyaları"},
            },
            {"key": "shoes", "position": 1, "name": {"en": "Shoes", "tr": "Ayakkabı"}},
        ],
        "products": [
            product("SKU001", "furniture/seating"),
            product("SKU002", "shoes"),
            product("SKU003", "shoes"),
        ],
    }


def errors(doc: Any) -> list[str]:
    return validate.validate_document(
        doc, schema=SCHEMA, image_url_base=BASE, bounds=BOUNDS, fixtures=FIXTURES
    )


def test_valid_document() -> None:
    assert errors(document()) == []


def test_bad_sku() -> None:
    doc = document()
    doc["products"][0]["sku"] = "sku-1"
    assert any("schema: /products/0/sku" in e for e in errors(doc))


def test_http_image() -> None:
    doc = document()
    doc["products"][0]["images"][0]["url"] = (
        "http://amazon-berkeley-objects.s3.amazonaws.com/images/small/a.jpg"
    )
    out = errors(doc)
    assert any("schema: /products/0/images/0/url" in e for e in out)
    assert any("is not on" in e for e in out)


def test_bad_uri_passes_the_pattern_but_fails_the_format_check() -> None:
    # Matches the schema's ^https:// pattern; only an active `format: uri` assertion
    # (rfc3986-validator) rejects it.
    bad = "https://bad host/x.jpg"
    out = validate.schema_errors(
        {**document(), "products": [{**product("SKU001", "shoes"), "images": [{"url": bad}]}]},
        SCHEMA,
    )
    assert out == [f"schema: /products/0/images/0/url: '{bad}' is not a 'uri'"]


def test_image_off_the_abo_base() -> None:
    doc = document()
    doc["products"][0]["images"][0]["url"] = "https://example.org/x.jpg"
    assert errors(doc) == ["product SKU001: image https://example.org/x.jpg is not on " + BASE]


def test_usd() -> None:
    doc = document()
    doc["products"][1]["price"]["currency"] = "USD"
    assert errors(doc) == ["product SKU002: currency USD is not TRY"]


def test_missing_parent() -> None:
    doc = document()
    doc["categories"] = [c for c in doc["categories"] if c["key"] != "furniture"]
    out = errors(doc)
    assert "category furniture/seating: parent furniture is missing" in out


def test_missing_product_category() -> None:
    doc = document()
    doc["products"][0]["categoryKey"] = "furniture/tables"
    assert "product SKU001: category furniture/tables is missing" in errors(doc)


def test_duplicate_sku() -> None:
    doc = document()
    doc["products"][2]["sku"] = "SKU002"
    assert "product SKU002: SKU appears 2 times" in errors(doc)


def test_duplicate_category_key() -> None:
    doc = document()
    doc["categories"].append(copy.deepcopy(doc["categories"][2]))
    assert "category shoes: key appears 2 times" in errors(doc)


def test_unequal_highlights() -> None:
    doc = document()
    doc["products"][0]["highlights"]["tr"] = ["Yumuşak"]
    assert errors(doc) == ["product SKU001: highlights en/tr have different lengths"]


def test_description_needs_both_locales() -> None:
    doc = document()
    doc["products"][0]["description"] = {"en": "Only English"}
    out = errors(doc)
    assert "product SKU001: description must have both en and tr, or be absent" in out


def test_counts_per_root_and_total() -> None:
    doc = document()
    doc["products"].extend(product(f"SKU1{i}", "shoes") for i in range(3))
    out = errors(doc)
    assert "root shoes: 5 products, expected 1..3" in out
    doc = document()
    doc["products"] = [product("SKU001", "shoes")]
    out = errors(doc)
    assert "root furniture: 0 products, expected 1..3" in out
    assert "total: 1 products, expected 2..6" in out


# --- slugs ----------------------------------------------------------------------------------------


def test_ev_dekorasyonu_collides_with_the_sample_catalog() -> None:
    doc = document()
    doc["categories"][0]["name"]["tr"] = "Ev Dekorasyonu"
    assert errors(doc) == [
        "category furniture: tr slug 'ev-dekorasyonu' collides with commerce fixture "
        "sample-catalog.json: home-kitchen/home-decoration"
    ]


def test_test_catalog_slugs_are_also_checked() -> None:
    doc = document()
    doc["categories"][2]["name"]["en"] = "Fixture Shoes"
    assert any(
        "collides with commerce fixture test-catalog.json: fixture-shoes" in e for e in errors(doc)
    )


def test_two_categories_sharing_a_slug_across_locales_fail() -> None:
    doc = document()
    doc["categories"][2]["name"]["tr"] = "Furniture"  # shoes.tr == furniture.en
    assert errors(doc) == ["category shoes: tr slug 'furniture' is also used by furniture"]


def test_one_category_with_equal_en_and_tr_slugs_passes() -> None:
    doc = document()
    doc["categories"][2]["name"] = {"en": "Sneakers", "tr": "Sneakers"}
    assert errors(doc) == []


def test_empty_category_slug_fails() -> None:
    doc = document()
    doc["categories"][2]["name"]["tr"] = "—"
    assert errors(doc) == ["category shoes: tr name '—' yields an empty slug"]


def test_fixture_slugs_cover_both_files_and_locales() -> None:
    assert FIXTURES["ev-dekorasyonu"] == "sample-catalog.json: home-kitchen/home-decoration"
    assert FIXTURES["home-decoration"] == "sample-catalog.json: home-kitchen/home-decoration"
    assert FIXTURES["fikstur-ayakkabi"] == "test-catalog.json: fixture-shoes"


# --- seed directory -------------------------------------------------------------------------------


TRANSLATION = {
    "segments": 10,
    "outcomes": {"ok": 6, "retried": 2, "flagged": 1, "fallback_en": 1},
}


def write_seed(
    tmp_path: Path,
    doc: dict[str, Any] | None = None,
    data: bytes | None = None,
    translation: Any = TRANSLATION,
) -> Path:
    catalog = data if data is not None else assemble.render_json(doc or document())
    (tmp_path / assemble.CATALOG_FILE).write_bytes(catalog)
    parsed = document() if doc is None else doc
    manifest: dict[str, Any] = {
        "counts": {"categories": len(parsed["categories"]), "products": len(parsed["products"])},
        "catalog": {"file": assemble.CATALOG_FILE, "sha256": hashlib.sha256(catalog).hexdigest()},
    }
    if translation is not None:
        manifest["translation"] = translation
    (tmp_path / assemble.MANIFEST_FILE).write_bytes(assemble.render_json(manifest))
    (tmp_path / assemble.NOTICE_FILE).write_bytes(
        b"Amazon Berkeley Objects, licensed under CC BY 4.0.\n"
    )
    return tmp_path


def seed_errors(seed_dir: Path, bounds: Validation = BOUNDS) -> list[str]:
    return validate.validate_seed_dir(
        seed_dir, schema=SCHEMA, image_url_base=BASE, bounds=bounds, fixtures=FIXTURES
    )


def test_valid_seed_dir(tmp_path: Path) -> None:
    assert seed_errors(write_seed(tmp_path)) == []


def test_oversize_file(tmp_path: Path) -> None:
    seed = write_seed(tmp_path)
    size = (seed / assemble.CATALOG_FILE).stat().st_size
    small = Validation(1, 3, 2, 6, max_file_bytes=size - 1)
    assert seed_errors(seed, small) == [
        f"catalog.v1.json: {size} bytes exceeds the limit of {size - 1}"
    ]


def test_crlf(tmp_path: Path) -> None:
    data = assemble.render_json(document()).replace(b"\n", b"\r\n")
    assert seed_errors(write_seed(tmp_path, data=data)) == [
        "catalog.v1.json: contains CR characters (LF line endings only)"
    ]


def test_missing_trailing_newline(tmp_path: Path) -> None:
    data = assemble.render_json(document()).rstrip(b"\n")
    assert seed_errors(write_seed(tmp_path, data=data)) == [
        "catalog.v1.json: missing trailing newline"
    ]


def test_not_utf8(tmp_path: Path) -> None:
    data = assemble.render_json(document()).replace("Ürün".encode(), "Ürün".encode("cp1254"))
    out = seed_errors(write_seed(tmp_path, data=data))
    assert any(e.startswith("catalog.v1.json: not UTF-8") for e in out)


def test_checksum_mismatch(tmp_path: Path) -> None:
    seed = write_seed(tmp_path)
    (seed / assemble.CATALOG_FILE).write_bytes(
        assemble.render_json(document()).replace(b"Rivet", b"Rivat")
    )
    out = seed_errors(seed)
    assert len(out) == 1
    assert out[0].startswith("manifest.json: catalog SHA-256")


def test_manifest_counts_mismatch(tmp_path: Path) -> None:
    seed = write_seed(tmp_path)
    manifest = (
        (seed / assemble.MANIFEST_FILE).read_bytes().replace(b'"products": 3', b'"products": 4')
    )
    (seed / assemble.MANIFEST_FILE).write_bytes(manifest)
    assert seed_errors(seed) == ["manifest.json: counts do not match catalog.v1.json"]


def test_manifest_not_json(tmp_path: Path) -> None:
    seed = write_seed(tmp_path)
    (seed / assemble.MANIFEST_FILE).write_bytes(b"{not json\n")
    out = seed_errors(seed)
    assert len(out) == 1
    assert out[0].startswith("manifest.json: not valid JSON")


def test_missing_notice(tmp_path: Path) -> None:
    seed = write_seed(tmp_path)
    (seed / assemble.NOTICE_FILE).unlink()
    assert seed_errors(seed) == ["NOTICE.md: missing"]
    assert (
        validate.validate_seed_dir(
            seed,
            schema=SCHEMA,
            image_url_base=BASE,
            bounds=BOUNDS,
            fixtures=FIXTURES,
            check_notice=False,
        )
        == []
    )


def test_notice_without_licence(tmp_path: Path) -> None:
    seed = write_seed(tmp_path)
    (seed / assemble.NOTICE_FILE).write_bytes(b"Data from somewhere.\n")
    assert seed_errors(seed) == ["NOTICE.md: does not mention CC BY 4.0"]


@pytest.mark.parametrize("name", [assemble.CATALOG_FILE, assemble.MANIFEST_FILE])
def test_missing_files(tmp_path: Path, name: str) -> None:
    seed = write_seed(tmp_path)
    (seed / name).unlink()
    assert any(e.endswith("missing") for e in seed_errors(seed))


@pytest.mark.parametrize(
    ("translation", "message"),
    [
        (None, "manifest.json: translation is missing"),
        (
            {"segments": -1, "outcomes": TRANSLATION["outcomes"]},
            "manifest.json: translation.segments must be a non-negative integer",
        ),
        (
            {"segments": 10, "outcomes": {"ok": 10}},
            "manifest.json: translation.outcomes must have exactly ok, retried, flagged, "
            "fallback_en",
        ),
        (
            {"segments": 10, "outcomes": {**TRANSLATION["outcomes"], "flagged": -1, "ok": 8}},
            "manifest.json: translation.outcomes.flagged must be a non-negative integer",
        ),
        (
            {"segments": 11, "outcomes": TRANSLATION["outcomes"]},
            "manifest.json: translation: outcomes sum to 10, expected 11 segments",
        ),
    ],
)
def test_translation_outcome_checks(tmp_path: Path, translation: Any, message: str) -> None:
    assert seed_errors(write_seed(tmp_path, translation=translation)) == [message]
