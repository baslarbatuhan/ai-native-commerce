"""Golden cases copied from the Java source of truth:
services/commerce/src/test/java/com/ainativecommerce/commerce/catalog/internal/SluggerTest.java (for
services/commerce/src/main/java/com/ainativecommerce/commerce/catalog/internal/Slugger.java).

When Slugger changes, change slugs.py and copy the new golden cases here.
"""

from __future__ import annotations

import re

import pytest

from anc_data import slugs

SLUG = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("İstanbul", "istanbul"),
        ("ISPARTA", "isparta"),
        ("ılık ırmak", "ilik-irmak"),
        ("Işık", "isik"),
        ("Şişe ve Şeker", "sise-ve-seker"),
        ("Yağmurluk Ğ", "yagmurluk-g"),
        ("Çocuk Ürünleri Öğretici", "cocuk-urunleri-ogretici"),
        ("Ev ve Mutfak", "ev-ve-mutfak"),
        ("Pişirme Gereçleri", "pisirme-gerecleri"),
        ("Café Crème", "cafe-creme"),
    ],
)
def test_transliterates_turkish_and_strips_diacritics(text: str, expected: str) -> None:
    assert slugs.slugify(text) == expected


def test_never_lowercases_with_a_turkish_locale() -> None:
    assert slugs.slugify("IKEA ID") == "ikea-id"


def test_capital_dotted_i_is_one_letter_not_i_plus_combining_dot() -> None:
    # Python's "İ".lower() is "i̇" (two code points); the transliteration must run before
    # lowercasing.
    assert slugs.slugify("İİ") == "ii"
    assert slugs.slugify("ÇĞIİÖŞÜ çğıiöşü") == "cgiiosu-cgiiosu"


def test_collapses_punctuation_and_whitespace_into_single_hyphens() -> None:
    assert (
        slugs.slugify("Kuzina Non-Stick Frying Pan, 28 cm") == "kuzina-non-stick-frying-pan-28-cm"
    )
    assert slugs.slugify("Home & Kitchen") == "home-kitchen"
    assert slugs.slugify("a -- b __ c / d") == "a-b-c-d"


def test_trims_leading_and_trailing_hyphens() -> None:
    assert slugs.slugify("  --(Special Edition)!! ") == "special-edition"
    assert slugs.slugify("-x-") == "x"


def test_name_without_slug_characters_yields_an_empty_category_slug() -> None:
    assert slugs.category_slug("—") == ""
    assert slugs.category_slug("™ — !!!") == ""
    assert slugs.category_slug("日本語") == ""


def test_cuts_at_a_word_boundary_at_80_characters() -> None:
    slug = slugs.category_slug("word " * 30)  # "word-word-..." = 149 characters
    assert len(slug) <= slugs.MAX_NAME_PART
    assert slug.endswith("word")
    assert not slug.endswith("-")
    assert all(part == "word" for part in slug.split("-"))
    assert SLUG.match(slug)


def test_cuts_exactly_at_the_limit_when_the_next_character_is_a_hyphen() -> None:
    eighty = "a" * 39 + "-" + "b" * 40
    assert len(eighty) == 80
    assert slugs.cut(eighty + "-tail") == eighty


def test_hard_cuts_a_single_word_longer_than_the_limit() -> None:
    assert len(slugs.cut("x" * 100)) == 80


def test_home_decor_names() -> None:
    # The reason the seed's home-decor root is "Dekorasyon": "Ev Dekorasyonu" is a sample-catalog
    # slug.
    assert slugs.category_slug("Ev Dekorasyonu") == "ev-dekorasyonu"
    assert slugs.category_slug("Home Décor") == "home-decor"
    assert slugs.category_slug("Kozmetik ve Kişisel Bakım") == "kozmetik-ve-kisisel-bakim"
