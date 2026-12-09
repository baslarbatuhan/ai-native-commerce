"""Socket-level network guard shared by conftest.py and the subprocess sitecustomize.py.

Patching ``socket.socket.connect``, ``socket.create_connection`` and ``socket.getaddrinfo`` (DNS)
blocks every library (urllib, http.client, third-party clients) at the lowest level, so no test can
reach the network whatever it imports.
"""

from __future__ import annotations

import socket

GUARD_MESSAGE = "network access blocked by the anc_data test guard"


class NetworkBlockedError(OSError):
    """Raised by the guard instead of opening a connection."""


def _blocked(*_args: object, **_kwargs: object) -> None:
    raise NetworkBlockedError(GUARD_MESSAGE)


def install() -> None:
    socket.socket.connect = _blocked  # type: ignore[method-assign]
    socket.socket.connect_ex = _blocked  # type: ignore[method-assign]
    socket.create_connection = _blocked  # type: ignore[assignment]
    socket.getaddrinfo = _blocked  # type: ignore[assignment]


# Source of the sitecustomize.py that subprocess tests put on PYTHONPATH. Kept self-contained (no
# import of
# this module), because the subprocess's sys.path does not contain the tests directory.
SITECUSTOMIZE_SOURCE = f"""\
import socket

def _blocked(*_args, **_kwargs):
    raise OSError({GUARD_MESSAGE!r})

socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked
socket.getaddrinfo = _blocked
"""
