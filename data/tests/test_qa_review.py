"""Regression tests for the qa-reviewer findings on 1.2 T3 (each fails on the pre-fix code)."""

from __future__ import annotations

import hashlib
import io
import socket
import sys
import urllib.request
from decimal import Context, Inexact, Rounded, localcontext
from pathlib import Path

import netguard
import pytest
from abo_fixtures import make_record, tagged
from pipeline_fixtures import make_workspace
from test_select import categories, check, index_for

from anc_data import clean, cli, config, fetch, pricing, profile, select
from anc_data.config import SourceFile

ZWSP = chr(0x200B)
ZWJ = chr(0x200D)
RLO = chr(0x202E)  # bidi override (Cf)
LRI = chr(0x2066)  # bidi isolate (Cf)
PDI = chr(0x2069)
SHY = chr(0x00AD)
BOM = chr(0xFEFF)
ACUTE = chr(0x0301)
NBSP = chr(0x00A0)

# --- 1. HTML entities -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Stone &amp; Beam Rug", "Stone & Beam Rug"),
        ("Caf&eacute; Table", "Café Table"),
        ("The &quot;Classic&quot; Mug", 'The "Classic" Mug'),
        ("Tom &amp;amp; Jerry", "Tom & Jerry"),  # double-escaped: decoded until stable
        ("Size&nbsp;10", "Size 10"),
        ("R&D lab", "R&D lab"),  # not an entity
    ],
)
def test_entities_are_decoded(raw: str, expected: str) -> None:
    assert clean.clean_text(raw) == expected
    assert clean.clean_name(raw) == expected


# --- 2. sentence cuts -----------------------------------------------------------------------------


def test_cut_at_sentence_never_cuts_inside_a_decimal() -> None:
    text = "Sturdy frame. " + "x" * 270 + " weighs 2.5 kg and more text follows here"
    assert clean.cut_at_sentence(text, 294) == "Sturdy frame."


def test_cut_at_sentence_skips_abbreviations() -> None:
    text = "Sturdy frame. " + "y" * 260 + " weighs approx. 3 kg and more text follows"
    limit = text.index("approx.") + len("approx.")
    assert clean.cut_at_sentence(text, limit) == "Sturdy frame."


def test_cut_at_sentence_still_cuts_at_a_real_end_at_the_limit() -> None:
    text = "First part. " + "z" * 100 + ". Next sentence"
    limit = len("First part. " + "z" * 100 + ".")
    assert clean.cut_at_sentence(text, limit) == text[:limit]


# --- 3. junk descriptions -------------------------------------------------------------------------


@pytest.mark.parametrize(
    "raw", ["nan", "NaN", "None", "null", " NULL ", "<p>nan</p>", "An Amazon Brand", "Shoes."]
)
def test_junk_descriptions_are_missing(raw: str) -> None:
    assert clean.clean_description(raw, []) is None


def test_description_minimum_length() -> None:
    assert clean.clean_description("x" * 19, []) is None
    assert clean.clean_description("A sturdy oak chair.", []) is None  # 19 characters
    assert clean.clean_description("A sturdy oak chair!!", []) == "A sturdy oak chair!!"  # 20


def test_junk_description_does_not_count_toward_eligibility() -> None:
    record = make_record("B0JUNK0001", bullets=("Only one bullet",), description="Shoes.")
    assert check(record) == select.TOO_LITTLE_TEXT


# --- 4. Amazon Brand in names ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Amazon Brand: Red Wagon Kids Bike", "Red Wagon Kids Bike"),
        ("Amazon Brand : Red Wagon Kids Bike", "Red Wagon Kids Bike"),
        ("Solimo Amazon Brand Stainless Steel Flask", "Solimo Stainless Steel Flask"),
        ("Solimo (Amazon Brand) Flask", "Solimo Flask"),
        ("Stainless Steel Flask - Amazon Brand", "Stainless Steel Flask"),
        ("Rivet - Amazon Brand - Sofa", "Rivet - Sofa"),
        ("Solimo amazon brand Flask", "Solimo Flask"),
        ("Amazon Branded Gift Box Set", "Amazon Branded Gift Box Set"),
        ("Amazon Basics Pillow Set", "Amazon Basics Pillow Set"),
        ("AmazonBasics Kettle Set", "AmazonBasics Kettle Set"),
        ("Amazon Essentials Women's Tee", "Amazon Essentials Women's Tee"),
        # "Amazon Collection" is a store brand like Amazon Basics and stays in names.
        ("Amazon Collection Sterling Silver Ring", "Amazon Collection Sterling Silver Ring"),
    ],
)
def test_amazon_brand_phrase_removed_anywhere(raw: str, expected: str) -> None:
    assert clean.clean_name(raw) == expected


