"""PostToolUse formatter for ai-native-commerce.

Formats the file an agent just edited, when the matching formatter is available:
- Python      -> ruff format (pinned via mise)
- Storefront  -> prettier from apps/storefront/node_modules
Java is formatted by Spotless during `mvnw verify` / pre-commit instead (too slow per edit).

Never fails the tool call: any problem is silently ignored.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

WEB_EXTS = {
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".css",
    ".json",
    ".md",
    ".mdx",
}


def run(cmd: list[str], cwd: Path | None = None) -> None:
    try:
        subprocess.run(cmd, cwd=cwd, capture_output=True, timeout=30, check=False)
    except (OSError, subprocess.SubprocessError):
        pass


def main() -> None:
    payload = json.load(sys.stdin)
    raw = (payload.get("tool_input") or {}).get("file_path")
    if not raw:
        return
    file = Path(raw)
    if not file.is_file():
        return
    project = Path(payload.get("cwd") or ".").resolve()
    suffix = file.suffix.lower()

    if suffix == ".py":
        ruff = shutil.which("ruff")
        if ruff:
            run([ruff, "format", "--quiet", str(file)])
        return

    storefront = project / "apps" / "storefront"
    if suffix in WEB_EXTS and storefront in file.resolve().parents:
        bin_dir = storefront / "node_modules" / ".bin"
        prettier = bin_dir / ("prettier.cmd" if sys.platform == "win32" else "prettier")
        if prettier.exists():
            run(
                [str(prettier), "--write", "--log-level", "silent", str(file)],
                cwd=storefront,
            )


if __name__ == "__main__":
    try:
        main()
    except Exception:  # noqa: BLE001, S110 - a formatter failure must never fail the tool call
        pass
    sys.exit(0)
