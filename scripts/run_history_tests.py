from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def main() -> int:
    parser = argparse.ArgumentParser(description="Run unittest discovery and persist a machine-readable report.")
    parser.add_argument("--pattern", default="test_history_*.py")
    parser.add_argument("--modules", nargs="+", help="Explicit unittest modules; overrides discovery pattern.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if args.modules:
        command = [sys.executable, "-m", "unittest", *args.modules, "-v"]
    else:
        command = [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-p", args.pattern, "-v"]
    environment = os.environ.copy()
    source_root = str(ROOT / "src")
    environment["PYTHONPATH"] = source_root + (
        os.pathsep + environment["PYTHONPATH"] if environment.get("PYTHONPATH") else ""
    )
    result = subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    combined = result.stdout + result.stderr
    match = re.search(r"Ran\s+(\d+)\s+tests?", combined)
    total = int(match.group(1)) if match else 0
    failures = len(re.findall(r"^FAIL:", combined, flags=re.MULTILINE))
    errors = len(re.findall(r"^ERROR:", combined, flags=re.MULTILINE))
    skipped_match = re.search(r"skipped=(\d+)", combined)
    skipped = int(skipped_match.group(1)) if skipped_match else 0
    report = {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "command": [_portable(item) for item in command],
        "pattern": args.pattern,
        "modules": args.modules or [],
        "returncode": result.returncode,
        "total": total,
        "passed": max(0, total - failures - errors - skipped),
        "failed": failures,
        "errors": errors,
        "skipped": skipped,
        "success": result.returncode == 0 and total > 0,
        "output_tail": combined.splitlines()[-80:],
    }
    output = args.output if args.output.is_absolute() else ROOT / args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return result.returncode


def _portable(value: str) -> str:
    profile = os.environ.get("USERPROFILE", "")
    return value.replace(profile, "$env:USERPROFILE") if profile else value


if __name__ == "__main__":
    raise SystemExit(main())