# --- 5. Amazon Brand in brands --------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Amazon Brand - Solimo", "Solimo"),
        ("Amazon Brand - Symbol", "Symbol"),
        ("Amazon Brand – Stone & Beam", "Stone & Beam"),
        ("[Amazon Brand] Presto!", "Presto!"),
        ("Amazon Brand", None),
        ("Amazon Basics", "Amazon Basics"),
        ("AmazonBasics", "AmazonBasics"),
        ("Amazon Essentials", "Amazon Essentials"),
        ("Amazon Collection", "Amazon Collection"),
    ],
)
def test_brand_prefix_rule(raw: str, expected: str | None) -> None:
    assert clean.clean_brand(raw) == expected


# --- 6. refurbished -------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "(Renewed) AmazonBasics Enameled Cast Iron Dutch Oven",
        "AmazonBasics Gas Grill Cover (Renewed)",
        "Solimo Kettle (refurbished) 1.5 L",
    ],
)
def test_refurbished_listings_are_rejected(name: str) -> None:
    assert check(make_record("B0RENEW001", name=name)) == select.REFURBISHED


def test_renewed_without_parentheses_is_not_refurbished() -> None:
    assert isinstance(
        check(make_record("B0RENEW002", name="Renewed Energy Tea Set")), select.Listing
    )


# --- 7. provenance bullets ------------------------------------------------------------------------


@pytest.mark.parametrize(
    "bullet",
    [
        "Imported",
        "imported.",
        "Imported.",
        "DOMESTIC",
        "Made in USA",
        "Made in the U.S.A.",
        "Made in India.",
    ],
)
def test_provenance_only_bullets_are_dropped(bullet: str) -> None:
    assert clean.is_provenance_only(bullet)
    assert clean.clean_bullets(["Soft cotton", bullet]) == ["Soft cotton"]


@pytest.mark.parametrize(
    "bullet",
    [
        "Made in Italy with premium leather",
        "Imported cotton blend",
        "Domestic shipping only",
        "Made",
    ],
)
def test_bullets_with_real_content_are_kept(bullet: str) -> None:
    assert not clean.is_provenance_only(bullet)


def test_provenance_bullets_do_not_count_toward_eligibility() -> None:
    record = make_record("B0PROV0001", bullets=("Imported", "Soft cotton"))
    assert check(record) == select.TOO_LITTLE_TEXT


# --- 8. name exclusions ---------------------------------------------------------------------------


def test_matcher_keeps_punctuation_and_whole_words() -> None:
    assert select.name_excluded("AmazonBasics 1-Inch Double Curtain Rods", ("curtain rod",))
    assert not select.name_excluded(
        "Stone & Beam Mira Unlined curtain, Rod pocket", ("curtain rod",)
    )
    assert select.name_excluded("Amazon Gear Pro Wool Flex Fit Hat", ("hat",))
    assert not select.name_excluded("Camping Hatchet with Sheath", ("hat",))
    assert select.name_excluded("Amazon Gear Men's Long Sleeve T-Shirts", ("t-shirt",))


