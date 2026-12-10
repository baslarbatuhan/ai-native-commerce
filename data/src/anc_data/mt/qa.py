"""QA flags for one MT output (plan 1.2, "Machine translation").

``empty`` applies to every segment: nothing is left after the full ``clean``. For segments of at
least ``min_chars`` characters also:

- ``length_ratio``: TR/EN length outside ``[ratio_min, ratio_max]``;
- ``repetition``: a word n-gram repeated ``repeat_times`` times in the output (a decoding loop),
  unless the source repeats an n-gram as often (a repetitive source is not a loop);
- ``untranslated``: output equal to the input, when the input has ``untranslated_min_words``
  alphabetic words (brand-only or model-number text may legitimately stay as it is);
- ``digits``: the multiset of digit runs differs (``2.5 cm`` -> ``2,5 cm`` keeps ``{2, 5}``).

Comparisons are exact (``Fraction``) and never change the case of Turkish text.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from fractions import Fraction

from anc_data.config import QaSettings

EMPTY = "empty"
LENGTH_RATIO = "length_ratio"
REPETITION = "repetition"
UNTRANSLATED = "untranslated"
DIGITS = "digits"
ALL_FLAGS = (EMPTY, LENGTH_RATIO, REPETITION, UNTRANSLATED, DIGITS)
# Checked after the cache (``translate.finalize``), not a first-pass flag.
UNK_MISMATCH = "unk_mismatch"

_DIGIT_RUN = re.compile(r"[0-9]+")
_ALPHA_WORD = re.compile(r"[^\W\d_]{2,}")


def _max_ngram_repeats(text: str, n: int) -> int:
    words = text.split()
    grams = Counter(tuple(words[i : i + n]) for i in range(len(words) - n + 1))
    return max(grams.values(), default=0)


def flags(source: str, output: str | None, settings: QaSettings) -> tuple[str, ...]:
    """The QA flags of ``output`` (already cleaned; None when nothing was left), in fixed order."""
    if output is None:
        return (EMPTY,)
    if len(source) < settings.min_chars:
        return ()
    found: list[str] = []
    ratio = Fraction(len(output), len(source))
    if not settings.ratio_min <= ratio <= settings.ratio_max:
        found.append(LENGTH_RATIO)
    repeats = _max_ngram_repeats(output, settings.repeat_ngram)
    if repeats >= settings.repeat_times and repeats > _max_ngram_repeats(
        source, settings.repeat_ngram
    ):
        found.append(REPETITION)
    if output == source and len(_ALPHA_WORD.findall(source)) >= settings.untranslated_min_words:
        found.append(UNTRANSLATED)
    if Counter(_DIGIT_RUN.findall(output)) != Counter(_DIGIT_RUN.findall(source)):
        found.append(DIGITS)
    return tuple(found)


def digits_differ(source: str, output: str) -> bool:
    """The multiset of digit runs differs (the ``digits`` rule, at any segment length)."""
    return Counter(_DIGIT_RUN.findall(output)) != Counter(_DIGIT_RUN.findall(source))


def unknown_mismatch(output: str, unknowns: Sequence[str]) -> bool:
    """``unk_mismatch``: the source had out-of-vocabulary pieces (``°``, ``®``) that the engine
    copies back for each ``<unk>`` it emits; a piece occurring fewer times in the output than in
    the source means the model emitted fewer ``<unk>`` and the symbol was lost.

    Pieces containing a letter are ignored: an unknown ``é`` in ``décor`` legitimately disappears
    when the model translates the word (``dekor``).
    """
    symbols = Counter(p for p in unknowns if not any(c.isalpha() for c in p))
    return any(output.count(piece) < n for piece, n in symbols.items())
