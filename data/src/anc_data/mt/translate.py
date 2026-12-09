"""The segment translator used by ``build`` and ``eval``: cache, QA, one retry, English fallback.

Per unique segment (plan 1.2, "Machine translation"):

1. a cache hit returns the stored post-retry result (the engine is never loaded on a warm cache);
2. otherwise the engine translates it with ``decoding``; the output goes through the full
   ``clean.clean_text`` (NFC, control/zero-width removal, whitespace; never a case change);
3. a segment with QA flags (``qa.flags``) is translated once more with ``retry``;
4. outcome: ``ok`` (no flags), ``retried`` (the retry is clean), ``flagged`` (flags remain: the
   retry's output, or the first one if the retry came back empty), ``fallback_en`` (nothing was
   left either time: the English text, so highlight lists keep their length);
5. the result is cached (chunk by chunk, so an interrupted run resumes).

The engine is anything with the ``Engine`` shape: ``ct2_adapter.Ct2Engine`` for OPUS-MT, or
``RawEngine`` around a plain ``translator.Translator`` (``--translator fake``).
"""

from __future__ import annotations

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
# outcome resolution, source normalization, detokenization), so old cache entries miss.
PIPELINE_VERSION = "anc-mt-v1"

OK = "ok"
RETRIED = "retried"
FLAGGED = "flagged"
FALLBACK_EN = "fallback_en"
OUTCOMES = (OK, RETRIED, FLAGGED, FALLBACK_EN)

Translated = Entry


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
    """Facts of one run (``run-stats.json``), never part of the manifest."""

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


def resolve(
    source: str,
    first: str | None,
    first_flags: tuple[str, ...],
    retry: str | None,
    retry_flags: tuple[str, ...],
) -> Translated:
    """The outcome rules (module docstring, step 4). ``first``/``retry`` are cleaned outputs."""
    if not first_flags and first is not None:
        return Translated(first, OK, ())
    if retry is not None and not retry_flags:
        return Translated(retry, RETRIED, first_flags)
    if retry is not None:
        return Translated(retry, FLAGGED, first_flags)
    if first is not None:
        return Translated(first, FLAGGED, first_flags)
    return Translated(source, FALLBACK_EN, first_flags)


class QaTranslator:
    def __init__(
        self,
        engine_factory: Callable[[], Engine],
        settings: MtSettings,
        *,
        fingerprint: str,
        description: Mapping[str, Any],
        cache: TranslationCache | None = None,
        log: Callable[[str], None] | None = None,
    ) -> None:
        self._engine_factory = engine_factory
        self._engine: Engine | None = None
        self._settings = settings
        self._fingerprint = fingerprint
        self._description = dict(description)
        self._cache = cache
        self._log = log
        self._memo: dict[str, Translated] = {}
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
        unique = sorted(set(segments) - self._memo.keys())
        self._stats.requested += len(set(segments))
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
        results = [self._memo[s] for s in segments]
        self._stats.outcomes.update(self._memo[s].outcome for s in set(segments))
        return results

    def _translate_chunk(self, chunk: Sequence[str]) -> dict[str, Translated]:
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
        done: dict[str, Translated] = {}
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
