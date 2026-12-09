"""Local EN->TR machine translation (ADR-0009).

OPUS-MT ``opus-mt-tc-big-en-tr`` on CTranslate2 int8:

- ``ct2_adapter``: the only module that imports ``ctranslate2`` (conversion and inference) and
  ``sentencepiece``;
- ``model``: download, extraction and conversion of the OPUS-MT zip (through the adapter);
- ``translate``: the QA + retry + fallback translator with its per-segment cache;
- ``qa``, ``brand``, ``cache``, ``memory``: the pieces it is built from.

Everything except ``ct2_adapter`` works without the model, so the tests never need it.
"""
