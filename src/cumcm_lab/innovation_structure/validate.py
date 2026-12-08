"""Run the 3–5 validation tasks and summarise profile scores."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..core.io import write_json
from .cases import all_cases
from .pipeline import solve_innovation_structure

SCORE_KEYS = (
    "RAW_USER_INSIGHT_PRESERVED",
    "STRUCTURAL_ABSTRACTION",
    "FORMALIZATION",
    "BASELINE",
    "CERTIFICATE",
    "ALGORITHM",
    "ABLATION",
    "ROBUSTNESS",
    "FIGURES",
    "CLAIM_EVIDENCE",
    "INNOVATION_TRACEABILITY",
)


def run_validation(project: Path) -> dict[str, Any]:
    rows = []
    success = 0
    trace_success = 0
    for case in all_cases():
        result = solve_innovation_structure(
            project=project,
            problem=case["problem"],
            insight=case["insight"],
            run_id=case["id"].lower(),
        )
        scores = result.get("scores") or {}
        passed = scores.get("RAW_USER_INSIGHT_PRESERVED") == "PASS" and scores.get("USER_INSIGHT_TRACEABILITY") == "PASS"
        if passed:
            trace_success += 1
        passed = passed and result.get("experiment_status") == "RAN" and bool(result.get("task_id"))
        passed = passed and all(scores.get(key) == "PASS" for key in
                                ("FORMALIZATION", "BASELINE", "ALGORITHM", "ABLATION", "ROBUSTNESS", "EXPERIMENT_EXECUTION"))
        if passed:
            success += 1
        rows.append(
            {
                "id": case["id"],
                "category": case["category"],
                "title": case["title"],
                "passed": passed,
                "scores": scores,
                "run_dir": result.get("run_dir"),
                "insight_sha256": result.get("insight_sha256"),
                "user_intervention_count": result.get("user_intervention_count"),
            }
        )
    n = len(rows)
    ready = success >= 3 and all(row["category"] in {"A", "B", "C"} for row in rows)
    categories = sorted({row["category"] for row in rows})
    summary = {
        "schema_version": 1,
        "VALIDATION_TASKS": n,
        "VALIDATION_SUCCESS": success,
        "DESIGN_TRACE_SUCCESS": trace_success,
        "readiness_scope": "Executed task validation only; traceable design or toy is insufficient.",
        "categories": categories,
        "rows": rows,
        "QIMEN_SPECIALIZED_INNOVATION_AGENT_READY": bool(ready and success == n),
    }
    write_json(Path(project) / "VALIDATION_SUMMARY.json", summary)
    return summary
