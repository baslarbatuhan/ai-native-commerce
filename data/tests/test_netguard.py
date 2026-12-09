from __future__ import annotations

import socket
import urllib.request

import netguard
import pytest


def test_create_connection_is_blocked() -> None:
    with pytest.raises(OSError, match=netguard.GUARD_MESSAGE):
        socket.create_connection(("127.0.0.1", 9), timeout=0.1)


def test_raw_socket_connect_is_blocked() -> None:
    with (
        socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s,
        pytest.raises(OSError, match=netguard.GUARD_MESSAGE),
    ):
        s.connect(("127.0.0.1", 9))


def test_urllib_is_blocked() -> None:
    # urllib wraps socket errors in URLError (an OSError); the guard's message is its reason.
    with pytest.raises(OSError, match=netguard.GUARD_MESSAGE):
        urllib.request.urlopen("https://example.invalid/", timeout=0.1)
