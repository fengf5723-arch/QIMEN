"""Persist formal Skill validations and seven read-only smoke regressions."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
VALIDATION = ROOT / "knowledge" / "cumcm-history" / "validation"
sys.path.insert(0, str(ROOT / "scripts"))

from check_structure import check_skill, discover_skills  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    VALIDATION.mkdir(parents=True, exist_ok=True)
    skill_report = run_skills()
    smoke_report = run_smokes()
    _write("skill-validation.json", skill_report)
    _write("smoke-regression.json", smoke_report)
    report = {"skills": skill_report, "smokes": smoke_report}
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if skill_report["failed"] == smoke_report["failed"] == 0 else 1


def run_skills() -> dict[str, Any]:
    rows = []
    for name in discover_skills(ROOT):
        errors = check_skill(ROOT, name)
        rows.append(
            {
                "skill": name,
                "passed": not errors,
                "returncode": 0 if not errors else 1,
                "detail": _portable(errors[0] if errors else "ok"),
            }
        )
    passed = sum(row["passed"] for row in rows)
    return _summary(rows, passed, len(rows) - passed)


def run_smokes() -> dict[str, Any]:
    sys.path.insert(0, str(ROOT / "scripts"))
    import release_check  # noqa: PLC0415

    old_names = list(release_check.OLD_SMOKES)
    rows = []
    try:
        old = release_check.check_old_smokes()
        if old.passed:
            rows.extend(
                {"project": name, "passed": True, "detail": _project_detail(old.detail, name)}
                for name in old_names
            )
        else:
            rows.extend(
                {
                    "project": name,
                    "passed": False,
                    "detail": _portable(old.detail if name in old.detail else "not reached after earlier failure"),
                }
                for name in old_names
            )
    except Exception as exc:  # release evidence must retain an exact environmental failure
        rows.extend(
            {"project": name, "passed": False, "detail": _portable(f"{type(exc).__name__}: {exc}")}
            for name in old_names
        )
    try:
        phase6 = release_check.check_phase6_smoke()
        rows.append({"project": release_check.PHASE6_SMOKE, "passed": phase6.passed, "detail": _portable(phase6.detail)})
    except Exception as exc:
        rows.append({"project": release_check.PHASE6_SMOKE, "passed": False, "detail": _portable(f"{type(exc).__name__}: {exc}")})
    paper = _run([sys.executable, str(ROOT / "scripts/check_paper_smoke.py")], timeout=600)
    rows.append(
        {
            "project": release_check.PAPER_SMOKE,
            "passed": paper.returncode == 0,
            "detail": _portable((paper.stdout + paper.stderr).strip()[-2000:]),
        }
    )
    passed = sum(row["passed"] for row in rows)
    report = _summary(rows, passed, len(rows) - passed)
    report["read_only_contract"] = "validators compare smoke tree hashes before and after"
    return report


def _run(command: list[str], timeout: int = 240) -> subprocess.CompletedProcess[str]:
    environment = os.environ.copy()
    environment["PYTHONUTF8"] = "1"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        command,
        cwd=ROOT,
        env=environment,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=timeout,
    )


def _summary(rows: list[dict[str, Any]], passed: int, failed: int) -> dict[str, Any]:
    return {
        "generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "passed": passed,
        "failed": failed,
        "results": rows,
    }


def _project_detail(detail: str, project: str) -> str:
    for part in detail.split(", "):
        if part.startswith(project + ":"):
            return _portable(part)
    return _portable(detail)


def _portable(text: str) -> str:
    profile = os.environ.get("USERPROFILE", "")
    return text.replace(profile, "$env:USERPROFILE") if profile else text


def _write(name: str, payload: dict[str, Any]) -> None:
    (VALIDATION / name).write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    raise SystemExit(main())
