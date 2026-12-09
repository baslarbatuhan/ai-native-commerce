"""Downloads into the cache: https only, streamed to ``<name>.part``, SHA-256 checked, renamed.

A file that already exists and matches its pinned SHA-256 is never downloaded again. A mismatch
deletes the ``.part`` file and fails. The opener is injectable so tests never touch the network.
"""

from __future__ import annotations

import hashlib
import os
import urllib.request
from collections.abc import Callable, Iterable
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self
from urllib.parse import urlsplit

from anc_data.config import SourceFile

USER_AGENT = "anc-data-fetch/1.0"
CHUNK = 1024 * 1024
TIMEOUT_SECONDS = 60


class FetchError(RuntimeError):
    """A download failed or did not match its pinned SHA-256."""


class _Response(Protocol):
    def read(self, size: int = -1, /) -> bytes: ...
    def __enter__(self) -> Self: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
        /,
    ) -> bool | None: ...


Opener = Callable[[urllib.request.Request], _Response]


def _default_opener(request: urllib.request.Request) -> _Response:
    # The scheme is checked to be https in fetch_file before any request is built.
    return urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS)  # noqa: S310 - https enforced by the caller


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_file(
    source: SourceFile, dest_dir: Path, opener: Opener = _default_opener
) -> tuple[Path, bool]:
    """Ensure ``dest_dir/<name>`` exists with the pinned SHA-256. Returns (path, downloaded)."""
    if urlsplit(source.url).scheme != "https":
        raise FetchError(f"{source.name}: refusing non-https URL {source.url!r}")
    dest = dest_dir / source.name
    if dest.exists() and sha256_file(dest) == source.sha256:
        return dest, False
    dest_dir.mkdir(parents=True, exist_ok=True)
    part = dest.with_name(dest.name + ".part")
    request = urllib.request.Request(source.url, headers={"User-Agent": USER_AGENT})  # noqa: S310 - https checked
    digest = hashlib.sha256()
    try:
        with opener(request) as response, part.open("wb") as handle:
            while chunk := response.read(CHUNK):
                handle.write(chunk)
                digest.update(chunk)
    except OSError as exc:
        part.unlink(missing_ok=True)
        raise FetchError(f"{source.name}: download failed ({exc})") from exc
    except BaseException:
        # Any other failure (a bug, KeyboardInterrupt) must not leave a partial file behind either.
        part.unlink(missing_ok=True)
        raise
    actual = digest.hexdigest()
    if actual != source.sha256:
        part.unlink(missing_ok=True)
        raise FetchError(
            f"{source.name}: SHA-256 mismatch (expected {source.sha256}, got {actual})"
        )
    os.replace(part, dest)
    return dest, True


def verify(sources: Iterable[SourceFile], dest_dir: Path) -> list[str]:
    """Problems with cached files (missing or wrong SHA-256); empty when all are verified."""
    problems = []
    for source in sources:
        path = dest_dir / source.name
        if not path.exists():
            problems.append(f"{source.name}: missing (run `python -m anc_data fetch`)")
        elif sha256_file(path) != source.sha256:
            problems.append(
                f"{source.name}: SHA-256 mismatch (delete it and run `python -m anc_data fetch`)"
            )
    return problems
