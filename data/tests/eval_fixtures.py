"""Synthetic ABO records with native tr_TR text for the MT eval, and a workspace around them."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

from abo_fixtures import make_record, tagged, write_images_csv, write_listings
from mt_stubs import StubEngine, settings
from pipeline_fixtures import CATEGORIES_YAML, GLOSSARY_YAML, REAL_CONFIG_DIR, Workspace

from anc_data.mt import translate

NOUNS = (
    ("Chair", "Sandalye", "CHAIR"),
    ("Table", "Masa", "TABLE"),
    ("Lamp", "Lamba", "LAMP"),
    ("Rug", "Halı", "RUG"),
    ("Sofa", "Kanepe", "SOFA"),
    ("Shoe", "Ayakkabı", "SHOES"),
)
ADJECTIVES = (("Modern", "Modern"), ("Classic", "Klasik"), ("Large", "Büyük"), ("Small", "Küçük"))
MATERIALS = (("Wooden", "Ahşap"), ("Metal", "Metal"), ("Cotton", "Pamuk"))


def pair_record(i: int, *, domain: str = "amazon.com") -> dict[str, Any]:
    """A same-record EN/TR pair: name, brand and two index-aligned bullets in both languages."""
    noun_en, noun_tr, product_type = NOUNS[i % len(NOUNS)]
    adj_en, adj_tr = ADJECTIVES[i % len(ADJECTIVES)]
    mat_en, mat_tr = MATERIALS[i % len(MATERIALS)]
    brand = f"Brand{i % 7}"
    return make_record(
        f"B0EVAL{i:04d}",
        product_type=product_type,
        brand=brand,
        domain=domain,
        extra={
            "item_name": [
                *tagged("en_US", f"{brand} {adj_en} {mat_en} {noun_en}, Model {i}"),
                *tagged("tr_TR", f"{brand} {adj_tr} {mat_tr} {noun_tr}, Model {i}"),
            ],
            "bullet_point": [
                *tagged("en_US", f"Easy to clean {noun_en.lower()}", f"Size {i} cm"),
                *tagged("tr_TR", f"Kolay temizlenen {noun_tr.lower()}", f"Boyut {i} cm"),
            ],
        },
    )


def pair_records(n: int) -> list[dict[str, Any]]:
    return [pair_record(i) for i in range(n)]


def reference_lookup(
    records: Sequence[dict[str, Any]], *, names: bool = True, bullets: bool = True
) -> dict[str, str]:
    """EN segment (brand-detached name remainder or bullet) -> its native TR text.

    A unit left out is not in the lookup, so ``lookup_translator`` copies it untranslated (it then
    scores exactly like the identity baseline).
    """
    out: dict[str, str] = {}
    for record in records:
        if names:
            pair = {e["language_tag"]: e["value"] for e in record["item_name"]}
            brand = record["brand"][0]["value"]
            out[pair["en_US"].removeprefix(brand + " ")] = pair["tr_TR"].removeprefix(brand + " ")
        if bullets:
            en = [e["value"] for e in record["bullet_point"] if e["language_tag"] == "en_US"]
            tr = [e["value"] for e in record["bullet_point"] if e["language_tag"] == "tr_TR"]
            out.update(zip(en, tr, strict=True))
    return out


def lookup_translator(
    lookup: dict[str, str], *, fingerprint: str = "lookup"
) -> translate.QaTranslator:
    """A QA translator whose stub engine returns the reference (a "perfect" MT)."""
    mt = settings()
    return translate.QaTranslator(
        lambda: StubEngine(mt, first=lambda s: lookup.get(s, s), retry=lambda s: lookup.get(s, s)),
        mt,
        fingerprint=fingerprint,
        description={"kind": "lookup-stub"},
    )


def identity_translator() -> translate.QaTranslator:
    mt = settings()
    return translate.QaTranslator(
        lambda: StubEngine(mt, first=lambda s: s, retry=lambda s: s),
        mt,
        fingerprint="identity",
        description={"kind": "identity-stub"},
    )


def make_eval_workspace(root: Path, records: list[dict[str, Any]]) -> Workspace:
    """A config dir + ABO cache holding ``records`` (eval only needs the listings to verify)."""
    config_dir = root / "config"
    cache_dir = root / "cache"
    abo_dir = cache_dir / "abo"
    sha_l = write_listings(abo_dir / "listings_0.json.gz", records)
    sha_i = write_images_csv(abo_dir / "images.csv.gz", [("IMGX", 100, 100, "xx/IMGX.jpg")])
    config_dir.mkdir(parents=True)
    (config_dir / "sources.yaml").write_bytes(
        (
            "abo:\n"
            "  image_url_base: https://amazon-berkeley-objects.s3.amazonaws.com/images/small/\n"
            "  listings:\n"
            f"    - {{name: listings_0.json.gz, url: https://example.invalid/0, sha256: {sha_l}}}\n"
            f"  images: {{name: images.csv.gz, url: https://example.invalid/i, sha256: {sha_i}}}\n"
        ).encode()
    )
    (config_dir / "categories.yaml").write_bytes(CATEGORIES_YAML.encode("utf-8"))
    (config_dir / "glossary.tr.yaml").write_bytes(GLOSSARY_YAML.encode("utf-8"))
    (config_dir / "mt.yaml").write_bytes((REAL_CONFIG_DIR / "mt.yaml").read_bytes())
    return Workspace(config_dir, cache_dir)
