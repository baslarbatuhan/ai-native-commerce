"""Python port of commerce's category slugger (ADR-0005), used by ``validate`` only.

Source of truth:
``services/commerce/src/main/java/com/ainativecommerce/commerce/catalog/internal/Slugger.java``
(``slugify``, ``cut``, ``categorySlug``). Keep both in sync and copy new golden cases from
``SluggerTest`` into ``tests/test_slugs.py``. Product slugs are commerce's job and are not ported.
"""

from __future__ import annotations

import re
import unicodedata

MAX_NAME_PART = 80

_TURKISH = str.maketrans(
    {
        "ç": "c",
        "Ç": "c",
        "ğ": "g",
        "Ğ": "g",
        "ı": "i",
        "İ": "i",
        "ö": "o",
        "Ö": "o",
        "ş": "s",
        "Ş": "s",
        "ü": "u",
        "Ü": "u",
    }
)
_NON_ALPHANUMERIC = re.compile(r"[^a-z0-9]+")


def slugify(text: str) -> str:
    """Turkish transliteration, NFD without marks, lowercase, non-alphanumeric runs to ``-``."""
    transliterated = text.translate(_TURKISH)
    decomposed = unicodedata.normalize("NFD", transliterated)
    without_marks = "".join(c for c in decomposed if not unicodedata.category(c).startswith("M"))
    # Java's toLowerCase(Locale.ROOT). Only [a-z0-9] survive the next step, so non-ASCII differences
    # between
    # Java and Python lowercasing cannot reach the output; the Turkish letters were transliterated
    # above.
    lower = without_marks.lower()
    return _NON_ALPHANUMERIC.sub("-", lower).strip("-")


def category_slug(name: str) -> str:
    """The category slug, or an empty string when the name has no slug characters."""
    return cut(slugify(name))


def cut(slug: str) -> str:
    """Cuts a slug to MAX_NAME_PART characters, at the last hyphen if the cut splits a word."""
    if len(slug) <= MAX_NAME_PART:
        return slug
    if slug[MAX_NAME_PART] == "-":
        return slug[:MAX_NAME_PART].strip("-")
    head = slug[:MAX_NAME_PART]
    last_hyphen = head.rfind("-")
    return (head[:last_hyphen] if last_hyphen > 0 else head).strip("-")
