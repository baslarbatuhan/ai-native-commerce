from __future__ import annotations

import unicodedata

import pytest

from anc_data import clean

TURKISH = "İ ı Ş ş Ğ ğ Ç ç Ö ö Ü ü"

TEXT_FIXTURES = [
    "  Plain   text\twith\nbreaks  ",
    "Café au lait",  # decomposed e + combining acute
    "zero​width‍ joiner﻿",
    "ctrl\x00chars\x07here",
    "• Bullet point",
    "- Dash bullet",
    "* Star bullet",
    "· Middle dot bullet",
    "• - * nested markers",
    "-5 °C rated",
    "Amazon Brand - Rivet Sofa",
    "Amazon Brand – Stone & Beam Rug",
    "Amazon Brand — Solimo Mug",
    "Amazon Brand - Amazon Brand - Doubled",
    "Amazon Basics Pillow",
    "AmazonBasics Kettle",
    "Amazon Essentials Women's Tee",
    TURKISH,
    "Yatak ve Banyo İçin Şık Örtü",
    "word " * 80,
    "x" * 500,
]


def test_nfc() -> None:
    out = clean.clean_text("Café")
    assert out == "Café"
    assert out is not None
    assert unicodedata.is_normalized("NFC", out)


def test_control_and_zero_width_characters_are_removed() -> None:
    assert clean.clean_text("a​b‌c‍d⁠e﻿f­g") == "abcdefg"
    assert clean.clean_text("a\x00b\x07c") == "abc"
    assert clean.clean_text("a\tb\nc\r\nd") == "a b c d"


def test_whitespace_is_collapsed_and_trimmed() -> None:
    assert clean.clean_text("  a   b \u00a0 c  ") == "a b c"  # NBSP counts as whitespace


def test_only_whitespace_or_invisible_is_none() -> None:
    assert clean.clean_text("   ") is None
    assert clean.clean_text("​​") is None
    assert clean.clean_text(None) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("• Soft cotton", "Soft cotton"),
        ("- Soft cotton", "Soft cotton"),
        ("* Soft cotton", "Soft cotton"),
        ("· Soft cotton", "Soft cotton"),
        ("•Soft cotton", "Soft cotton"),
        ("• - * Soft cotton", "Soft cotton"),
        ("-5 °C rated", "-5 °C rated"),
        ("Non-stick - easy clean", "Non-stick - easy clean"),
    ],
)
def test_leading_bullet_markers(raw: str, expected: str) -> None:
    assert clean.clean_text(raw) == expected


@pytest.mark.parametrize(
    "raw",
    [
        "See https://example.com for details",
        "Visit www.example.com",
        "http://x.y/z",
        "HTTPS://EXAMPLE.COM",
    ],
)
def test_values_containing_urls_are_dropped(raw: str) -> None:
    assert clean.clean_text(raw) is None


def test_case_is_never_changed() -> None:
    assert clean.clean_text("iPhone CASE İstanbul ışık") == "iPhone CASE İstanbul ışık"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Amazon Brand - Rivet Mid-Century Sofa", "Rivet Mid-Century Sofa"),
        ("Amazon Brand – Stone & Beam Rug", "Stone & Beam Rug"),
        ("Amazon Brand — Solimo Mug", "Solimo Mug"),
        ("Amazon Brand -Rivet Chair", "Rivet Chair"),
        ("Amazon Basics Microfiber Pillow", "Amazon Basics Microfiber Pillow"),
        ("AmazonBasics Kettle", "AmazonBasics Kettle"),
        ("Amazon Essentials Women's Tee", "Amazon Essentials Women's Tee"),
        # Changed on purpose (QA review): the standalone phrase is removed anywhere in a name.
        ("Amazon Brand Story", "Story"),
    ],
)
def test_amazon_brand_prefix(raw: str, expected: str) -> None:
    assert clean.clean_name(raw) == expected


