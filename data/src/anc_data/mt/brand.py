"""Brand prefix detach/re-attach for product names (plan 1.2, "Machine translation").

Brands are never translated (ADR-0005), but MT happily translates a brand that is an English word
("Rivet" -> "Perçin"). When the cleaned name starts with the brand (compared casefolded, ending at a
word boundary), only the rest of the name is translated and the brand prefix is put back verbatim,
with the original separator (``"find. "``, ``"Rivet - "``).
"""

from __future__ import annotations

from dataclasses import dataclass

# Characters between the brand and the rest of the name that belong to the prefix.
_SEPARATORS = " -–—:|,/"


@dataclass(frozen=True)
class NameParts:
    """``prefix + remainder == name``; ``remainder`` is the only part that is translated."""

    prefix: str
    remainder: str

    def join(self, translated_remainder: str) -> str:
        return self.prefix + translated_remainder


def split_name(name: str, brand: str | None) -> NameParts:
    """Detach a leading brand; names without one (or that are only the brand) stay whole.

    A brand-only name has nothing to translate, so its remainder is empty and the caller keeps the
    name as it is.
    """
    if not brand:
        return NameParts("", name)
    head = name[: len(brand)]
    if head.casefold() != brand.casefold():
        return NameParts("", name)
    rest = name[len(brand) :]
    if rest and (rest[0].isalnum() or rest[0] == "_"):
        return NameParts("", name)  # "Rivets ..." does not start with the brand "Rivet"
    remainder = rest.lstrip(_SEPARATORS)
    prefix = name[: len(name) - len(remainder)]
    return NameParts(prefix, remainder)
