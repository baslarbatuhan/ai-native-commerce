"""Brand prefix detach/re-attach for product names (plan 1.2, "Machine translation").

Brands are never translated (ADR-0005), but MT happily translates a brand that is an English word
("Rivet" -> "Perçin"). When the cleaned name starts with the brand (compared casefolded, ending at a
word boundary, ignoring the brand's trailing punctuation and hyphens), only the rest of the name is
translated and the brand prefix is put back verbatim, with the original separator (``"find. "``,
``"FIND- "``, ``"Rivet - "``).

Known limit: brands inside bullets and descriptions ("Mama Bear", "Stone & Beam") are translated
like any other text; the manifest counts the highlights that lose their brand.
"""

from __future__ import annotations

from dataclasses import dataclass

# Characters between the brand and the rest of the name that belong to the prefix.
_SEPARATORS = " -–—:|,/."
# Trailing characters ignored on the brand value, so the brand "find." also matches the names
# "FIND …", "FIND- …" and "Find. …" (all kept verbatim in the prefix).
BRAND_TRAILING = " .-–—:|,/"


@dataclass(frozen=True)
class NameParts:
    """``prefix + remainder == name``; ``remainder`` is the only part that is translated."""

    prefix: str
    remainder: str

    def join(self, translated_remainder: str) -> str:
        return self.prefix + translated_remainder


def split_name(name: str, brand: str | None, *, relaxed: bool = True) -> NameParts:
    """Detach a leading brand; names without one (or that are only the brand) stay whole.

    A brand-only name has nothing to translate, so its remainder is empty and the caller keeps the
    name as it is. ``relaxed=False`` is the first rule (the brand value exactly, case aside), kept
    to count what the relaxed match adds.
    """
    core = (brand.rstrip(BRAND_TRAILING) if relaxed else brand) if brand else ""
    if not core:
        return NameParts("", name)
    head = name[: len(core)]
    if head.casefold() != core.casefold():
        return NameParts("", name)
    rest = name[len(core) :]
    if rest and (rest[0].isalnum() or rest[0] == "_"):
        return NameParts("", name)  # "Rivets ..." does not start with the brand "Rivet"
    remainder = rest.lstrip(_SEPARATORS)
    prefix = name[: len(name) - len(remainder)]
    return NameParts(prefix, remainder)
