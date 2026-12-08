"""Read-only acceptance check for the five persistent v0.6.0 paper smokes."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
PROJECT = (ROOT.parent / "work" / "paper-quality-v0.6.0-smoke").resolve()
EXPECTED = {
    "prediction": ("succeeded", "REVIEWED"),
    "optimization": ("succeeded", "REVIEWED"),
    "statistics": ("succeeded", "REVIEWED"),
    "nature-unsafe": ("rejected", "VALIDATED"),
    "missing-author": ("succeeded", "VALIDATED"),
}


def _load(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected object in {path}")
    return value


def _tree_hash(root: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    count = 0
    for path in sorted(item for item in root.rglob("*") if item.is_file()):
        relative = path.relative_to(root).as_posix().encode("utf-8")
        digest.update(len(relative).to_bytes(8, "big"))
        digest.update(relative)
        digest.update(hashlib.sha256(path.read_bytes()).digest())
        count += 1
    return count, digest.hexdigest()


def _run_validator(project: Path, script: str) -> None:
    result = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / script), "--project", str(project)],
        cwd=ROOT,
        env={
            **os.environ,
            "PYTHONUTF8": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        },
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
        timeout=240,
    )
    if result.returncode:
        raise RuntimeError(f"{project.name}/{script}: {result.stdout}{result.stderr}")


def _paper_run(project: Path) -> tuple[Path, dict[str, Any], dict[str, Any]]:
    matches: list[tuple[Path, dict[str, Any]]] = []
    for run in sorted((project / "experiments" / "runs").glob("EXP-*-*")):
        detail_path = run / "experiment.json"
        if detail_path.is_file():
            detail = _load(detail_path)
            if detail.get("workflow") == "paper_strategy":
                matches.append((run, detail))
    if not matches:
        raise RuntimeError(f"{project.name}: no paper experiment")
    run, detail = matches[-1]
    index = _load(run / "artifact-index.json")
    if index.get("artifact_index_version") != 2:
        raise RuntimeError(f"{project.name}: paper experiment is not Artifact Index v2")
    return run, detail, index


def _check_case(case: str) -> tuple[str, dict[str, Any]]:
    project = PROJECT / case
    expected_status, expected_state = EXPECTED[case]
    for script in ("validate_state.py", "validate_results.py", "validate_artifacts.py"):
        _run_validator(project, script)
    run, detail, index = _paper_run(project)
    state = _load(project / "state" / "project-state.yaml")["current_state"]
    if detail.get("status") != expected_status or state != expected_state:
        raise RuntimeError(
            f"{case}: status/state={detail.get('status')}/{state}, "
            f"expected {expected_status}/{expected_state}"
        )
    question_id = str(detail["question_id"])
    paths = {
        item.get("original_path")
        for item in index.get("artifacts", [])
        if isinstance(item, dict)
    }
    technical = f"paper/drafts/{question_id}-technical.md"
    if technical not in paths:
        raise RuntimeError(f"{case}: Technical draft missing from v2 index")
    if case in {"prediction", "optimization", "statistics"}:
        required = {
            f"paper/drafts/{question_id}-author.md",
            f"paper/drafts/{question_id}-refined.md",
            f"paper/strategy/{question_id}-claim-ledger.json",
            "review/paper-quality-scorecard.json",
            f"review/{question_id}-national-first-review.json",
            f"analysis/{question_id}-paper-gates.json",
        }
        if not required.issubset(paths) or not any(
            str(path).startswith("nature-handoffs/") for path in paths
        ):
            raise RuntimeError(f"{case}: incomplete paper-quality v2 snapshots")
        nature = _load(project / "analysis" / f"{question_id}-nature-status.json")
        before_after = _load(project / "review" / f"{question_id}-before-after.json")
        if nature.get("audit_passed") is not True:
            raise RuntimeError(f"{case}: Nature audit did not pass")
        if before_after.get("after_score", 0) <= before_after.get("before_score", 0):
            raise RuntimeError(f"{case}: Before/After did not improve")
    elif case == "nature-unsafe":
        nature = _load(project / "analysis" / f"{question_id}-nature-status.json")
        if nature.get("rejected_change_count", 0) < 3:
            raise RuntimeError("nature-unsafe: expected at least three rejected changes")
        if (project / "paper" / "drafts" / f"{question_id}-refined.md").exists():
            raise RuntimeError("nature-unsafe: formal Refined draft exists")
        record = _load(PROJECT / "command-records" / "nature-unsafe-nature-import.json")
        if record.get("exit_code") != 4:
            raise RuntimeError("nature-unsafe: CLI did not fail with exit code 4")
    else:
        gates = _load(project / "analysis" / f"{question_id}-paper-gates.json")
        if set(gates.get("missing_required_human_gates", [])) != {
            "H1",
            "H3",
            "H4",
            "H5",
            "H6",
        }:
            raise RuntimeError("missing-author: required H-gate list is incomplete")
        if (project / "paper" / "drafts" / f"{question_id}-author.md").exists():
            raise RuntimeError("missing-author: an Author draft was fabricated")
    return run.name, detail.get("metrics", {})


def main() -> int:
    if not PROJECT.is_dir():
        print(f"[FAIL] Missing paper smoke root: {PROJECT}")
        return 1
    before = _tree_hash(PROJECT)
    try:
        results = {case: _check_case(case) for case in EXPECTED}
    except (OSError, ValueError, KeyError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"[FAIL] {exc}")
        return 1
    after = _tree_hash(PROJECT)
    if before != after:
        print("[FAIL] Paper smoke tree changed during read-only validation.")
        return 1
    ids = ", ".join(f"{case}:{value[0]}" for case, value in results.items())
    print(f"[OK] Five paper smokes passed; {ids}; tree={before[1][:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
