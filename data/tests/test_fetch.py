from __future__ import annotations

import hashlib
import io
import urllib.request
from pathlib import Path

import pytest

from anc_data import fetch
from anc_data.config import SourceFile

PAYLOAD = b"listing bytes\n" * 1000
SHA = hashlib.sha256(PAYLOAD).hexdigest()


class FakeResponse(io.BytesIO):
    def __enter__(self) -> FakeResponse:
        return self


def opener_for(payload: bytes, calls: list[urllib.request.Request]) -> fetch.Opener:
    def opener(request: urllib.request.Request) -> FakeResponse:
        calls.append(request)
        return FakeResponse(payload)

    return opener


def never_called(request: urllib.request.Request) -> FakeResponse:
    raise AssertionError(f"opener must not be called (requested {request.full_url})")


def source(sha: str = SHA, url: str = "https://example.org/listings_0.json.gz") -> SourceFile:
    return SourceFile("listings_0.json.gz", url, sha)


def test_download_verifies_and_renames_atomically(tmp_path: Path) -> None:
    calls: list[urllib.request.Request] = []
    path, downloaded = fetch.fetch_file(source(), tmp_path, opener_for(PAYLOAD, calls))
    assert downloaded
    assert path.read_bytes() == PAYLOAD
    assert not (tmp_path / "listings_0.json.gz.part").exists()
    assert len(calls) == 1
    assert calls[0].get_header("User-agent") == fetch.USER_AGENT


def test_sha256_mismatch_deletes_the_part_file_and_fails(tmp_path: Path) -> None:
    with pytest.raises(fetch.FetchError, match="SHA-256 mismatch"):
        fetch.fetch_file(source(sha="0" * 64), tmp_path, opener_for(PAYLOAD, []))
    assert list(tmp_path.iterdir()) == []


def test_existing_verified_file_is_not_downloaded_again(tmp_path: Path) -> None:
    (tmp_path / "listings_0.json.gz").write_bytes(PAYLOAD)
    path, downloaded = fetch.fetch_file(source(), tmp_path, never_called)
    assert not downloaded
    assert path.read_bytes() == PAYLOAD


def test_existing_corrupt_file_is_replaced(tmp_path: Path) -> None:
    (tmp_path / "listings_0.json.gz").write_bytes(b"truncated")
    calls: list[urllib.request.Request] = []
    _, downloaded = fetch.fetch_file(source(), tmp_path, opener_for(PAYLOAD, calls))
    assert downloaded
    assert (tmp_path / "listings_0.json.gz").read_bytes() == PAYLOAD


@pytest.mark.parametrize(
    "url", ["http://example.org/x.gz", "ftp://example.org/x.gz", "file:///etc/passwd"]
)
def test_non_https_url_is_refused(tmp_path: Path, url: str) -> None:
    with pytest.raises(fetch.FetchError, match="non-https"):
        fetch.fetch_file(source(url=url), tmp_path, never_called)


def test_failed_download_leaves_no_part_file(tmp_path: Path) -> None:
    def failing(request: urllib.request.Request) -> FakeResponse:
        raise OSError("connection reset")

    with pytest.raises(fetch.FetchError, match="download failed"):
        fetch.fetch_file(source(), tmp_path, failing)
    assert list(tmp_path.iterdir()) == []


def test_verify_reports_missing_and_mismatched(tmp_path: Path) -> None:
    good = SourceFile("good.gz", "https://example.org/good.gz", SHA)
    bad = SourceFile("bad.gz", "https://example.org/bad.gz", SHA)
    missing = SourceFile("missing.gz", "https://example.org/missing.gz", SHA)
    (tmp_path / "good.gz").write_bytes(PAYLOAD)
    (tmp_path / "bad.gz").write_bytes(b"other")
    problems = fetch.verify([good, bad, missing], tmp_path)
    assert problems == [
        "bad.gz: SHA-256 mismatch (delete it and run `python -m anc_data fetch`)",
        "missing.gz: missing (run `python -m anc_data fetch`)",
    ]
