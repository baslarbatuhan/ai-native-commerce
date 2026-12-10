"""Text cleaning for names, bullets, descriptions and attribute values (plan 1.2, "Cleaning").

Rules: NFC; control and zero-width characters removed; whitespace collapsed and trimmed; leading
bullet markers stripped; values containing URLs dropped; **case is never changed**. Turkish text in
particular is never case-transformed (``"İ".lower()`` is two code points, ``"i".upper()`` is
``"I"``). English-only keys use ``casefold()`` (see ``dedupe_key``).
"""

from __future__ import annotations

import html
import re
import unicodedata
from html.parser import HTMLParser

from anc_data.segment import is_abbreviation

NAME_MAX = 200
BULLET_MAX = 300
DESCRIPTION_MAX = 1000
DESCRIPTION_MIN = 20
MAX_BULLETS = 5
ELLIPSIS = "…"

_URL = re.compile(r"(?:https?://|www\.)\S", re.IGNORECASE)
# "•" and "·" are always markers; "-" and "*" only when followed by whitespace (keeps "-5 °C").
_BULLET_MARKERS = re.compile(r"^(?:[•·]\s*|[-*]\s+)+")
# A standalone "Amazon Brand" phrase (plain, [bracketed] or (parenthesized)) and its separator.
# A leading article ("An Amazon Brand") and a possessive ("Amazon Brand's") belong to the phrase.
_AMAZON_BRAND = (
    r"(?:\[\s*Amazon\s+Brand\s*\]|\(\s*Amazon\s+Brand\s*\)"
    r"|\b(?:An\s+)?Amazon\s+Brand(?:['’]s)?\b)"
)
_SEPARATOR = r"[-–—:|]"
_AMAZON_BRAND_WITH_FOLLOWING_SEP = re.compile(rf"{_AMAZON_BRAND}\s*{_SEPARATOR}\s*", re.IGNORECASE)
_AMAZON_BRAND_WITH_PRECEDING_SEP = re.compile(
    rf"\s*(?:{_SEPARATOR}\s*)?{_AMAZON_BRAND}", re.IGNORECASE
)
# Bullets that are only a brand tagline (compared casefolded, trailing punctuation ignored).
_TAGLINES = frozenset({"an amazon brand", "amazon brand", "by amazon"})
_TAGLINE_TRAILING = " .!?,;:-–—"
# Provenance-only bullets.
_PROVENANCE = frozenset({"imported", "import", "domestic"})
_MADE_IN = re.compile(r"made in (?:the )?(?P<place>[\w.'’ -]+)")
_PLACE_STOPWORDS = frozenset({"with", "from", "using", "by", "for", "and"})
# Description placeholders (compared casefolded after cleaning).
_PLACEHOLDERS = frozenset({"nan", "none", "null"})
# "<X> by Amazon" / "<X> by Amazon.com" brand values -> "<X>" (X non-empty).
_BY_AMAZON_BRAND = re.compile(r"^(?P<brand>.*\S)\s+by\s+Amazon(?:\.com)?$", re.IGNORECASE)
_SENTENCE_END = re.compile(r"[.!?][\"')\]]*(?=\s|$)")
_TRAILING_JOINERS = " ,;:-–—/&"
_NON_WORD = re.compile(r"\W+")
# A superscript zero used as a degree sign ("60⁰C") is the degree sign; the MT model would read it
# as a digit ("600C").
_SUPERSCRIPT_DEGREE = re.compile(r"⁰([CF])(?![^\W\d_])")


def _unescape(text: str) -> str:
    """HTML entities (``&amp;``, ``&eacute;``, ``&quot;``) to characters, repeated until stable
    (``&amp;amp;`` is fully decoded), so cleaning stays idempotent. Each round only shortens."""
    while "&" in text:
        decoded = html.unescape(text)
        if decoded == text:
            break
        text = decoded
    return text


