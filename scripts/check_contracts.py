"""Run every QIMEN runtime-contract gate and summarise the result.

Each gate is an independent script under ``scripts/`` that writes a JSON report
and uses its exit code as the verdict.  This runner never rewrites a verdict:
a missing gate is reported as ``MISSING_CHECK`` and fails the run unless the
caller explicitly allows missing gates for an interim inspection.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

DEFAULT_ROOT = Path(__file__).resolve().parents[1]

CHECKS: tuple[tuple[str, str], ...] = (
    ("resource_contract", "check_resource_contract.py"),
    ("state_writeability", "check_state_writeability.py"),
    ("handoff_contract", "check_handoff_contract.py"),
    ("completion_artifacts", "check_completion_artifacts.py"),
    ("policy_consistency", "check_policy_consistency.py"),
    ("manifest_coverage", "check_manifest_coverage.py"),
    ("documentation_drift", "check_documentation_drift.py"),
    ("agent_state_contract", "check_agent_state_contract.py"),
)


def run_gate(script: Path, output: Path, root: Path) -> dict:
    command = [sys.executable, str(script), "--output", str(output)]
    if script.name == "check_resource_contract.py":
        command += ["--root", str(root)]
    completed = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", cwd=str(root))
    return {
        "script": script.name,
        "returncode": completed.returncode,
        "passed": completed.returncode == 0,
        "stdout_tail": "\n".join((completed.stdout or "").strip().splitlines()[-6:]),
        "stderr_tail": "\n".join((completed.stderr or "").strip().splitlines()[-4:]),
        "report": (output.resolve().relative_to(root.resolve()).as_posix()
                   if output.resolve().is_relative_to(root.resolve())
                   else output.resolve().as_posix()) if output.is_file() else None,
    }


def main() -> int:
    # Gate output contains Chinese text; the console code page must never turn a
    # reporting step into a crash.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):  # pragma: no cover - exotic streams
            pass
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--allow-missing", action="store_true",
                        help="interim inspection only: missing gates do not fail the run")
    parser.add_argument("--summary", type=Path)
    args = parser.parse_args()
    root = args.root.resolve()
    output_dir = args.output_dir or (root / "work" / "contract-checks")
    output_dir.mkdir(parents=True, exist_ok=True)

    results: list[dict] = []
    for name, filename in CHECKS:
        script = root / "scripts" / filename
        if not script.is_file():
            results.append({
                "name": name,
                "script": filename,
                "passed": False,
                "missing": True,
                "detail": "MISSING_CHECK",
            })
            continue
        result = run_gate(script, output_dir / f"{name}.json", root)
        result["name"] = name
        result["missing"] = False
        results.append(result)

    missing = [item for item in results if item["missing"]]
    failed = [item for item in results if not item["missing"] and not item["passed"]]
    summary = {
        "check": "runtime_contracts",
        "root": root.as_posix(),
        "checks": len(CHECKS),
        "passed": len([item for item in results if item["passed"]]),
        "failed": len(failed),
        "missing": len(missing),
        "results": results,
        "overall_passed": not failed and (not missing or args.allow_missing),
    }
    if args.summary:
        args.summary.parent.mkdir(parents=True, exist_ok=True)
        args.summary.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for item in results:
        state = "MISSING" if item["missing"] else ("PASS" if item["passed"] else "FAIL")
        print(f"[{state}] {item['name']} ({item['script']})")
        if item.get("stdout_tail"):
            for line in item["stdout_tail"].splitlines():
                print("    " + line)
    print(json.dumps({
        "check": summary["check"],
        "checks": summary["checks"],
        "passed": summary["passed"],
        "failed": summary["failed"],
        "missing": summary["missing"],
        "overall_passed": summary["overall_passed"],
    }, ensure_ascii=False))
    return 0 if summary["overall_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
