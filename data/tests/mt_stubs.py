"""Stand-ins for the MT model: an ``Engine`` stub, a ``translate_batch`` stub and a tokenizer stub.

Tests never load CTranslate2 or a model; these have the same shapes as the real objects.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from anc_data.config import Decoding, MtSettings, load_mt
from anc_data.mt.translate import EngineOutput

REAL_MT_YAML = Path(__file__).resolve().parents[1] / "config" / "mt.yaml"


def settings(chunk_size: int | None = None) -> MtSettings:
    real = load_mt(REAL_MT_YAML)
    if chunk_size is None:
        return real
    return MtSettings(
        real.compute_type, real.intra_threads, chunk_size, real.decoding, real.retry, real.qa
    )


Rule = Callable[[str], str]


def turkish(segment: str) -> str:
    """A deterministic, QA-clean "translation": same length class, same digits."""
    return f"tr {segment}"


@dataclass
class StubEngine:
    """``first`` decides first-pass outputs, ``retry`` the outputs under the retry decoding."""

    settings: MtSettings
    first: Rule = turkish
    retry: Rule = turkish
    calls: list[tuple[list[str], Decoding]] = field(default_factory=list)

    @property
    def name(self) -> str:
        return "stub"

    def translate(self, segments: Sequence[str], decoding: Decoding) -> list[EngineOutput]:
        self.calls.append((list(segments), decoding))
        rule = self.retry if decoding == self.settings.retry else self.first
        outputs = [rule(s) for s in segments]
        return [
            EngineOutput(o, len(s.split()), len(o.split()))
            for s, o in zip(segments, outputs, strict=True)
        ]

    @property
    def translated(self) -> list[str]:
        return [s for segments, _ in self.calls for s in segments]


def never_called(*_args: Any, **_kwargs: Any) -> Any:
    raise AssertionError("the engine must not be loaded (everything should be cached)")


class SpaceTokenizer:
    """SentencePiece-shaped: ``▁word`` pieces; ``°`` is out of vocabulary (its own piece)."""

    UNKNOWN = frozenset({"°"})

    def encode(self, text: str) -> list[str]:
        pieces: list[str] = []
        for word in text.split():
            head, sep, tail = word.partition("°")
            if sep:
                pieces += ["▁" + head if head else "▁", "°", *([tail] if tail else [])]
            else:
                pieces.append("▁" + word)
        return pieces

    def is_unknown(self, piece: str) -> bool:
        return piece in self.UNKNOWN


@dataclass
class _Result:
    hypotheses: list[list[str]]


def copy_like_the_model(pieces: list[str]) -> list[str]:
    """An "identity" model: known pieces are copied, out-of-vocabulary ones come back as ``<unk>``,
    exactly what the real model does with a piece missing from its vocabulary."""
    return ["<unk>" if p in SpaceTokenizer.UNKNOWN else p for p in pieces]


@dataclass
class StubBatchTranslator:
    """``ctranslate2.Translator.translate_batch`` shape; ``rule`` maps source pieces to target."""

    rule: Callable[[list[str]], list[str]] = copy_like_the_model
    batches: list[list[list[str]]] = field(default_factory=list)
    options: list[dict[str, Any]] = field(default_factory=list)

    def translate_batch(self, source: list[list[str]], **options: Any) -> list[_Result]:
        self.batches.append(source)
        self.options.append(options)
        return [_Result([self.rule(list(tokens))]) for tokens in source]
