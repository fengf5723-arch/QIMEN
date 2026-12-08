"""innovation_structure profile: insight → structure → model → baseline → ablation → ledger."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from pathlib import Path
from typing import Any

from ..paper_agent.insight import freeze_raw_user_insight
from ..core.io import utc_now, write_json, write_text
from ..workflows.failures import ConfigurationError
from .ablation import design_ablation
from .active import active_sensing
from .backward import backward_goal
from .baseline import propose_baselines
from .certificate import design_certificates
from .classifier import classify_structural_innovation
from .coverage import complementary_observation, coverage_efficiency
from .geometry import translate_geometry
from .ledger import HUMAN_ORIGINS, build_ledger, paper_innovation_summary
from .real_experiments import run_task_experiment, write_ablation_csv
from .real_tasks import get_real_task
from .simplification import simplify_structure
from .structural_model import build_structural_model, capability_applicability
from .execution import evaluate_model
from .voi import value_vs_cost

PROFILE_NAME = "innovation_structure"
_RUN_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}\Z")


def _run_directory(project: Path, run_id: str) -> Path:
    """Reject run paths that could redirect any output outside innovation-run."""
    if not isinstance(run_id, str) or _RUN_ID.fullmatch(run_id) is None:
        raise ConfigurationError("INVALID_RUN_ID")
    try:
        run_root = project.resolve() / "innovation-run"
        run_dir = run_root / run_id
        if run_root.resolve() != run_root or not run_dir.resolve().is_relative_to(run_root):
            raise ConfigurationError("OUTPUT_PATH_OUTSIDE_PROJECT")
        visited: set[Path] = set()

        def check_existing(path: Path) -> None:
            actual = path.resolve()
            if not actual.is_relative_to(run_root):
                raise ConfigurationError("OUTPUT_PATH_OUTSIDE_PROJECT")
            if path.is_symlink() and not actual.exists():
                return
            if not stat.S_ISDIR(actual.stat().st_mode) or actual in visited:
                return
            visited.add(actual)
            with os.scandir(actual) as entries:
                for entry in entries:
                    check_existing(Path(entry.path))

        if run_dir.exists():
            check_existing(run_dir)
        return run_dir
    except ConfigurationError:
        raise
    except (OSError, RuntimeError) as exc:
        raise ConfigurationError(f"OUTPUT_PATH_CHECK_FAILED: {exc}") from exc


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _toy_experiment(category: str, insight: str) -> dict[str, Any]:
    """A tiny, honest experiment: covering check when the insight is covering; else design-only."""

    if category != "A_search_coverage" and "覆盖" not in insight and "cover" not in insight.lower():
        return {
            "status": "DESIGNED_NOT_RUN",
            "reason": "full contest simulator not invoked in profile v1; ablation/baseline remain designs",
            "baseline_compared": False,
        }
    try:
        from ..paper_agent.experiment_live import covering_experiment

        sparse = covering_experiment(a=1200.0)
        simple = covering_experiment(a=800.0)
        return {
            "status": "RAN_TOY",
            "note": "geometric covering toy for covering-type insights; not a contest replay",
            "sparse_a1200_covers_1000": sparse.get("covers_1000"),
            "simple_a800_covers_1000": simple.get("covers_1000"),
            "baseline_compared": True,
            "user_beats_or_differs": sparse.get("covers_1000") != simple.get("covers_1000"),
        }
    except Exception as exc:
        return {"status": "UNAVAILABLE", "reason": type(exc).__name__}


def solve_innovation_structure(
    *,
    project: Path,
    problem: str,
    insight: str,
    run_id: str = "innovation-structure",
    insight_source: str = "",
    task_id: str = "",
    insight_origin: str = "",
    domain_structure: dict[str, Any] | None = None,
    execution_definition: dict[str, Any] | None = None,
    data_bindings: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    if not insight.strip():
        raise ValueError("RAW_USER_INSIGHT_REQUIRED")
    project = Path(project)
    run_dir = _run_directory(project, run_id)
    run_dir.mkdir(parents=True, exist_ok=True)
    task = get_real_task(task_id) if task_id else None
    origin = insight_origin or (str(task.get("insight_origin")) if task else "USER_ORIGINAL")
    if origin not in HUMAN_ORIGINS:
        raise ValueError("UNKNOWN_OR_NONHUMAN_CORE_INSIGHT_ORIGIN")
    frozen = freeze_raw_user_insight(
        run_dir,
        insight_id="INSIGHT-STRUCT-CORE",
        original_text=insight,
        source_path=insight_source,
        observed_structure="user structural intuition",
        standard_method="dense scan / shortest path / independent enumeration",
    )
    write_json(
        run_dir / "insight" / "SEEDING.json",
        {
            "origin": origin,
            "original_sha256": frozen.get("original_sha256"),
            "note": "Transferred general user principle; not a new task-original insight."
            if origin == "USER_TRANSFERRED_PRINCIPLE" else (task or {}).get("insight_note")
            or "live user insight"
            if origin != "HUMAN_SEEDED"
            else "Seeded for real-task audit; not claimed as this user's historical original.",
        },
    )
    write_text(run_dir / "problem" / "statement.md", problem)
    if task:
        write_json(
            run_dir / "problem" / "identity.json",
            {
                "id": task["id"],
                "stable_id": task["stable_id"],
                "contest": task["contest"],
                "year": task["year"],
                "problem_code": task["problem_code"],
                "title": task["title"],
                "source": task["source"],
                "source_file_sha256": task["source_file_sha256"],
                "problem_statement_sha256": task["problem_statement_sha256"],
                "scale": task["scale"],
            },
        )
    classification = classify_structural_innovation(problem, insight)
    model = build_structural_model(
        problem,
        insight,
        classification=classification,
        spec=(task or {}).get("structural_model"),
        domain=domain_structure,
    )
    execution = evaluate_model(model, execution_definition, bindings=data_bindings)
    if execution['MODEL_EXECUTABLE']:
        model.update(executable=True, status='MINIMAL_EXECUTABLE', forced_generic_state=False)
    applicability = capability_applicability(model)
    geometry = translate_geometry(problem, insight, model=model)
    backward = backward_goal(problem, insight, model)
    certificates = design_certificates(problem, insight, geometry, backward, model=model)
    coverage = coverage_efficiency(problem, insight, model=model)
    complementary = complementary_observation(problem, insight, model=model)
    voi = value_vs_cost(problem, insight, model=model)
    baselines = (propose_baselines(str(classification.get("category") or "none"), insight)
                 if task or execution['MODEL_EXECUTABLE'] else {'status':'NOT_RUN','baselines':[]})
    ablation = design_ablation(
        insight,
        model,
        components=list((task or {}).get("ablation_components") or []),
    )
    simple = simplify_structure(problem, insight, str(classification.get("category") or "none"), model=model)
    active = active_sensing(problem, insight, voi, model=model)
    live = None
    failure_case: dict[str, Any] = {"status": "NOT_RUN"}
    if task_id:
        live = run_task_experiment(task_id)
        experiment = {
            "status": "RAN",
            "scale": live.get("scale"),
            "baseline_compared": True,
            "task_id": task_id,
            "record": live["record"],
            "metrics": live["record"]["metrics"],
            "insight_validation": live["insight_validation"],
            "mechanism": live["mechanism"],
            "which_component_pays": live["which_component_pays"],
        }
        robustness = live["robustness"]
        baselines = {**baselines, "status": "PASS", "execution_status": "RAN",
                     "evidence": live["record"]}
        failure_case = live["failure_case"]
        simple = {
            **simple,
            "before": live["compression"]["before"],
            "after": live["compression"]["after"],
            "counts_filled_by_experiment": True,
            "status": "PASS",
        }
        ablation = {**ablation, "executed": live["ablation_table"], "status": "PASS",
                    "execution_status": "RAN", "effective_input_changed": True}
    else:
        # A keyword hit must never execute an unrelated covering toy.
        experiment = {"status": "RAN_MINIMAL" if execution['MODEL_EXECUTABLE'] else "NOT_RUN",
                      "reason": execution.get('blockers'), "baseline_compared": False,
                      "evaluation": execution, "insight_validation": "NOT_EVALUATED"}
        baselines = {"status": "PASS" if execution['MODEL_EXECUTABLE'] else "NOT_RUN",
                     "execution_status": "RAN" if execution['MODEL_EXECUTABLE'] else "NOT_RUN",
                     "baseline": execution.get('baseline'), "fairness": "NOT_EVALUATED",
                     "baselines": [], "reason": "Executable gate precedes baseline generation"}
        ablation = {"status": "NOT_EVALUATED", "execution_status": "NOT_RUN",
                    "effective_input_changed": False, "ablations": []}
        robustness = {
            "schema_version": 1,
            "status": "NOT_EVALUATED",
            "effective_input_changed": False,
            "not_applicable": []
            if experiment.get("baseline_compared")
            else [{"name": "contest_simulator", "why": "NOT_APPLICABLE in profile v1"}],
        }
        failure_case = {"status": "NOT_EVALUATED", "reason": "No validated scientific experiment"}
    formalization = (
        "State-observation-action with feasible-first then optimize-second. "
        + str((certificates.get("certificates") or [{}])[0].get("predicate") or "")
    )
    if not task and not execution['MODEL_EXECUTABLE']:
        formalization = "NOT_EVALUATED: domain candidates do not yet define a legal computable transition."
    paper_claim = str((live or {}).get("mechanism", {}).get("why") or "")
    ledger = build_ledger(
        insight=insight,
        insight_sha256=str(frozen.get("original_sha256") or _sha(insight)),
        formalization=formalization,
        certificates=certificates,
        baselines=baselines,
        ablation=ablation,
        geometry=geometry,
        insight_origin=origin,
        robustness=robustness,
        failure_case=failure_case,
        experiment=experiment,
        paper_claim=paper_claim,
    )
    real_experiment = bool(task and live and experiment.get("status") == "RAN")
    if applicability['VOI']['status'] != 'APPLICABLE':
        ledger['items'] = [row for row in ledger['items'] if row['innovation_id'] != 'S-VOI']
    paper = paper_innovation_summary(
        ledger,
        experiment_bound=real_experiment,
    )
    figures = {
        "schema_version": 1,
        "status": "DESIGNED_NOT_RUN",
        "planned": [
            {"id": "structure_flow", "intent": "guarantee → efficiency → adaptation → stop"},
            {"id": "certificate_set", "intent": "feasible set vs execution region"},
        ],
        "rendered": False,
        "note": "v1 records figure intent; full render remains optional",
    }
    scores = {
        "RAW_USER_INSIGHT_PRESERVED": "PASS" if insight.strip() in (run_dir / "insight" / "original.txt").read_text(encoding="utf-8") else "FAIL",
        "STRUCTURAL_ABSTRACTION": classification.get("status") if not model.get("forced_generic_state") else "PARTIAL",
        "FORMALIZATION": "PASS" if not model.get("forced_generic_state") else "PARTIAL",
        "BASELINE": baselines.get("status"),
        "CERTIFICATE": certificates.get("status"),
        "ALGORITHM": "PASS" if real_experiment or execution['MODEL_EXECUTABLE'] else "NOT_RUN",
        "ABLATION": ablation.get("status"),
        "ROBUSTNESS": robustness.get("status"),
        "FIGURES": figures.get("status"),
        "CLAIM_EVIDENCE": "PASS" if real_experiment else "NOT_EVALUATED",
        "INNOVATION_TRACEABILITY": ledger.get("status"),
        "GEOMETRIC_TRANSLATION": geometry.get("status"),
        "BACKWARD_GOAL_REASONING": backward.get("status"),
        "COVERAGE_EFFICIENCY": coverage.get("status"),
        "ACTIVE_SENSING": active.get("status"),
        "STRUCTURAL_INNOVATION_CLASSIFIER": classification.get("status"),
        "STATE_ACTION_ABSTRACTION": "PASS" if model.get("state_variables") and model.get("actions") and not model.get("forced_generic_state") else "PARTIAL",
        "INNOVATION_LEDGER": ledger.get("status"),
        "USER_INSIGHT_TRACEABILITY": "PASS" if ledger.get("user_insight_traceable") else "FAIL",
        "PAPER_INNOVATION_TRACEABILITY": paper.get("status"),
        "EXPERIMENT_EXECUTION": "PASS"
        if real_experiment
        else ("PARTIAL" if execution['MODEL_EXECUTABLE'] else "NOT_RUN"),
        "FAILURE_CASE_ANALYSIS": "NOT_EVALUATED" if not real_experiment else "PASS"
        if failure_case.get("status") == "FOUND"
        else ("PARTIAL" if failure_case.get("status") in {"NOT_RUN", "FAILURE_CASE_NOT_FOUND"} else "FAIL"),
        "MECHANISM_EXPLANATION": (experiment.get("mechanism") or {}).get("status") or "NOT_EVALUATED",
        "AI_SUPPLEMENT_BOUNDARY": "PASS"
        if all(item.get("origin") not in HUMAN_ORIGINS or item.get("innovation_id") == "U-CORE" for item in ledger.get("items") or [])
        else "FAIL",
    }
    artifacts = {
        "classifier": classification,
        "DOMAIN_STRUCTURE_EXTRACTION": model.get("domain_structure"),
        "STRUCTURAL_MODEL_GROUNDING": model.get("grounding"),
        "CAPABILITY_APPLICABILITY": applicability,
        "EXECUTABLE_GATE": execution,
        "STRUCTURAL_MODEL": model,
        "geometry": geometry,
        "backward": backward,
        "certificates": certificates,
        "coverage": coverage,
        "complementary_observation": complementary,
        "voi": voi,
        "baselines": baselines,
        "ablation": ablation,
        "simplification": simple,
        "active_sensing": active,
        "experiment": experiment,
        "robustness": robustness,
        "INNOVATION_LEDGER": ledger,
        "PAPER_INNOVATION_SUMMARY": paper,
        "figures": figures,
        "scores": scores,
        "profile": PROFILE_NAME,
        "created_at": utc_now(),
        "failure_case": failure_case,
        "task_id": task_id or None,
        "insight_origin": origin,
        "user_intervention_count": 1,
        "automation_note": "Explicit human origin retained. Generated designs are not executed task experiments.",
        "model_executable": real_experiment or execution["MODEL_EXECUTABLE"],
        "execution_status": "RAN" if real_experiment else ("RAN_MINIMAL" if execution['MODEL_EXECUTABLE'] else "NOT_RUN"),
    }
    out = run_dir / "innovation-structure"
    out.mkdir(parents=True, exist_ok=True)
    write_json(out / "DOMAIN_STRUCTURE_EXTRACTION.json", model.get("domain_structure"))
    write_json(out / "STRUCTURAL_MODEL_GROUNDING.json", model.get("grounding"))
    write_json(out / "CAPABILITY_APPLICABILITY.json", applicability)
    write_json(out / "EXECUTABLE_GATE.json", execution)
    write_json(out / "classifier.json", classification)
    write_json(out / "STRUCTURAL_MODEL.json", model)
    write_json(out / "geometry.json", geometry)
    write_json(out / "backward.json", backward)
    write_json(out / "certificates.json", certificates)
    write_json(out / "coverage.json", coverage)
    write_json(out / "complementary_observation.json", complementary)
    write_json(out / "voi.json", voi)
    write_json(out / "baselines.json", baselines)
    write_json(out / "ablation.json", ablation)
    write_json(out / "simplification.json", simple)
    write_json(out / "active_sensing.json", active)
    write_json(out / "experiment.json", experiment)
    write_json(out / "robustness.json", robustness)
    write_json(out / "INNOVATION_LEDGER.json", ledger)
    write_json(out / "PAPER_INNOVATION_SUMMARY.json", paper)
    write_json(out / "figures.json", figures)
    write_json(out / "scores.json", scores)
    write_json(out / "failure_case.json", failure_case)
    if live is not None:
        write_ablation_csv(out / "ABLATION_TABLE.csv", live["ablation_table"])
        write_json(out / "ablation_executed.json", live["ablation_table"])
        write_json(out / "mechanism.json", live["mechanism"])
    write_json(run_dir / "RESULT.json", artifacts)
    paper_outline = "\n".join(f"- {item}" for item in paper.get("paper_spine") or [])
    write_text(
        run_dir / "paper" / "innovation-spine.md",
        "# Paper spine (not a full manuscript)\n\n"
        f"User insight (frozen): {insight}\n\n"
        f"{paper_outline}\n",
    )
    return {
        "run_dir": str(run_dir),
        "profile": PROFILE_NAME,
        "status": "COMPLETED" if real_experiment else "PARTIAL",
        "model_executable": real_experiment or execution["MODEL_EXECUTABLE"],
        "STRUCTURAL_INNOVATION_TASK": classification.get("STRUCTURAL_INNOVATION_TASK"),
        "scores": scores,
        "insight_sha256": frozen.get("original_sha256"),
        "insight_origin": origin,
        "task_id": task_id or None,
        "user_intervention_count": 1,
        "experiment_status": experiment.get("status"),
        "insight_validation": experiment.get("insight_validation"),
    }
