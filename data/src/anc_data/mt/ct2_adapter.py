"""The only module that imports ``ctranslate2`` (runtime and ``ctranslate2.converters``) and
``sentencepiece`` (ADR-0009). Both are imported inside the functions that need them, so the rest of
the package (and every test) works without the ``mt`` dependency group or the model.

- ``convert_opus_mt``: the official OPUS-MT Marian zip (extracted) -> CTranslate2, through the
  converter's Python API (``OpusMTConverter(model_dir).convert(output_dir, quantization=...)``).
- ``load_engine``: a ``Ct2Engine`` over ``ctranslate2.Translator`` + the zip's ``source.spm`` /
  ``target.spm``.
- ``Ct2Engine``: normalizes and tokenizes the segments, sorts them by token length into batches of
  ``max_batch_size``, translates, decodes and restores the input order. Its translator and
  tokenizers are injected, so tests use stubs with the ``translate_batch`` shape.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from importlib import metadata
from pathlib import Path
from typing import Any, Protocol

from anc_data.config import Decoding
from anc_data.mt.translate import EngineOutput

ENGINE_NAME = "opus-mt-ct2"
SOURCE_SPM = "source.spm"
TARGET_SPM = "target.spm"

# The source-side normalization of the model's own preprocess.sh (Moses-style punctuation), so the
# model sees the characters it was trained on. Written as escapes (full-width and CJK punctuation).
# One deliberate difference: preprocess.sh maps FULLWIDTH DIGIT ONE to '"' (a typo in the script);
# here it becomes "1" like the other full-width digits.
_PREPROCESS = str.maketrans(
    {
        "\uff0c": ",",  # fullwidth comma
        "\u3001": ",",  # ideographic comma
        "\u201d": '"',
        "\u201c": '"',
        "\u2236": ":",  # ratio
        "\uff1a": ":",
        "\uff1f": "?",
        "\u300a": '"',
        "\u300b": '"',
        "\uff09": ")",
        "\uff01": "!",
        "\uff08": "(",
        "\uff1b": ";",
        "\u300d": '"',
        "\u300c": '"',
        "\uff5e": "~",
        "\u2019": "'",
        "\u2501": "-",
        "\u3008": "<",
        "\u3009": ">",
        "\u3010": "[",
        "\u3011": "]",
        "\uff05": "%",
        **{chr(0xFF10 + d): str(d) for d in range(10)},
    }
)


def normalize_source(text: str) -> str:
    """Port of the model's ``preprocess.sh`` punctuation rules (the text is already cleaned)."""
    text = text.translate(_PREPROCESS).replace("\u2026", "...")
    text = text.replace("\u3002", ". ").replace("\uff0e", ". ")
    return " ".join(text.split())


class Tokenizer(Protocol):
    """Source-side SentencePiece: pieces as strings, and whether a piece is out of vocabulary."""

    def encode(self, text: str) -> list[str]: ...
    def is_unknown(self, piece: str) -> bool: ...


class _Hypotheses(Protocol):
    @property
    def hypotheses(self) -> list[list[str]]: ...


class BatchTranslator(Protocol):
    """The part of ``ctranslate2.Translator`` the engine uses."""

    def translate_batch(self, source: list[list[str]], **options: Any) -> Sequence[_Hypotheses]: ...


class SentencePieceTokenizer:
    def __init__(self, model_file: Path) -> None:
        import sentencepiece

        self._sp = sentencepiece.SentencePieceProcessor(model_file=str(model_file))
        self._unk = int(self._sp.unk_id())

    def encode(self, text: str) -> list[str]:
        return [str(p) for p in self._sp.encode(text, out_type=str)]

    def is_unknown(self, piece: str) -> bool:
        return int(self._sp.piece_to_id(piece)) == self._unk


UNK = "<unk>"
SPACE_MARK = "▁"  # SentencePiece's word-start mark


def detokenize(pieces: Sequence[str], unknowns: Sequence[str]) -> str:
    """Target pieces to text, like the model's ``postprocess.sh`` (join, ``▁`` -> space).

    Out-of-vocabulary source characters (degree, multiplication and registered signs) come back
    as ``<unk>``; the i-th ``<unk>`` of the output is replaced by the i-th unknown source piece
    (order-preserving copy), and any extra ``<unk>`` is dropped. A SentencePiece decode would
    print them as ``⁇``.
    """
    pending = list(unknowns)
    text: list[str] = []
    for piece in pieces:
        if piece == UNK:
            text.append(pending.pop(0) if pending else "")
        else:
            text.append(piece)
    return "".join(text).replace(SPACE_MARK, " ").strip()