def test_name_is_cut_at_a_word_boundary_at_200() -> None:
    name = clean.clean_name("word " * 80)
    assert name is not None
    assert len(name) <= 200
    assert name.endswith("word")
    assert len(name) == 199  # 40 words of 4 + 39 spaces


def test_bullets_cut_at_the_last_sentence_end_within_300() -> None:
    first = "First sentence is here. " + "a" * 150 + "."
    raw = first + " " + "b " * 200
    out = clean.clean_bullets([raw])
    assert out == [first]


def test_bullets_without_sentence_end_cut_at_a_word_with_ellipsis() -> None:
    raw = "word " * 100
    (out,) = clean.clean_bullets([raw])
    assert len(out) <= 300
    assert out.endswith("word…")


def test_bullets_capped_at_5_and_deduped_casefolded() -> None:
    raw = ["Soft", "soft", "SOFT!", "Warm", "Light", "Durable", "Washable", "Extra"]
    assert clean.clean_bullets(raw) == ["Soft", "Warm", "Light", "Durable", "Washable"]


def test_bullets_drop_empty_and_url_values() -> None:
    assert clean.clean_bullets(["", "  ", "see www.x.com", "Kept"]) == ["Kept"]


def test_description_html() -> None:
    html = (
        "<p>Soft &amp; warm.<br>Machine&nbsp;washable.</p>"
        "<ul><li>Item <b>one</b></li><li>Item two</li></ul>"
        "<script>alert('x')</script><style>p {color: red}</style>Tail"
    )
    assert clean.html_to_lines(html) == [
        "Soft & warm.",
        "Machine washable.",
        "Item one",
        "Item two",
        "Tail",
    ]
    assert (
        clean.clean_description(html, []) == "Soft & warm. Machine washable. Item one Item two Tail"
    )


def test_description_nested_tags() -> None:
    assert clean.html_to_lines("<div><p><span>A <i>b</i></span></p></div>") == ["A b"]


def test_description_dropped_when_it_repeats_the_bullets() -> None:
    bullets = ["Soft cotton", "Machine washable"]
    assert clean.clean_description("<p>Soft cotton.</p><p>Machine washable</p>", bullets) is None
    assert clean.clean_description("A different and longer text.", bullets) == (
        "A different and longer text."
    )


def test_description_absent_or_empty_is_none() -> None:
    assert clean.clean_description(None, []) is None
    assert clean.clean_description("<p> </p><script>x</script>", []) is None


def test_description_cut_at_1000_at_a_sentence_boundary() -> None:
    sentence = "This is a sentence of moderate length for the test. "
    text = clean.clean_description(sentence * 40, [])
    assert text is not None
    assert len(text) <= 1000
    assert text.endswith("test.")


@pytest.mark.parametrize("raw", TEXT_FIXTURES)
def test_idempotence(raw: str) -> None:
    once = clean.clean_text(raw)
    assert clean.clean_text(once) == once
    name = clean.clean_name(raw)
    assert clean.clean_name(name) == name
    bullets = clean.clean_bullets([raw, raw + " extra"])
    assert clean.clean_bullets(bullets) == bullets
    description = clean.clean_description(raw, [])
    assert clean.clean_description(description, []) == description


def test_turkish_letters_pass_through_every_function_byte_for_byte() -> None:
    expected = TURKISH.encode("utf-8")
    for out in (
        clean.clean_text(TURKISH),
        clean.clean_name(TURKISH),
        clean.cut_at_word(TURKISH, 200),
        clean.cut_at_sentence(TURKISH, 300),
        clean.clean_description(f"<p>{TURKISH}</p>", []),
        *clean.clean_bullets([TURKISH]),
    ):
        assert out is not None
        assert out.encode("utf-8") == expected


def test_turkish_decomposed_input_is_composed() -> None:
    decomposed = unicodedata.normalize("NFD", TURKISH)
    assert decomposed != TURKISH
    out = clean.clean_text(decomposed)
    assert out is not None
    assert out.encode("utf-8") == TURKISH.encode("utf-8")
