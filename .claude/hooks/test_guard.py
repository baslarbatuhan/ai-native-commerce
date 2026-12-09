"""Regression tests for guard.py. Run with `task test` (or `python .claude/hooks/test_guard.py`)."""

import json
import subprocess
import sys
from pathlib import Path

GUARD = Path(__file__).with_name("guard.py")

CASES = [
    ("Write", {"file_path": r"C:\repo\.env"}, "deny"),
    ("Write", {"file_path": r"C:\repo\services\ai\.env.local"}, "deny"),
    ("Write", {"file_path": r"C:\repo\.env.example"}, None),
    ("Edit", {"file_path": "infra/terraform/terraform.tfstate"}, "deny"),
    ("Edit", {"file_path": "deploy/secrets/db.yaml"}, "deny"),
    ("Edit", {"file_path": "certs/server.key"}, "deny"),
    ("Edit", {"file_path": "services/commerce/src/Main.java"}, None),
    (
        "Bash",
        {"command": "terraform -chdir=infra/terraform apply -auto-approve"},
        "ask",
    ),
    ("Bash", {"command": "terraform destroy"}, "ask"),
    ("Bash", {"command": "terraform plan"}, None),
    ("Bash", {"command": "aws s3 rm s3://bucket --recursive"}, "ask"),
    ("Bash", {"command": "aws ec2 describe-instances"}, None),
    ("Bash", {"command": "git push --force origin main"}, "deny"),
    ("Bash", {"command": "git push -u origin feat/1-catalog"}, None),
    ("PowerShell", {"command": "kubectl --context arn:aws:eks:prod get pods"}, "ask"),
    ("PowerShell", {"command": "helm --kube-context=demo upgrade anc ./chart"}, "ask"),
    ("PowerShell", {"command": "kubectl --context kind-anc get pods"}, None),
]


def main() -> int:
    failed = 0
    for tool, tool_input, expected in CASES:
        out = subprocess.run(
            [sys.executable, str(GUARD)],
            input=json.dumps({"tool_name": tool, "tool_input": tool_input}),
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
        got = json.loads(out)["hookSpecificOutput"]["permissionDecision"] if out else None
        if got != expected:
            failed += 1
            print(f"FAIL {tool} {tool_input}: expected {expected}, got {got}")
    print(f"guard: {len(CASES) - failed}/{len(CASES)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