def test_root_terms_apply_to_every_leaf() -> None:
    cats = config.parse_categories(
        {
            "selection": {"version": "v", "quota": 10, "min_per_root": 1},
            "validation": {"per_root": [1, 10], "total": [1, 10], "max_file_mb": 1},
            "roots": [
                {
                    "key": "jewelry",
                    "name": {"en": "Jewelry", "tr": "Takı"},
                    "price": {"min": "399.90", "max": "14999.90"},
                    "product_types": ["RING", "EARRING"],
                    "excluded_name_terms": ["amazon collection"],
                    "leaves": [
                        {
                            "key": "rings",
                            "name": {"en": "Rings", "tr": "Yüzükler"},
                            "product_types": ["RING"],
                            "excluded_name_terms": ["toe ring"],
                        },
                        {
                            "key": "earrings",
                            "name": {"en": "Earrings", "tr": "Küpeler"},
                            "product_types": ["EARRING"],
                        },
                    ],
                }
            ],
        }
    )
    assert cats.excluded_name_terms("jewelry/rings") == ("amazon collection", "toe ring")
    assert cats.excluded_name_terms("jewelry/earrings") == ("amazon collection",)


COMMITTED = config.load_categories(
    Path(__file__).resolve().parents[1] / "config" / "categories.yaml"
)


@pytest.mark.parametrize(
    ("category_key", "name", "excluded"),
    [
        (
            "bed-bath/home-textiles",
            'AmazonBasics Round Capped Finial with 1" Curtain Rod - 36-72"',
            True,
        ),
        ("bed-bath/home-textiles", 'AmazonBasics Extendable Curved Shower Rod - 48" to 72"', True),
        ("bed-bath/home-textiles", "Stone & Beam Mira Unlined curtain, Rod pocket", False),
        ("bed-bath/home-textiles", "AmazonBasics Shower Curtain Hooks", False),
        (
            "sports-outdoors/sports-gear",
            "Amazon Gear Helly Hansen Men's Crew Mid Layer Jacket",
            True,
        ),
        ("sports-outdoors/sports-gear", "Amazon Gear Men's Drytec Tonal Striped Polo", True),
        ("sports-outdoors/sports-gear", "Eono Essentials Women's Capri Yoga Pants", False),
        ("sports-outdoors/sports-gear", "AmazonBasics Batting Tee", False),
        ("kitchen-dining/drinkware", "AmazonBasics Food & Water Feeder, Large", True),
        ("kitchen-dining/drinkware", "Mama Bear Round Bowl with Snap-in Spoon and Lid", False),
        ("kitchen-dining/cookware", "AmazonBasics Gas Grill Barbecue Cover, 46 inch/Small", True),
        ("kitchen-dining/cookware", "Classic Accessories Ravenna BBQ Cover, taupe", True),
        ("kitchen-dining/cookware", "Solimo Cast Iron Grill Pan, 26cm, Red", False),
        (
            "jewelry/rings",
            "[Find] Amazon Collection roziumumekkisuta-ringusiruba Ring, Size 9",
            True,
        ),
        # Narrowed: only the garbled "[Find] Amazon Collection" names; the store brand itself stays.
        (
            "jewelry/earrings",
            "Amazon Collection Sterling Silver Birthstone Halo Heart Stud Earrings",
            False,
        ),
        ("jewelry/rings", "Amazon Collection 10k Rose Gold Diamond Accent Cross Ring", False),
        (
            "jewelry/necklaces-bracelets",
            " [Find] Amazon Collection 14 K iero-go-rudopendantonekkuresu",
            True,
        ),
        ("jewelry/rings", "Sterling Silver Solitaire Ring", False),
        (
            "beauty-personal-care/skin-care",
            "Intimate Skin Lightening Cream - Skin Whitening Cream",
            True,
        ),
        ("beauty-personal-care/personal-care", "Solimo 10 Day Teeth Whitening Strips Kit", False),
        (
            "kitchen-dining/kitchen-tools",
            "Solimo Vacuum Insulated Stainless Steel Travel Mug",
            False,
        ),
    ],
)
def test_committed_exclusion_terms(category_key: str, name: str, excluded: bool) -> None:
    assert select.name_excluded(name, COMMITTED.excluded_name_terms(category_key)) is excluded


# --- nits -----------------------------------------------------------------------------------------

