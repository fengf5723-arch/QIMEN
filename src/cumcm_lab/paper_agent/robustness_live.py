"""Meaningful sensitivity only.  Refuse no-op scenarios."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .experiment_live import covering_experiment
from .io import write_json


def select_parameters(numbers: dict[str, Any]) -> dict[str, Any]:
    """Skeleton radius a changes covering; rollout depth does not change geometry."""

    selected = [
        {
            "name": "skeleton_radius_a",
            "why": "user insight is covering with few sites; a controls worst nearest distance vs 1000 m reception",
            "values_m": [1000.0, 1123.0, 1300.0, 1558.84572681],
        }
    ]
    rejected = [
        {
            "name": "rollout_depth",
            "why_not": "does not change the covering certificate; scanning it would pad the paper",
        },
        {
            "name": "particle_count",
            "why_not": "online search budget, not a geometric covering parameter",
        },
    ]
    not_applicable = [
        {
            "name": "hidden_truth_perturbation",
            "why": "NOT_APPLICABLE: true source coordinates are unreadable to the policy process",
        },
        {
            "name": "rollout_depth_on_covering",
            "why": "NOT_APPLICABLE: rollout depth does not change h(a)",
        },
    ]
    return {"selected": selected, "rejected": rejected, "not_applicable": not_applicable}


def run_robustness(run_dir: Path, numbers: dict[str, Any]) -> dict[str, Any]:
    choice = select_parameters(numbers)
    rows = []
    previous = None
    for value in choice["selected"][0]["values_m"]:
        result = covering_experiment(a=float(value))
        changed = previous is None or abs(float(value) - previous) > 1e-9
        result["declared_changes"] = {"a": value}
        result["applied_changes"] = {"a": value}
        result["effective_input_changed"] = bool(changed)
        if not result["effective_input_changed"]:
            raise ValueError("SCENARIO_NOOP:" + str(value))
        rows.append(result)
        previous = float(value)
    payload = {
        "schema_version": 1,
        "selection": choice,
        "rows": rows,
        "all_effective": all(item["effective_input_changed"] for item in rows),
        "covers_1000_by_a": {str(item["a_m"]): item["covers_1000"] for item in rows},
    }
    write_json(Path(run_dir) / "experiments" / "robustness.json", payload)
    write_json(Path(run_dir) / "tables" / "sensitivity-a.json", {"rows": rows})
    return payload