class Ct2Engine:
    """Batch translation with length-sorted batches; outputs in input order."""

    def __init__(self, translator: BatchTranslator, source: Tokenizer) -> None:
        self._translator = translator
        self._source = source

    @property
    def name(self) -> str:
        return ENGINE_NAME

    def translate(self, segments: Sequence[str], decoding: Decoding) -> list[EngineOutput]:
        tokens = [self._source.encode(normalize_source(s)) for s in segments]
        unknowns = [[p for p in t if self._source.is_unknown(p)] for t in tokens]
        # Sorted by token length (ties by position), so each batch holds similar lengths.
        order = sorted(range(len(segments)), key=lambda i: (len(tokens[i]), i))
        outputs: dict[int, EngineOutput] = {}
        size = decoding.max_batch_size
        for start in range(0, len(order), size):
            batch = order[start : start + size]
            results = self._translator.translate_batch(
                [tokens[i] for i in batch],
                max_batch_size=size,
                beam_size=decoding.beam_size,
                max_decoding_length=decoding.max_decoding_length,
                repetition_penalty=float(decoding.repetition_penalty),
                no_repeat_ngram_size=decoding.no_repeat_ngram_size,
            )
            if len(results) != len(batch):
                raise RuntimeError(f"translate_batch returned {len(results)} for {len(batch)}")
            for i, result in zip(batch, results, strict=True):
                pieces = list(result.hypotheses[0]) if result.hypotheses else []
                outputs[i] = EngineOutput(
                    detokenize(pieces, unknowns[i]), len(tokens[i]), len(pieces)
                )
        return [outputs[i] for i in range(len(segments))]


def unknown_pieces(tokenizer: Tokenizer) -> Callable[[str], list[str]]:
    """MT input -> its out-of-vocabulary pieces, exactly as ``Ct2Engine`` computes them (for the
    post-cache ``unk_mismatch`` check; needs only the tokenizer, never the model)."""

    def pieces(text: str) -> list[str]:
        return [p for p in tokenizer.encode(normalize_source(text)) if tokenizer.is_unknown(p)]

    return pieces


def load_unknown_pieces(spm_dir: Path) -> Callable[[str], list[str]]:
    """``unknown_pieces`` over the model's ``source.spm``, loaded on first use."""
    loaded: list[Tokenizer] = []

    def pieces(text: str) -> list[str]:
        if not loaded:
            loaded.append(SentencePieceTokenizer(spm_dir / SOURCE_SPM))
        return unknown_pieces(loaded[0])(text)

    return pieces


def load_engine(
    model_dir: Path, spm_dir: Path, *, compute_type: str, intra_threads: int
) -> Ct2Engine:
    """``ctranslate2.Translator`` on CPU (``intra_threads=0`` = CTranslate2's default) and the
    model's ``source.spm``. The output side is detokenized by ``detokenize`` (``target.spm`` is
    kept with the model but not needed)."""
    import ctranslate2

    translator = ctranslate2.Translator(
        str(model_dir), device="cpu", compute_type=compute_type, intra_threads=intra_threads
    )
    return Ct2Engine(translator, SentencePieceTokenizer(spm_dir / SOURCE_SPM))


def convert_opus_mt(model_dir: Path, output_dir: Path, *, quantization: str) -> Path:
    """Convert an extracted OPUS-MT zip (``decoder.yml``, ``.npz``, vocab YAML) to CTranslate2."""
    from ctranslate2.converters import OpusMTConverter

    converter = OpusMTConverter(str(model_dir))
    return Path(converter.convert(str(output_dir), quantization=quantization, force=True))


def versions() -> dict[str, str]:
    """Installed ``ctranslate2`` / ``sentencepiece`` versions, read without importing them."""
    out: dict[str, str] = {}
    for package in ("ctranslate2", "sentencepiece"):
        try:
            out[package] = metadata.version(package)
        except metadata.PackageNotFoundError:
            out[package] = "not-installed"
    return out