TRICKY = [
    f"e{ZWSP}{ACUTE}cole",  # zero-width between a letter and its combining mark
    f"Caf{ZWJ}e{ACUTE} &amp; Bar",
    f"{RLO}evil{PDI} name {LRI}x{PDI}",
    f"soft{SHY}ware {BOM}box",
    f"&lt;b&gt;bold&lt;/b&gt; {NBSP} text",
    f"• {ZWSP}- * nested markers",
    "&amp;amp;lt;",
    f"İ ı Ş ş{ACUTE} Ğ",
    "  ",
]


@pytest.mark.parametrize("raw", TRICKY)
def test_clean_text_is_idempotent_on_tricky_inputs(raw: str) -> None:
    once = clean.clean_text(raw)
    assert clean.clean_text(once) == once


def test_format_characters_are_removed() -> None:
    out = clean.clean_text(f"{RLO}evil{PDI} name {LRI}x{PDI} soft{SHY}ware{BOM}")
    assert out == "evil name x software"
    assert clean.clean_text(f"e{ZWSP}{ACUTE}cole") == chr(0xE9) + "cole"  # composed é


def test_prices_do_not_depend_on_the_callers_decimal_context() -> None:
    expected = pricing.price_for_sku(
        "B07KXQ9RZ4", pricing.Decimal("799.90"), pricing.Decimal("4999.90")
    )
    strict = Context(prec=5, traps=[Inexact, Rounded])
    with localcontext(strict):
        assert (
            pricing.price_for_sku(
                "B07KXQ9RZ4", pricing.Decimal("799.90"), pricing.Decimal("4999.90")
            )
            == expected
        )
        assert pricing.fraction_for_sku("B07KXQ9RZ4") == pricing.Decimal(
            "0.2391371376504899120434867454"
        )


def test_dns_resolution_is_blocked() -> None:
    with pytest.raises(OSError, match=netguard.GUARD_MESSAGE):
        socket.getaddrinfo("example.invalid", 443)
    assert "socket.getaddrinfo = _blocked" in netguard.SITECUSTOMIZE_SOURCE


def test_fetch_removes_the_part_file_on_any_exception(tmp_path: Path) -> None:
    class Exploding(io.BytesIO):
        def __enter__(self) -> Exploding:
            return self

        def read(self, size: int | None = -1, /) -> bytes:
            raise ValueError("decoder bug")

    def opener(request: urllib.request.Request) -> Exploding:
        return Exploding(b"")

    payload_sha = hashlib.sha256(b"x").hexdigest()
    source = SourceFile("listings_0.json.gz", "https://example.org/l0", payload_sha)
    with pytest.raises(ValueError, match="decoder bug"):
        fetch.fetch_file(source, tmp_path, opener)
    assert list(tmp_path.iterdir()) == []


def test_name_pairing_is_independent_of_record_order() -> None:
    identical = make_record("B0PAIR0001", product_type="SHOES", name="Walking shoe classic")
    identical["item_name"] += tagged("tr_TR", "Walking shoe classic")  # untranslated reference
    translated = make_record(
        "B0PAIR0001", product_type="SHOES", name="Walking shoe classic", domain="amazon.com.tr"
    )
    translated["item_name"] += tagged("tr_TR", "Klasik yürüyüş ayakkabısı")
    cats = categories(quota=4, min_per_root=1)
    results = [
        profile.build_profile(
            records, cats, config.parse_glossary({"colors": {}}), index_for(records), "https://x/"
        )
        for records in ([identical, translated], [translated, identical])
    ]
    first, second = results
    assert (first.name_pairs, first.name_pairs_identical) == (
        second.name_pairs,
        second.name_pairs_identical,
    )
    rank_identical, rank_translated = profile.pair_rank(identical), profile.pair_rank(translated)
    expected_pairs = 0 if rank_identical < rank_translated else 1
    assert first.name_pairs == expected_pairs


@pytest.mark.skipif(sys.platform != "win32", reason="case-insensitive paths are a Windows concern")
def test_fake_guard_is_case_insensitive_on_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = make_workspace(tmp_path / "ws")
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    seed_upper = str(cli.DEFAULT_SEED_DIR).upper()
    code = cli.main(
        [
            "--config-dir",
            str(workspace.config_dir),
            "build",
            "--translator",
            "fake",
            "--out",
            seed_upper,
        ]
    )
    assert code == 1
    assert "refusing to write fake translations" in capsys.readouterr().err


