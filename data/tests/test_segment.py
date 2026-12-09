from __future__ import annotations

import pytest

from anc_data import segment


def bodies(text: str) -> list[str]:
    return [body for body, _ in segment.split(text)]


def test_simple_sentences() -> None:
    assert bodies("Soft cotton. Machine washable! Why not? Yes") == [
        "Soft cotton.",
        "Machine washable!",
        "Why not?",
        "Yes",
    ]


@pytest.mark.parametrize(
    "text",
    [
        "Use soft fabrics, e.g. Cotton or linen.",
        "Weighs approx. 3 kg in total.",
        "Model No. 5 is the classic.",
        "Holds 12 oz. Of coffee.",
        "Designed by J. R. Smith in Oslo.",
        "Compare vs. Other brands.",
    ],
)
def test_abbreviations_are_not_boundaries(text: str) -> None:
    assert bodies(text) == [text]


def test_lowercase_next_word_is_not_a_boundary() -> None:
    assert bodies("Fits the U.S. market. sizes run small.") == [
        "Fits the U.S. market. sizes run small."
    ]


def test_decimals_are_not_boundaries() -> None:
    assert bodies("The pad is 2.5 cm thick. It weighs 1.25 kg.") == [
        "The pad is 2.5 cm thick.",
        "It weighs 1.25 kg.",
    ]


def test_inch_marks() -> None:
    assert bodies('Fits a 12" x 16" print. Frame is black.') == [
        'Fits a 12" x 16" print.',
        "Frame is black.",
    ]
    assert bodies('Measures 5" W x 3" H overall') == ['Measures 5" W x 3" H overall']
    assert bodies('Screen is 15.6". Bag is padded.') == ['Screen is 15.6".', "Bag is padded."]


def test_closing_quotes_and_brackets_stay_with_their_sentence() -> None:
    assert bodies('He said "Great." Then left. (It works.) Next') == [
        'He said "Great."',
        "Then left.",
        "(It works.)",
        "Next",
    ]


def test_long_pieces_split_at_semicolons_first() -> None:
    part = "a" * 150
    text = f"{part}; {part}; {part}; {part}"
    pieces = bodies(text)
    assert all(len(p) <= segment.MAX_PIECE for p in pieces)
    assert pieces == [f"{part}; {part};", f"{part}; {part}"]


def test_long_pieces_split_at_commas_when_no_semicolons() -> None:
    part = "b" * 150
    pieces = bodies(f"{part}, {part}, {part}")
    assert pieces == [f"{part}, {part},", part]


def test_long_pieces_without_delimiters_split_at_whitespace() -> None:
    text = " ".join(["word"] * 200)  # 999 characters
    pieces = bodies(text)
    assert len(pieces) == 3
    assert all(len(p) <= segment.MAX_PIECE for p in pieces)


def test_a_single_overlong_token_stays_whole() -> None:
    token = "x" * 450
    assert bodies(token) == [token]


@pytest.mark.parametrize(
    "text",
    [
        "",
        "One.",
        "  Leading space. Trailing space.  ",
        "Soft cotton.  Two spaces. Then\tTab.",
        'Fits a 12" x 16" print. Frame is black.',
        ("c" * 150 + "; ") * 5 + "end.",
        ("d" * 150 + ", ") * 5 + "end. Next sentence here.",
        " ".join(["word"] * 300),
        "Türkçe metin. İkinci cümle burada.",
    ],
)
def test_order_preserving_reassembly(text: str) -> None:
    pieces = segment.split(text)
    assert segment.reassemble(pieces) == text
    translated = segment.reassemble([(body.upper(), sep) for body, sep in pieces])
    assert len(translated) == len(text)