def clean_text(value: str | None) -> str | None:
    """Full cleaning of one text value; None when nothing is left or the value contains a URL.

    Order: HTML entities decoded; control (``Cc``) and format (``Cf``: zero-width, soft hyphen,
    bidi controls, BOM) characters removed, whitespace controls becoming spaces; then NFC (after the
    removal, so a zero-width character between a letter and its combining mark cannot block
    composition, and a second pass changes nothing); a superscript-zero degree sign (``60⁰C``,
    ``⁰F``) becomes ``°``; whitespace collapsed; bullet markers stripped.
    """
    if value is None:
        return None
    chars: list[str] = []
    for c in _unescape(value):
        category = unicodedata.category(c)
        if category == "Cf":
            continue
        if category == "Cc":
            # Tabs/newlines separate words; other control characters are dropped.
            if c in "\t\n\r\x0b\x0c\x1c\x1d\x1e\x1f\x85":
                chars.append(" ")
            continue
        chars.append(c)
    text = unicodedata.normalize("NFC", "".join(chars))
    text = _SUPERSCRIPT_DEGREE.sub(r"°\1", text)
    text = " ".join(text.split())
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
    # Search the whole text, so the "followed by whitespace or end" lookahead sees the real next
    # character (a "." at the limit of "2.5" is not a sentence end); skip abbreviations ("approx.").
    last_end = 0
    for match in _SENTENCE_END.finditer(text):
        if match.end() > limit:
            break
        if not is_abbreviation(text, match.start() + 1):
            last_end = match.end()
    if last_end > 0:
        return text[:last_end]
    return cut_at_word(text, limit, ellipsis=True)


def strip_amazon_brand(text: str) -> str:
    """Remove every standalone ``Amazon Brand`` phrase (also ``[Amazon Brand]``/``(Amazon Brand)``)
    with its adjacent separator (``-``, ``–``, ``—``, ``:``, ``|``): the following one if present,
    else the preceding one. Spaces are collapsed. ``Amazon Basics``, ``AmazonBasics``, ``Amazon
    Essentials`` and words like ``Amazon Branded`` are not the phrase and stay."""
    out = _AMAZON_BRAND_WITH_FOLLOWING_SEP.sub(" ", text)
    out = _AMAZON_BRAND_WITH_PRECEDING_SEP.sub(" ", out)
    return " ".join(out.split())


def full_name(value: str | None) -> str | None:
    """A cleaned name without ``Amazon Brand`` phrases (``strip_amazon_brand``), uncut.

    Used for the eligibility length check.
    """
    text = clean_text(value)
    if text is None:
        return None
    return clean_text(strip_amazon_brand(text))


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


def is_provenance_only(text: str) -> bool:
    """``Imported``, ``Domestic`` or ``Made in <place>`` alone (case, trailing punctuation ignored).

    ``<place>`` is 1-4 words without with/from/using/by/for/and, so "Made in Italy with premium
    leather" is real content and stays.
    """
    key = text.casefold().rstrip(_TAGLINE_TRAILING)
    if key in _PROVENANCE:
        return True
    match = _MADE_IN.fullmatch(key)
    if match is None:
        return False
    words = match.group("place").split()
    return 1 <= len(words) <= 4 and not _PLACE_STOPWORDS.intersection(words)


def clean_brand(value: str | None) -> str | None:
    """Cleaned brand: ``Amazon Brand`` phrases removed like in names (``Amazon Brand - Solimo`` ->
    ``Solimo``), then ``<X> by Amazon(.com)`` -> ``<X>``; None when nothing is left.

    ``Amazon Basics``, ``AmazonBasics`` and ``Amazon Essentials`` are brand values and stay as they
    are.
    """
    text = clean_text(value)
    if text is None:
        return None
    text = clean_text(strip_amazon_brand(text))
    if text is None:
        return None
    match = _BY_AMAZON_BRAND.match(text)
    return match.group("brand") if match else text


def clean_bullets(values: list[str]) -> list[str]:
    """At most 5 bullets: cleaned, ``Amazon Brand`` phrases removed, then brand taglines,
    provenance-only and empty bullets dropped, deduped (casefolded), each cut to 300 characters."""
    out: list[str] = []
    seen: set[str] = set()
    for value in values:
        text = clean_text(value)
        if text is not None:
            text = clean_text(strip_amazon_brand(text))
        if text is None:
            continue
        if is_brand_tagline(text) or is_provenance_only(text):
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
    """Description (≤ 1,000 characters, sentence boundary).

    ``Amazon Brand`` phrases are removed (``An Amazon Brand - …``). None when absent, a placeholder
    (``nan``/``none``/``null``), a brand tagline, shorter than 20 characters after cleaning
    (``Shoes.``), or repeating the bullets. None never counts toward eligibility.
    """
    if html is None:
        return None
    lines = html_to_lines(html)
    if not lines:
        return None
    text = clean_text(" ".join(lines))
    if text is not None:
        text = clean_text(strip_amazon_brand(text))
    if text is None:
        return None
    if text.casefold() in _PLACEHOLDERS or is_brand_tagline(text) or len(text) < DESCRIPTION_MIN:
        return None
    key = dedupe_key(text)
    if not key or key in dedupe_key(" ".join(bullets)):
        return None
    return cut_at_sentence(text, DESCRIPTION_MAX)
