"""Helpers for running the Demo v3 blockchain audit path."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path


APP_DIR = Path(__file__).resolve().parent
NODE_SCRIPT = APP_DIR / "blockchain_audit.js"


def execute_blockchain_audit(payload, run_dir):
    """Execute the embedded Ganache audit trail and return structured results."""

    input_path = run_dir / "blockchain_input.json"
    input_path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")

    command = ["node", str(NODE_SCRIPT), "--input", str(input_path)]
    completed = subprocess.run(
        command,
        cwd=APP_DIR,
        capture_output=True,
        text=True,
        check=False,
    )

    if completed.returncode != 0:
        raise RuntimeError(
            "Blockchain audit helper failed:\n"
            f"stdout:\n{completed.stdout.strip()}\n"
            f"stderr:\n{completed.stderr.strip()}"
        )

    try:
        return json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RuntimeError(
            "Blockchain audit helper returned invalid JSON:\n"
            f"{completed.stdout.strip()}"
        ) from exc