def test_fake_guard_sees_through_dot_dot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    workspace = make_workspace(tmp_path / "ws")
    monkeypatch.setenv(cli.CACHE_ENV, str(workspace.cache_dir))
    sneaky = cli.DEFAULT_SEED_DIR / ".." / "seed"
    code = cli.main(
        [
            "--config-dir",
            str(workspace.config_dir),
            "build",
            "--translator",
            "fake",
            "--out",
            str(sneaky),
        ]
    )
    assert code == 1
    assert "refusing to write fake translations" in capsys.readouterr().err


# --- garbled romanised-Japanese jewelry names -----------------------------------------------------

# One real ABO name (shortened) per jewelry term. Each term must be committed and must hit its
# name on its own, so dropping any term from categories.yaml fails here.
GARBLED_JEWELRY = [
    ("[find] amazon collection", "[Find] Amazon Collection K White"),
    ("amazon collection (find)", "Amazon Collection (Find) Platinum"),
    ("amazon collection amazon collection", "Amazon Collection Amazon Collection rabunottoringu"),
    ("akoyapa", "AJC Collection akoyapa-ru Ring"),
    ("bikkuzirukoniaakusento", "Set AAA kyu-bikkuzirukoniaakusento (6 cttw)"),
    ("bikkuzirukoniapuratinasiruba", "Collection kyu-bikkuzirukoniapuratinasiruba-ringu"),
    ("bikkuzirukoniasiruba", "Collection kyu-bikkuzirukoniasiruba-nekkuresu"),
    ("buresuretto", "iero-go-rudosutoresuhuri-buresuretto &, Anklets"),
    ("daiyamondopuratinaburesuretto", "AJC Collection daiyamondopuratinaburesuretto (Total 1.00"),
    ("daiyamondopuratinanekkuresu", "AJC Collection daiyamondopuratinanekkuresu (0.15 CT)"),
    ("daiyamondopuratinapiasu", "AJC Collection daiyamondopuratinapiasu (Total 0.20"),
    ("daiyamondopuratinaringu", "AJC Collection daiyamondopuratinaringu (0.50 CT)"),
    (
        "daiyamondopuratinarongunekkuresu",
        "AJC Collection daiyamondopuratinarongunekkuresu (Total 1.00",
    ),
    (
        "howaitodaiyamondopendantoiyaringu",
        "Sterling Silver and howaitodaiyamondopendantoiyaringu (1/3Cttw",
    ),
    ("howaitogo", "Diamond K18 howaitogo-rudopiasu"),
    ("hunekkuresu", "messe-zimoti-hunekkuresu Hard Natural"),
    ("hupiasu", "iero-go-rudori-humoti-hupiasu 5201 – 0700"),
    ("iero-go-rudodezainburesuretto", "Collection K10 iero-go-rudodezainburesuretto 5501 – 1541"),
    ("iero-go-rudoraundodaiyamondoringu", "10 K iero-go-rudoraundodaiyamondoringu (1/10Cttw"),
    ("jemusuto", "& marutikara-jemusuto-n Flower"),
    (
        "kurisutaruerementobotansutaddoiyaringu",
        "Crystal rohu suki-kurisutaruerementobotansutaddoiyaringu",
    ),
    ("kurutye", "1.5 mm supa-kurutye-n, 3 mm"),
    ("nekkuresu", 'bi-zutyo-ka-nekkuresu, 12 " 4"'),
    ("piasu", "rubi-puratinasiruba-piasu 0761 – 0179"),
    ("pinkugo", "Diamond K18 pinkugo-rudopiasu"),
    (
        "purinsesukattoburaidarusettouxedyingubando",
        "and purinsesukattoburaidarusettouxedyingubando , sliver",
    ),
    ("ringusiruba", "Collection suta-ringusiruba-pa-puru"),
    ("rudonekkuresu", "K10 pinkugo-rudonekkuresu (0.20 CT)"),
    ("rudonekotya", "K10 iero-go-rudonekotya-mupiasu"),
    ("rudopiasu", "K18 iero-go-rudopiasu (11 mm)"),
]


