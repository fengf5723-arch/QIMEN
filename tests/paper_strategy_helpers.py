"""Disposable synthetic projects for paper-strategy tests."""

from __future__ import annotations

import json
from pathlib import Path

from scripts.init_project import create_workspace
from tests.modeling_reasoning_helpers import install_reasoning_contract


def write_json(path: Path, value: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def make_project(root: Path, question_id: str = "Q1") -> Path:
    project = root / "paper-project"
    create_workspace(project, "paper-project", "learning", "", None)
    source = f"EXP-{question_id}-001"
    table = project / "outputs" / "tables" / f"{source}-{question_id}-backtest.csv"
    table.write_text("actual,predicted\n2.0,1.8\n", encoding="utf-8")
    figure = project / "outputs" / "figures" / f"{source}-{question_id}-result.png"
    figure.write_bytes(b"synthetic-figure")
    validation = project / "analysis" / "validation.json"
    write_json(validation, {"status": "passed"})
    experiment = project / "experiments" / "runs" / source / "experiment.json"
    write_json(experiment, {"schema_version": 1, "experiment_id": source})
    manifest = {
        "manifest_version": 1,
        "project": {"name": "paper-project", "updated_at": "test"},
        "questions": {
            question_id: {
                "selected_model": "verified_trend_model",
                "source_experiment": source,
                "forecast_horizon": 3,
                "metrics": {"rmse": 1.25, "mae": 1.0},
                "key_results": {"forecast_count": 3},
                "baseline_comparison": {
                    "baseline_model": "last_value",
                    "baseline_metric": 2.5,
                    "selected_metric": 1.25,
                    "relative_improvement": 0.5
                },
                "future_predictions_file": table.relative_to(project).as_posix(),
                "backtest_predictions_file": table.relative_to(project).as_posix(),
                "figures": [{
                    "path": figure.relative_to(project).as_posix(),
                    "generated_by": "synthetic fixture",
                    "experiment_id": source
                }],
                "tables": [{
                    "path": table.relative_to(project).as_posix(),
                    "data_source": "synthetic fixture",
                    "experiment_id": source
                }],
                "conclusions": [{
                    "text": "The registered model improves on the baseline in this synthetic case.",
                    "supports": ["metrics.rmse", "baseline_comparison.relative_improvement"]
                }],
                "validation": [validation.relative_to(project).as_posix()],
                "limitations": [
                    "结论只适用于当前合成样本。",
                    "未来预测是条件性估计，不是已经发生的事实。"
                ],
                "status": "validated"
            }
        },
        "change_log": [{"timestamp": "test", "action": "fixture", "source_experiment": source}]
    }
    write_json(project / "outputs" / "results-manifest.json", manifest)
    install_reasoning_contract(
        project,
        question_id,
        source,
        selected_model="verified_trend_model",
    )
    state_path = project / "state" / "project-state.yaml"
    state = json.loads(state_path.read_text(encoding="utf-8"))
    state["current_state"] = "VALIDATED"
    state["evidence"] = ["analysis/validation.json"]
    for key in (
        "materials_registered", "mode_confirmed", "questions_mapped", "constraints_recorded",
        "data_audit_recorded", "baseline_defined", "model_selected", "validation_designed",
        "code_run", "experiment_registered", "outputs_generated", "validation_completed"
    ):
        state["completion"][key] = True
    write_json(state_path, state)
    return project


def complete_human_inputs(project: Path, question_id: str = "Q1") -> None:
    profile_path = project / "human" / "author-profile.yaml"
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    profile["author"]["synthetic_test_mode"] = True
    write_json(profile_path, profile)
    for path in (project / "human").glob(f"*/{question_id}.yaml"):
        value = json.loads(path.read_text(encoding="utf-8"))
        for entry in value.get("entries", []):
            entry["author_response"] = f"合成测试作者对{entry['section']}的确认回答，保留现实边界。"
            entry["source"] = "synthetic_test"
            entry["confirmed"] = True
            entry["used_in_paper"] = True
        if value.get("gate_id") == "H5":
            value["no_verifiable_innovation"] = True
        if value.get("gate_id") == "H2":
            value["critical"] = False
        write_json(path, value)
