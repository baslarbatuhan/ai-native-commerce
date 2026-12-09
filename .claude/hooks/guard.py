"""PreToolUse guard for ai-native-commerce.

- Denies edits to secrets and Terraform state.
- Asks for approval before Terraform apply/destroy, mutating AWS CLI calls, and kubectl/helm
  against any context that is not a local kind cluster.
- Denies force-pushes to main.

Reads the hook payload (JSON) from stdin and answers with a JSON permission decision on stdout.
Any unexpected error results in no decision (the normal permission flow applies).
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
from pathlib import PurePath

EDIT_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}
SHELL_TOOLS = {"Bash", "PowerShell"}


def decide(decision: str, reason: str) -> None:
    print(
        json.dumps(
            {
                "hookSpecificOutput": {
                    "hookEventName": "PreToolUse",
                    "permissionDecision": decision,
                    "permissionDecisionReason": reason,
                }
            }
        )
    )
    sys.exit(0)


def is_protected_path(raw: str) -> str | None:
    path = PurePath(raw.replace("\\", "/"))
    name = path.name.lower()
    parts = {p.lower() for p in path.parts}
    if name == ".env" or (name.startswith(".env.") and name != ".env.example"):
        return "environment files hold secrets; edit .env.example instead"
    if "secrets" in parts:
        return "files under secrets/ must not be edited by agents"
    if ".tfstate" in name:
        return "Terraform state must never be edited by hand"
    if name.endswith((".pem", ".key", ".p12")):
        return "private keys/certificates must not be edited by agents"
    return None


def current_kube_context() -> str | None:
    if not shutil.which("kubectl"):
        return None
    try:
        out = subprocess.run(
            ["kubectl", "config", "current-context"],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout.strip() or None


def check_command(cmd: str) -> None:
    if re.search(r"\bterraform\b[^\n;|&]*\b(apply|destroy)\b", cmd):
        decide(
            "ask",
            "terraform apply/destroy changes real (billable) infrastructure; "
            "owner approval required",
        )

    aws = re.search(r"\baws\s+[a-z0-9-]+\s+([a-z0-9-]+)", cmd)
    if aws and not aws.group(1).startswith(("describe", "list", "get", "help")):
        decide("ask", f"mutating AWS CLI call ('{aws.group(1)}'); owner approval required")

    if (
        re.search(r"\bgit\s+push\b", cmd)
        and re.search(r"(--force\b|--force-with-lease\b|\s-f\b)", cmd)
        and re.search(r"\bmain\b", cmd)
    ):
        decide("deny", "force-pushing to main is not allowed")

    if re.search(r"\b(kubectl|helm)\b", cmd):
        explicit = re.search(r"--(?:kube-)?context[= ](\S+)", cmd)
        context = explicit.group(1) if explicit else current_kube_context()
        if context and not context.startswith("kind-"):
            decide(
                "ask",
                f"kubectl/helm would target non-local context '{context}'; owner approval required",
            )


def main() -> None:
    try:
        payload = json.load(sys.stdin)
    except (json.JSONDecodeError, ValueError):
        return
    tool = payload.get("tool_name", "")
    tool_input = payload.get("tool_input") or {}

    if tool in EDIT_TOOLS:
        target = tool_input.get("file_path") or tool_input.get("notebook_path") or ""
        reason = is_protected_path(target) if target else None
        if reason:
            decide("deny", f"{target}: {reason}")
    elif tool in SHELL_TOOLS:
        check_command(tool_input.get("command", ""))


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:  # noqa: BLE001 - never break the session because of the guard itself
        sys.exit(0)
