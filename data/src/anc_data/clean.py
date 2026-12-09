"""Text cleaning for names, bullets, descriptions and attribute values (plan 1.2, "Cleaning").

Rules: NFC; control and zero-width characters removed; whitespace collapsed and trimmed; leading
bullet markers stripped; values containing URLs dropped; **case is never changed**. Turkish text in
particular is never case-transformed (``"İ".lower()`` is two code points, ``"i".upper()`` is
``"I"``). English-only keys use ``casefold()`` (see ``dedupe_key``).
"""

from __future__ import annotations

import re
import unicodedata
from html.parser import HTMLParser

NAME_MAX = 200
BULLET_MAX = 300
DESCRIPTION_MAX = 1000
MAX_BULLETS = 5
ELLIPSIS = "…"

# Zero-width and invisible formatting characters that are not control characters (Cc).
_ZERO_WIDTH = frozenset("​‌‍⁠﻿­᠎")
_URL = re.compile(r"(?:https?://|www\.)\S", re.IGNORECASE)
# "•" and "·" are always markers; "-" and "*" only when followed by whitespace (keeps "-5 °C").
_BULLET_MARKERS = re.compile(r"^(?:[•·]\s*|[-*]\s+)+")
# "Amazon Brand -/–/—" and "[Amazon Brand]" (any spacing, optional dash), also when repeated.
_AMAZON_BRAND_PREFIX = re.compile(
    r"^(?:(?:Amazon\s+Brand\s*[-–—]|\[\s*Amazon\s+Brand\s*\]\s*[-–—]?)\s*)+"
)
# Bullets that are only a brand tagline (compared casefolded, trailing punctuation ignored).
_TAGLINES = frozenset({"an amazon brand", "amazon brand", "by amazon"})
_TAGLINE_TRAILING = " .!?,;:-–—"
# "<X> by Amazon" / "<X> by Amazon.com" brand values -> "<X>" (X non-empty).
_BY_AMAZON_BRAND = re.compile(r"^(?P<brand>.*\S)\s+by\s+Amazon(?:\.com)?$", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")
_TRAILING_JOINERS = " ,;:-–—/&"
_NON_WORD = re.compile(r"\W+")


def clean_text(value: str | None) -> str | None:
    """Full cleaning of one text value; None when nothing is left or the value contains a URL."""
    if value is None:
        return None
    text = unicodedata.normalize("NFC", value)
    chars: list[str] = []
    for c in text:
        if c in _ZERO_WIDTH:
            continue
        if unicodedata.category(c) == "Cc":
            # Tabs/newlines separate words; other control characters are dropped.
            if c in "\t\n\r\x0b\x0c\x1c\x1d\x1e\x1f\x85":
                chars.append(" ")
            continue
        chars.append(c)
    text = " ".join("".join(chars).split())
    text = _BULLET_MARKERS.sub("", text).strip()
    if not text or _URL.search(text):
        return None
    return text


def cut_at_word(text: str, limit: int, *, ellipsis: bool = False) -> str:
    """At most ``limit`` characters, cut at the last whitespace (plus ``…`` when requested)."""
    if len(text) <= limit:
        return text
    budget = limit - (len(ELLIPSIS) if ellipsis else 0)
    head = text[: budget + 1]
    space = head.rfind(" ")
    cut = head[:space] if space > 0 else text[:budget]
    cut = cut.rstrip(_TRAILING_JOINERS)
    return cut + ELLIPSIS if ellipsis else cut


def cut_at_sentence(text: str, limit: int) -> str:
    """At most ``limit`` characters: at the last sentence end, else at a word plus ``…``."""
    if len(text) <= limit:
        return text
    last_end = 0
    for match in _SENTENCE_END.finditer(text, 0, limit):
        if match.end() <= limit:
            last_end = match.end()
    if last_end > 0:
        return text[:last_end]
    return cut_at_word(text, limit, ellipsis=True)


def full_name(value: str | None) -> str | None:
    """A cleaned name without the ``Amazon Brand -/–/—`` or ``[Amazon Brand]`` prefix, uncut.

    Used for the eligibility length check.

    Brand-named products (``Amazon Basics …``, ``AmazonBasics …``, ``Amazon Essentials …``) are left
    unchanged.
    """
    text = clean_text(value)
    if text is None:
        return None
    return clean_text(_AMAZON_BRAND_PREFIX.sub("", text, count=1))


def clean_name(value: str | None) -> str | None:
    """Clean a product name: ``full_name``, cut at 200 characters at a word boundary."""
    text = full_name(value)
    return None if text is None else cut_at_word(text, NAME_MAX)


def dedupe_key(text: str) -> str:
    """English-only comparison key (casefolded, punctuation-insensitive). Never for Turkish."""
    return _NON_WORD.sub(" ", text.casefold()).strip()


def is_brand_tagline(text: str) -> bool:
    """``An Amazon Brand``, ``Amazon Brand`` or ``by Amazon`` alone (case and trailing punctuation
    ignored)."""
    return text.casefold().rstrip(_TAGLINE_TRAILING) in _TAGLINES


def clean_brand(value: str | None) -> str | None:
    """Cleaned brand; ``<X> by Amazon(.com)`` becomes ``<X>``.

    ``Amazon Basics``, ``AmazonBasics`` and ``Amazon Essentials`` are brand values and stay as they
    are.
    """
    text = clean_text(value)
    if text is None:
        return None
    match = _BY_AMAZON_BRAND.match(text)
    return match.group("brand") if match else text


def clean_bullets(values: list[str]) -> list[str]:
    """At most 5 bullets, cleaned, deduped (casefolded), brand taglines dropped, each cut to 300
    characters."""
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = clean_text(value)
        if text is None:
            continue
        if is_brand_tagline(text):
            continue
        text = cut_at_sentence(text, BULLET_MAX)
        key = dedupe_key(text)
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(text)
        if len(out) == MAX_BULLETS:
            break
    return out


class _HtmlStripper(HTMLParser):
    _BREAKS = frozenset(
        {"br", "p", "li", "div", "ul", "ol", "tr", "h1", "h2", "h3", "h4", "h5", "h6"}
    )
    _DROPPED = frozenset({"script", "style"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._dropped_depth = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._DROPPED:
            self._dropped_depth += 1
        elif tag in self._BREAKS:
            self.parts.append("\n")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._BREAKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._DROPPED:
            self._dropped_depth = max(0, self._dropped_depth - 1)
        elif tag in self._BREAKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if self._dropped_depth == 0:
            self.parts.append(data)


def html_to_lines(html: str) -> list[str]:
    """ABO HTML to text lines (``<br>``, ``<p>``, ``<li>``… break; script/style dropped)."""
    stripper = _HtmlStripper()
    stripper.feed(html)
    stripper.close()
    lines = []
    for raw in "".join(stripper.parts).split("\n"):
        text = clean_text(raw)
        if text is not None:
            lines.append(text)
    return lines


def clean_description(html: str | None, bullets: list[str]) -> str | None:
    """Description (≤ 1,000 characters, sentence boundary); None if absent or repeating bullets."""
    if html is None:
        return None
    lines = html_to_lines(html)
    if not lines:
        return None
    text = clean_text(" ".join(lines))
    if text is None:
        return None
    key = dedupe_key(text)
    if not key or key in dedupe_key(" ".join(bullets)):
        return None
    return cut_at_sentence(text, DESCRIPTION_MAX)
