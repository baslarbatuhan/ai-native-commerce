"""The segment translator used by ``build`` and ``eval``: cache, QA, one retry, English fallback,
then deterministic post-cache corrections.

Per unique segment (plan 1.2, "Machine translation"):

1. the MT input is ``mt_source(segment)`` (``35 by 35 cm`` -> ``35 x 35 cm``); it is also the cache
   key, so a change of this rule only re-translates the segments it rewrites;
2. a cache hit returns the stored post-retry result (the engine is never loaded on a warm cache);
3. otherwise the engine translates it with ``decoding``; the output goes through the full
   ``clean.clean_text`` (NFC, control/zero-width removal, whitespace; never a case change);
4. a segment with QA flags (``qa.flags``) is translated once more with ``retry``;
5. stored outcome: ``ok`` (no flags), ``retried`` (the retry is clean), ``flagged`` (flags remain:
   the retry's output, or the first one if the retry came back empty), ``fallback_en`` (nothing was
   left either time); the result is cached chunk by chunk, so an interrupted run resumes;
6. ``finalize`` (after the cache, on every read, so the cache never changes): Turkish ``%`` and
   inch-mark spacing (``postprocess_tr``); a ``flagged`` result whose digit runs still differ from
   the source becomes ``fallback_en`` (a wrong number is worse than English text); an output that
   lost an out-of-vocabulary symbol (``unk_mismatch``) is counted as ``flagged``. A
   ``fallback_en`` result is always the original English segment, so highlight lists keep their
   length.

The engine is anything with the ``Engine`` shape: ``ct2_adapter.Ct2Engine`` for OPUS-MT, or
``RawEngine`` around a plain ``translator.Translator`` (``--translator fake``).
"""

from __future__ import annotations

import re
import time
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any, Protocol

from anc_data.clean import clean_text
from anc_data.config import Decoding, MtSettings
from anc_data.mt import qa
from anc_data.mt.cache import Entry, TranslationCache
from anc_data.translator import Translator

# Part of the cache fingerprint: bump it when code that shapes a cached result changes (QA rules,
# outcome resolution, source normalization, detokenization, output cleaning), so old cache entries
# miss. Rules applied after the cache (``finalize``) and ``mt_source`` (which changes the cache key
# itself) need no bump.
PIPELINE_VERSION = "anc-mt-v1"

OK = "ok"
RETRIED = "retried"
FLAGGED = "flagged"
FALLBACK_EN = "fallback_en"
OUTCOMES = (OK, RETRIED, FLAGGED, FALLBACK_EN)

# Post-cache corrections and checks (``Translated.checks``; counted in the manifest).
BY_TO_X = "by_to_x"
PERCENT_SPACING = "percent_spacing"
INCH_MARKS = "inch_marks"
DIGITS_FALLBACK = "digits_fallback"
UNK_MISMATCH = qa.UNK_MISMATCH
CHECKS = (BY_TO_X, PERCENT_SPACING, INCH_MARKS, DIGITS_FALLBACK, UNK_MISMATCH)


@dataclass(frozen=True)
class Translated:
    """A segment's final Turkish text, its outcome, the first-pass QA flags (from the cache) and
    the post-cache corrections and checks that applied to it."""

    tr: str
    outcome: str
    flags: tuple[str, ...]
    checks: tuple[str, ...] = ()


@dataclass(frozen=True)
class EngineOutput:
    text: str
    source_tokens: int
    target_tokens: int


class Engine(Protocol):
    @property
    def name(self) -> str: ...

    def translate(self, segments: Sequence[str], decoding: Decoding) -> list[EngineOutput]: ...


class RawEngine:
    """A plain ``Translator`` (one string per segment) as an ``Engine``; decoding is ignored."""

    def __init__(self, raw: Translator) -> None:
        self._raw = raw

    @property
    def name(self) -> str:
        return self._raw.name

    def translate(self, segments: Sequence[str], decoding: Decoding) -> list[EngineOutput]:
        outputs = self._raw.translate(segments)
        if len(outputs) != len(segments):
            raise RuntimeError(
                f"translator {self._raw.name} returned {len(outputs)} outputs "
                f"for {len(segments)} inputs"
            )
        return [
            EngineOutput(out, len(src.split()), len(out.split()))
            for src, out in zip(segments, outputs, strict=True)
        ]


