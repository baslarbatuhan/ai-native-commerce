"""Sentence segmentation for MT (used by T4's translator; T3 wires it into assembly).

``split`` returns ``(text, separator)`` pairs; ``reassemble`` joins them back exactly, so
translating each ``text`` and keeping each ``separator`` preserves the original layout. A boundary
is ``.``/``!``/``?`` (plus closing quotes or brackets) followed by whitespace, unless the word
before is a known abbreviation (``e.g.``, ``approx.``, ``No.``, single initials) or the next word
starts with a lowercase letter. Decimals (``2.5 cm``) and inch marks (``12" x 16"``) never create a
boundary on their own: no whitespace follows the dot, and a bare mark is not a sentence end. Pieces
longer than ``MAX_PIECE`` are split at ``;``, then ``,``, then whitespace, and greedily re-merged up
to the limit.
"""

from __future__ import annotations

import re
from itertools import pairwise

MAX_PIECE = 400

Segment = tuple[str, str]

_ABBREVIATIONS = frozenset(
    {
        "e.g.",
        "i.e.",
        "etc.",
        "approx.",
        "appx.",
        "no.",
        "nos.",
        "vs.",
        "inc.",
        "ltd.",
        "co.",
        "corp.",
        "dr.",
        "mr.",
        "mrs.",
        "ms.",
        "st.",
        "ft.",
        "oz.",
        "lb.",
        "lbs.",
        "qty.",
        "pcs.",
        "dia.",
        "max.",
        "min.",
        "incl.",
        "est.",
        "fig.",
    }
)
_SENTENCE_BOUNDARY = re.compile(r"[.!?][\"'”’)\]]*(\s+)")
_SEMICOLON = re.compile(r";(\s+)")
_COMMA = re.compile(r",(\s+)")
_SPACE = re.compile(r"(\s+)")
_INITIAL = re.compile(r"^[A-Z]\.$")


def _pieces(text: str, cuts: list[int]) -> list[Segment]:
    """Cut ``text`` at the positions; each piece's trailing whitespace becomes its separator."""
    out: list[Segment] = []
    for start, end in pairwise([0, *cuts, len(text)]):
        piece = text[start:end]
        body = piece.rstrip()
        out.append((body, piece[len(body) :]))
    return out


def is_abbreviation(text: str, punct_end: int) -> bool:
    """True when the word ending at ``punct_end`` (just after its ".") is a known abbreviation."""
    start = text.rfind(" ", 0, punct_end) + 1
    word = text[start:punct_end].lstrip("(\"'")
    return word.casefold() in _ABBREVIATIONS or bool(_INITIAL.match(word))


def _sentence_cuts(text: str) -> list[int]:
    cuts: list[int] = []
    for match in _SENTENCE_BOUNDARY.finditer(text):
        ws_end = match.end(1)
        if ws_end >= len(text):
            break
        if is_abbreviation(text, match.start() + 1) or text[ws_end].islower():
            continue
        cuts.append(ws_end)
    return cuts


def _delimiter_cuts(text: str, pattern: re.Pattern[str]) -> list[int]:
    return [m.end(1) for m in pattern.finditer(text) if 0 < m.start(1) and m.end(1) < len(text)]


def _merge(parts: list[Segment]) -> list[Segment]:
    """Greedily re-merge adjacent parts while the merged text stays within MAX_PIECE."""
    merged: list[Segment] = []
    for body, sep in parts:
        if merged:
            prev_body, prev_sep = merged[-1]
            if len(prev_body) + len(prev_sep) + len(body) <= MAX_PIECE:
                merged[-1] = (prev_body + prev_sep + body, sep)
                continue
        merged.append((body, sep))
    return merged


def _split_long(body: str, sep: str) -> list[Segment]:
    if len(body) <= MAX_PIECE:
        return [(body, sep)]
    for pattern in (_SEMICOLON, _COMMA, _SPACE):
        cuts = _delimiter_cuts(body, pattern)
        if cuts:
            out: list[Segment] = []
            for part_body, part_sep in _merge(_pieces(body, cuts)):
                out.extend(_split_long(part_body, part_sep))
            last_body, _ = out[-1]
            out[-1] = (last_body, sep)
            return out
    return [(body, sep)]  # a single token longer than the limit stays whole


def split(text: str) -> list[Segment]:
    """Split cleaned text into translatable pieces; ``reassemble(split(t)) == t`` always."""
    if not text:
        return []
    out: list[Segment] = []
    for body, sep in _pieces(text, _sentence_cuts(text)):
        out.extend(_split_long(body, sep))
    return out


def reassemble(segments: list[Segment]) -> str:
    return "".join(body + sep for body, sep in segments)
