"""The translator seam between the pipeline and MT.

``build --translator fake`` uses ``FakeTranslator`` so the whole pipeline runs (and is tested)
without a model. The real OPUS-MT/CTranslate2 translator (with cache, QA and retry) is added in 1.2
T4 under ``anc_data.mt`` and implements the same protocol. Fake output must never be committed as
the seed (``cli`` refuses to write it to ``data/seed``).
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
