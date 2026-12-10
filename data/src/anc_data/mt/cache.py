"""Translation cache (SQLite): ``(fingerprint, sha256(segment)) -> (tr, outcome, flags)``.

The stored value is the **post-retry** result, so a warm cache reproduces the build without the
model and every manifest count is derived from cached outcomes. The fingerprint
(``model.describe``) covers the model zip, the ``ctranslate2`` and ``sentencepiece`` versions and
every setting that changes the output; a new fingerprint simply misses. Lives in
``$ANC_DATA_CACHE/mt/`` (never committed).
"""

from __future__ import annotations

import hashlib
import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS tm (
    fingerprint TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    tr TEXT NOT NULL,
    outcome TEXT NOT NULL,
    flags TEXT NOT NULL,
    PRIMARY KEY (fingerprint, source_sha256)
)
"""
_LOOKUP_BATCH = 500


@dataclass(frozen=True)
class Entry:
    tr: str
    outcome: str
    flags: tuple[str, ...]  # the first pass's QA flags (empty for an ``ok`` segment)


def segment_key(segment: str) -> str:
    return hashlib.sha256(segment.encode("utf-8")).hexdigest()


class TranslationCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as db, db:
            db.execute(SCHEMA)

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    def get_many(self, fingerprint: str, segments: Sequence[str]) -> dict[str, Entry]:
        keys = {segment_key(s): s for s in segments}
        found: dict[str, Entry] = {}
        ordered = sorted(keys)
        with closing(self._connect()) as db:
            for start in range(0, len(ordered), _LOOKUP_BATCH):
                chunk = ordered[start : start + _LOOKUP_BATCH]
                marks = ",".join("?" * len(chunk))
                rows = db.execute(
                    "SELECT source_sha256, tr, outcome, flags FROM tm "  # noqa: S608 - only "?" marks
                    f"WHERE fingerprint = ? AND source_sha256 IN ({marks})",
                    (fingerprint, *chunk),
                )
                for sha, tr, outcome, flag_text in rows:
                    found[keys[sha]] = Entry(
                        tr, outcome, tuple(flag_text.split(",")) if flag_text else ()
                    )
        return found

    def put_many(self, fingerprint: str, entries: Mapping[str, Entry]) -> None:
        rows: Iterable[tuple[str, str, str, str, str]] = (
            (fingerprint, segment_key(s), e.tr, e.outcome, ",".join(e.flags))
            for s, e in sorted(entries.items())
        )
        with closing(self._connect()) as db, db:
            db.executemany("INSERT OR REPLACE INTO tm VALUES (?, ?, ?, ?, ?)", rows)
