"""A synthetic pipeline workspace: ABO-shaped cache + config dir (3 product types, ~40 records).

The cache is pre-populated with files whose SHA-256s are pinned in the generated ``sources.yaml``,
so ``build`` and ``profile`` run without any download (and the network guard proves it).
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from abo_fixtures import make_record, tagged, write_images_csv, write_listings

REAL_CONFIG_DIR = Path(__file__).resolve().parents[1] / "config"

CATEGORIES_YAML = """\
selection:
  version: anc-select-v1
  quota: 5
  min_per_root: 3
  excluded_product_types: [CELLULAR_PHONE_CASE]
validation:
  per_root: [3, 6]
  total: [6, 12]
  max_file_mb: 1
roots:
  - key: furniture
    name: {en: Furniture, tr: Mobilya}
    price: {min: "1999.90", max: "34999.90"}
    product_types: [CHAIR, SOFA]
    leaves:
      - key: chairs
        name: {en: Chairs, tr: Sandalyeler}
        product_types: [CHAIR]
      - key: sofas
        name: {en: Sofas, tr: Kanepeler}
        product_types: [SOFA]
  - key: shoes
    name: {en: Shoes, tr: Ayakkabı}
    price: {min: "799.90", max: "4999.90"}
    product_types: [SHOES]
"""

GLOSSARY_YAML = """\
colors:
  Black: Siyah
  Blue: Mavi
  Red: Kırmızı
"""


def word(i: int) -> str:
    return "q" + chr(ord("a") + i // 26) + chr(ord("a") + i % 26)


def records() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Two listing files' worth of records (in sources.yaml order)."""
    first: list[dict[str, Any]] = []
    second: list[dict[str, Any]] = []
    for i in range(14):
        first.append(
            make_record(
                f"B0CHAIR{i:03d}",
                product_type="CHAIR",
                name=f"Amazon Brand - Rivet {word(i)} Dining Chair",
                color=[
                    {
                        "language_tag": "en_US",
                        "value": "Jet Black",
                        "standardized_values": ["Black"],
                    }
                ],
                other_images=(f"IMGB0CHAIR{i:03d}x", f"IMGB0CHAIR{i:03d}y"),
                # Every attribute field: a set-ordered key iteration would almost surely change the
                # output
                # bytes between PYTHONHASHSEEDs (7! orders), so the determinism test catches it.
                extra={
                    "material": tagged("en_US", "Wood", "Metal"),
                    "style": tagged("en_US", "Modern"),
                    "pattern": tagged("en_US", "Solid"),
                    "item_shape": tagged("en_US", "Square"),
                    "fabric_type": tagged("en_US", "Linen"),
                    "finish_type": tagged("en_US", "Matte"),
                },
            )
        )
    for i in range(12):
        second.append(
            make_record(
                f"B0SOFA{i:04d}",
                product_type="SOFA",
                name=f"Stone & Beam {word(i)} Sofa, 80 inch",
                bullets=("Sturdy frame",),
                description=(
                    "<p>A roomy sofa for the living room. Approx. 2.5 m wide.</p>"
                    "<ul><li>Seats three &amp; more</li></ul><script>x()</script>"
                ),
                color=tagged("en_US", "Teal"),
                domain="amazon.co.uk",
            )
        )
    for i in range(14):
        first.append(
            make_record(
                f"B0SHOE{i:04d}",
                product_type="SHOES",
                name=f"find. Women's {word(i)} Loafer",
                name_tag="en_GB",
                brand="find.",
                extra={
                    "item_name": [
                        *tagged("en_GB", f"find. Women's {word(i)} Loafer"),
                        *tagged("tr_TR", f"find. Kadın {word(i)} Loafer Ayakkabı"),
                    ]
                },
            )
        )
    # Duplicates of one item: the amazon.com record must win whatever the order.
    second.append(
        make_record(
            "B0SHOE0000",
            product_type="SHOES",
            name="find. Women's qaa Loafer UK record",
            domain="amazon.co.uk",
        )
    )
    # Never selected.
    second.append(
        make_record("B0CASE0001", product_type="CELLULAR_PHONE_CASE", name="Phone case for a phone")
    )
    second.append(make_record("B0LAMP0001", product_type="LAMP", name="Desk lamp with a long arm"))
    second.append(
        make_record(
            "B0NOIMG001", product_type="SHOES", name="Shoe without any image", main_image="MISSING"
        )
    )
    return first, second


def image_rows(all_records: list[dict[str, Any]]) -> list[tuple[str, int, int, str]]:
    rows: dict[str, tuple[str, int, int, str]] = {}
    for i, record in enumerate(all_records):
        for image_id in [record.get("main_image_id"), *record.get("other_image_id", [])]:
            if isinstance(image_id, str) and image_id != "MISSING":
                rows[image_id] = (
                    image_id,
                    1000 + i,
                    800 + 7 * i,
                    f"{image_id[-2:].lower()}/{image_id}.jpg",
                )
    return [rows[k] for k in sorted(rows)]


@dataclass(frozen=True)
class Workspace:
    config_dir: Path
    cache_dir: Path


def make_workspace(root: Path) -> Workspace:
    config_dir = root / "config"
    cache_dir = root / "cache"
    abo_dir = cache_dir / "abo"
    first, second = records()
    sha_b = write_listings(abo_dir / "listings_b.json.gz", first)
    sha_a = write_listings(abo_dir / "listings_a.json.gz", second)
    sha_i = write_images_csv(abo_dir / "images.csv.gz", image_rows(first + second))
    config_dir.mkdir(parents=True)
    (config_dir / "sources.yaml").write_bytes(
        (
            "abo:\n"
            "  image_url_base: https://amazon-berkeley-objects.s3.amazonaws.com/images/small/\n"
            "  listings:\n"
            f"    - {{name: listings_b.json.gz, url: https://example.invalid/b, sha256: {sha_b}}}\n"
            f"    - {{name: listings_a.json.gz, url: https://example.invalid/a, sha256: {sha_a}}}\n"
            f"  images: {{name: images.csv.gz, url: https://example.invalid/i, sha256: {sha_i}}}\n"
        ).encode()
    )
    (config_dir / "categories.yaml").write_bytes(CATEGORIES_YAML.encode("utf-8"))
    (config_dir / "glossary.tr.yaml").write_bytes(GLOSSARY_YAML.encode("utf-8"))
    # The real MT settings (QA thresholds, decoding): the fake translator runs through the same QA.
    (config_dir / "mt.yaml").write_bytes((REAL_CONFIG_DIR / "mt.yaml").read_bytes())
    return Workspace(config_dir, cache_dir)
