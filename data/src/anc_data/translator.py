"""The translator seam between the pipeline and MT.

``Translator`` is a plain translator: one output string per segment. ``build --translator fake``
uses ``FakeTranslator`` so the whole pipeline runs (and is tested) without a model; it is wrapped
in ``mt.translate.RawEngine`` / ``mt.translate.fake_translator`` so fake output goes through the
same QA, retry and fallback path as the real OPUS-MT/CTranslate2 engine (``mt.ct2_adapter``),
which implements ``mt.translate.Engine`` instead. Fake output must never be committed as the seed
(``cli`` refuses to write it to ``data/seed`` and ``data/eval/mt``).
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

FAKE_PREFIX = "[TR] "


class Translator(Protocol):
    """Translates English segments to Turkish, one output per input, in input order."""

    @property
    def name(self) -> str: ...

    def translate(self, segments: Sequence[str]) -> list[str]: ...


class FakeTranslator:
    """Deterministic stand-in: prefixes every segment with ``[TR] ``."""

    @property
    def name(self) -> str:
        return "fake"

    def translate(self, segments: Sequence[str]) -> list[str]:
        return [FAKE_PREFIX + s for s in segments]