@pytest.mark.parametrize(("term", "name"), GARBLED_JEWELRY)
def test_each_jewelry_term_excludes_its_garbled_name(term: str, name: str) -> None:
    assert term in COMMITTED.excluded_name_terms("jewelry/rings")
    assert select.name_excluded(name, (term,))


def test_every_committed_jewelry_term_has_an_example() -> None:
    assert sorted(t for t, _ in GARBLED_JEWELRY) == sorted(COMMITTED.excluded_name_terms("jewelry"))


@pytest.mark.parametrize(
    "name",
    [
        "Amazon Collection Sterling Silver Birthstone Halo Heart Stud Earrings Ruby",
        "[Collection] Amazon Collection Sterling Silver Slide Initia Lene Pendant Necklace",
        "[Amazon Collection] Amazon Collection (AMBZO) Pt900 Dancing Stone Necklace",
        "AJC Collection Diamond K18 Yellow Gold Heart Motif Ring",
        "[An AJC Collection] an AJC Collection Diamond K10 White Gold Bird Motif Earrings 0212",
        "[An AJC Collection] an AJC Collection k18wg Diamond Earrings ajp04wg",
        "(white-gold, 0.13 carats) - 10k White Gold Princess Diamond Stud Earrings",
    ],
)
def test_readable_collection_names_are_kept(name: str) -> None:
    assert not select.name_excluded(name, COMMITTED.excluded_name_terms("jewelry/earrings"))


# --- final re-review ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "name",
    [
        "AmazonBasics High-Density Round Foam Roller (Certified Refurbished)",
        "AmazonBasics Kettle (Certified Renewed)",
        "Solimo Mug (certified  refurbished)",
    ],
)
def test_certified_refurbished_listings_are_rejected(name: str) -> None:
    assert check(make_record("B0CERT0001", name=name)) == select.REFURBISHED


def test_certified_without_parentheses_is_not_refurbished() -> None:
    record = make_record("B0CERT0002", name="Certified Organic Cotton Pillow Cover")
    assert isinstance(check(record), select.Listing)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("An Amazon Brand - Movian Ribe - 2 Seater Sofa", "Movian Ribe - 2 Seater Sofa"),
        ("An Amazon Brand: Movian Ribe 2 Seater Sofa", "Movian Ribe 2 Seater Sofa"),
        ("Amazon Brand's Solimo Flask", "Solimo Flask"),
        ("Amazon Brand’s Solimo Flask", "Solimo Flask"),
        ("Pan Amazon Brand Lid", "Pan Lid"),  # "an" inside "Pan" is not the article
    ],
)
def test_article_and_possessive_belong_to_the_phrase(raw: str, expected: str) -> None:
    assert clean.clean_name(raw) == expected


def test_phrase_is_removed_from_descriptions() -> None:
    html = "<p>An Amazon Brand - A stylish two-seater sofa with solid wood legs.</p>"
    assert clean.clean_description(html, []) == "A stylish two-seater sofa with solid wood legs."


def test_phrase_is_removed_from_bullets_and_empty_bullets_are_dropped() -> None:
    bullets = [
        "Soft cotton cover",
        "An Amazon brand product made in Europe",
        "Amazon Brand",
        "[Amazon Brand]",
        "Amazon Brand - Machine washable",
    ]
    assert clean.clean_bullets(bullets) == [
        "Soft cotton cover",
        "product made in Europe",
        "Machine washable",
    ]


def test_bullets_left_with_only_a_tagline_are_dropped() -> None:
    assert clean.clean_bullets(["Amazon Brand - by Amazon", "Soft cotton"]) == ["Soft cotton"]


@pytest.mark.parametrize("bullet", ["Import", "import.", "IMPORT"])
def test_import_is_provenance_only(bullet: str) -> None:
    assert clean.is_provenance_only(bullet)
    assert clean.clean_bullets([bullet, "Soft cotton"]) == ["Soft cotton"]


def test_import_with_content_is_kept() -> None:
    assert not clean.is_provenance_only("Import duty included")