@dataclass
class RunStats:
    """Facts of one run (``run-stats.json``), never part of the manifest. ``requested`` and
    ``outcomes`` count unique segments over all ``translate`` calls."""

    requested: int = 0
    hits: int = 0
    misses: int = 0
    retries: int = 0
    source_tokens: int = 0
    target_tokens: int = 0
    translate_seconds: float = 0.0
    outcomes: Counter[str] = field(default_factory=Counter)


class SegmentTranslator(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def stats(self) -> RunStats: ...

    def describe(self) -> dict[str, Any]: ...

    def translate(self, segments: Sequence[str]) -> list[Translated]: ...


# --- MT input rule (changes the cache key) --------------------------------------------------------

_BY = re.compile(r"(\d+(?:\.\d+)?) by (\d+(?:\.\d+)?)")


def mt_source(segment: str) -> str:
    """The MT input: ``<number> by <number>`` -> ``<number> x <number>``, repeated for chains
    (``35 by 35 by 35 cm`` -> ``35 x 35 x 35 cm``; the model dropped the ``by``: ``3535 cm``).
    The English catalog text is not changed."""
    text = segment
    while True:
        rewritten = _BY.sub(r"\1 x \2", text)
        if rewritten == text:
            return text
        text = rewritten


# --- post-cache rules -----------------------------------------------------------------------------

# Turkish writes the percent sign before the number: "% 100" -> "%100", "dayanıklı% 100" ->
# "dayanıklı %100". An opening bracket or quote before "%" keeps no space: "(% 100" -> "(%100".
_PERCENT_GLUED = re.compile(r"([^\s(\[{\"'])% (\d)")
_PERCENT_SPACE = re.compile(r"% (\d)")
_SOURCE_INCH = re.compile(r"\d\"")
_INCH_SPACE = re.compile(r"(\d) \"")
_INCH_X = re.compile(r"(\d)\"x(?=[\s\d])")


def postprocess_tr(source: str, tr: str) -> tuple[str, tuple[str, ...]]:
    """Deterministic Turkish-side fixes; returns the text and the rules that changed it.

    - percent: ``(\\S)% (\\d)`` -> ``\\1 %\\2``, then ``% (\\d)`` -> ``%\\1``;
    - inch marks, only when the source has a digit directly followed by ``"``: a ``"`` the model
      detached from its number is reattached (``82 "W`` -> ``82"W``, ``Kolye, 18 "`` ->
      ``Kolye, 18"``) and ``"x`` gets its space back (``20 "x 30"`` -> ``20" x 30"``).
    """
    applied: list[str] = []
    text = _PERCENT_SPACE.sub(r"%\1", _PERCENT_GLUED.sub(r"\1 %\2", tr))
    if text != tr:
        applied.append(PERCENT_SPACING)
    if _SOURCE_INCH.search(source):
        fixed = _INCH_X.sub(r'\1" x', _INCH_SPACE.sub(r'\1"', text))
        if fixed != text:
            applied.append(INCH_MARKS)
            text = fixed
    return text, tuple(applied)


def finalize(
    segment: str,
    entry: Entry,
    unknowns: Sequence[str] = (),
) -> Translated:
    """The cached result as it enters the seed (module docstring, step 6). ``unknowns`` are the
    out-of-vocabulary pieces of the MT input (empty for the fake translator)."""
    source = mt_source(segment)
    checks: list[str] = [BY_TO_X] if source != segment else []
    if entry.outcome == FALLBACK_EN:
        return Translated(segment, FALLBACK_EN, entry.flags, tuple(checks))
    text, rules = postprocess_tr(source, entry.tr)
    checks += rules
    if entry.outcome == FLAGGED and qa.digits_differ(source, text):
        return Translated(segment, FALLBACK_EN, entry.flags, (*checks, DIGITS_FALLBACK))
    outcome = entry.outcome
    if qa.unknown_mismatch(text, unknowns):
        checks.append(UNK_MISMATCH)
        if outcome in (OK, RETRIED):
            outcome = FLAGGED
    return Translated(text, outcome, entry.flags, tuple(checks))


def resolve(
    source: str,
    first: str | None,
    first_flags: tuple[str, ...],
    retry: str | None,
    retry_flags: tuple[str, ...],
) -> Entry:
    """The stored outcome (module docstring, step 5). ``first``/``retry`` are cleaned outputs."""
    if not first_flags and first is not None:
        return Entry(first, OK, ())
    if retry is not None and not retry_flags:
        return Entry(retry, RETRIED, first_flags)
    if retry is not None:
        return Entry(retry, FLAGGED, first_flags)
    if first is not None:
        return Entry(first, FLAGGED, first_flags)
    return Entry(source, FALLBACK_EN, first_flags)


class QaTranslator:
    def __init__(
        self,
        engine_factory: Callable[[], Engine],
        settings: MtSettings,
        *,
        fingerprint: str,
        description: Mapping[str, Any],
        cache: TranslationCache | None = None,
        unknown_pieces: Callable[[str], Sequence[str]] | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._engine_factory = engine_factory
        self._engine: Engine | None = None
        self._settings = settings
        self._fingerprint = fingerprint
        self._description = dict(description)
        self._cache = cache
        self._unknown_pieces = unknown_pieces
        self._log = log
        self._memo: dict[str, Entry] = {}  # MT input -> stored (post-retry) result
        self._final: dict[str, Translated] = {}  # segment -> finalized result
        self._stats = RunStats()

    @property
    def name(self) -> str:
        return str(self._description.get("kind", "mt"))

    @property
    def stats(self) -> RunStats:
        return self._stats

    @property
    def fingerprint(self) -> str:
        return self._fingerprint

    def describe(self) -> dict[str, Any]:
        return dict(self._description)

    def _engine_instance(self) -> Engine:
        if self._engine is None:
            self._engine = self._engine_factory()
        return self._engine

    def translate(self, segments: Sequence[str]) -> list[Translated]:
        new_segments = sorted(set(segments) - self._final.keys())
        keys = {s: mt_source(s) for s in new_segments}
        unique = sorted(set(keys.values()) - self._memo.keys())
        if self._cache is not None and unique:
            cached = self._cache.get_many(self._fingerprint, unique)
            self._memo.update(cached)
            self._stats.hits += len(cached)
        misses = sorted((s for s in unique if s not in self._memo), key=lambda s: (len(s), s))
        self._stats.misses += len(misses)
        size = self._settings.chunk_size
        for start in range(0, len(misses), size):
            chunk = misses[start : start + size]
            started = time.perf_counter()
            done = self._translate_chunk(chunk)
            self._stats.translate_seconds += time.perf_counter() - started
            if self._cache is not None:
                self._cache.put_many(self._fingerprint, done)
            self._memo.update(done)
            if self._log is not None:
                self._log(
                    f"translated {min(start + size, len(misses))}/{len(misses)} segments "
                    f"({self._stats.retries} retried so far)"
                )
        for segment in new_segments:
            key = keys[segment]
            unknowns = self._unknown_pieces(key) if self._unknown_pieces is not None else ()
            self._final[segment] = finalize(segment, self._memo[key], unknowns)
        self._stats.requested = len(self._final)
        self._stats.outcomes = Counter(t.outcome for t in self._final.values())
        return [self._final[s] for s in segments]

    def _translate_chunk(self, chunk: Sequence[str]) -> dict[str, Entry]:
        engine = self._engine_instance()
        qa_settings = self._settings.qa
        first = engine.translate(chunk, self._settings.decoding)
        if len(first) != len(chunk):
            raise RuntimeError(f"engine returned {len(first)} outputs for {len(chunk)} inputs")
        self._count_tokens(first)
        first_text = [clean_text(o.text) for o in first]
        first_flags = [qa.flags(s, t, qa_settings) for s, t in zip(chunk, first_text, strict=True)]
        flagged = [i for i, f in enumerate(first_flags) if f]
        retry_text: dict[int, str | None] = {}
        if flagged:
            self._stats.retries += len(flagged)
            second = engine.translate([chunk[i] for i in flagged], self._settings.retry)
            if len(second) != len(flagged):
                raise RuntimeError(
                    f"engine returned {len(second)} outputs for {len(flagged)} inputs"
                )
            self._count_tokens(second)
            retry_text = {i: clean_text(o.text) for i, o in zip(flagged, second, strict=True)}
        done: dict[str, Entry] = {}
        for i, source in enumerate(chunk):
            retry = retry_text.get(i)
            retry_flags = qa.flags(source, retry, qa_settings) if i in retry_text else ()
            done[source] = resolve(source, first_text[i], first_flags[i], retry, retry_flags)
        return done

    def _count_tokens(self, outputs: Sequence[EngineOutput]) -> None:
        self._stats.source_tokens += sum(o.source_tokens for o in outputs)
        self._stats.target_tokens += sum(o.target_tokens for o in outputs)


def fake_translator(raw: Translator, settings: MtSettings) -> QaTranslator:
    """``--translator fake``: the same QA path around a plain translator, without a cache."""
    return QaTranslator(
        lambda: RawEngine(raw),
        settings,
        fingerprint=f"fake:{raw.name}",
        description={"kind": raw.name},
    )
