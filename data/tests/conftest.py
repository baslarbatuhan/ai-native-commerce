"""Shared test setup. Tests never touch the network or the MT model.

The socket guard is installed at import time, before any test module (or a library it imports) can
open a connection. ``test_netguard.py`` proves it is active, in-process and in subprocesses.
"""

from __future__ import annotations

import netguard

netguard.install()
