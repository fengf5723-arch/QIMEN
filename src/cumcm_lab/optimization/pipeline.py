"""End-to-end traceable optimization workflow."""

from __future__ import annotations

import copy
import hashlib
import json
import math
import traceback
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable

from .. import __version__
from ..experiments.manifest import update_optimization_manifest
from ..experiments.registry import ExperimentRegistry
from ..experiments.state import advance_state
from ..io.tabular import atomic_write_json
from ..reporting.optimization_outputs import (
    generate_optimization_figures,
    write_baseline_comparison,
    write_constraint_checks,
    write_decision_variables,
    write_feasibility_report,
    write_sensitivity_rows,
)
from ..reporting.paper_renderer import render_optimization_fragments
from ..reasoning import (
    build_minimal_reasoning_contract,
    restore_reasoning_contract,
    snapshot_reasoning_contract,
    write_reasoning_contract,
)
from ..workflows.artifacts import (
    output_record as shared_output_record,
    relative_path as shared_relative_path,
)
from ..workflows.evidence import register_input_files
from .baselines import run_baseline
from .config import config_sha256, resolve_project_file
from .problem import OptimizationProblem
from .recovery import recover_feasible_initialization
from .infeasibility import generate_linear_infeasibility_certificate
from .scaling import audit_markdown, audit_optimization_problem
from .selection import select_solver
from .solvers.base import unavailable_result
from .sensitivity import run_sensitivity
from .solvers import capabilities_as_dict, detect_solver_capabilities, solve
from .types import FeasibilityReport, OptimizationStatus, SolveResult
from .validation import diagnose_infeasibility, validate_solution


@dataclass(frozen=True)
class OptimizationRunSummary:
    """Identity and key paths returned after a successful optimization run."""

    experiment_id: str
    question_id: str
    selected_model: str
    solution_status: str
    solver_used: str
    proven_optimal: bool
    project_state: str
    manifest_path: Path
    paper_paths: tuple[Path, ...]
    warning_count: int


class OptimizationPipelineError(RuntimeError):
    """A failed registered optimization experiment."""

    def __init__(self, experiment_id: str, message: str) -> None:
        super().__init__(f"{experiment_id}: {message}")
        self.experiment_id = experiment_id


def _relative(project: Path, path: Path) -> str:
    return shared_relative_path(project, path)


def _clean_json(value: Any) -> Any:
    """Replace non-finite floats while preserving explicit missingness."""
    if isinstance(value, float):
        return value if math.isfinite(value) else None
    if isinstance(value, dict):
        return {str(key): _clean_json(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean_json(item) for item in value]
    return value


def _write_markdown(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    return path


def _output_record(project: Path, path: Path, kind: str) -> dict[str, str]:
    return shared_output_record(project, path, kind)


def _register_inputs(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
) -> tuple[str, Path, list[dict[str, Any]]]:
    configured_paths = [config_path]
    configured_paths.extend(
        resolve_project_file(project, item) for item in config["data"]["files"]
    )
    data_hash, manifest_path, _, entries = register_input_files(
        project=project,
        inputs=[
            (
                path,
                "optimization_config" if index == 0 else "optimization_data",
            )
            for index, path in enumerate(configured_paths)
        ],
        configuration_hash=config_sha256(config),
    )
    return data_hash, manifest_path, list(entries)


def _task_payload(problem: OptimizationProblem, config: dict[str, Any]) -> dict[str, Any]:
    hard = [constraint.name for constraint in problem.constraints if constraint.hard]
    soft = [constraint.name for constraint in problem.constraints if not constraint.hard]
    synthetic = bool(config["data"]["parameters"].get("synthetic", False))
    return {
        "question_id": problem.question_id,
        "task_type": problem.task_type,
        "problem_name": problem.name,
        "decision_maker": config["data"]["parameters"].get(
            "decision_maker",
            "requires human confirmation",
        ),
        "decision_scope": config["data"]["parameters"].get(
            "decision_scope",
            "defined by the configured variables and constraints",
        ),
        "decision_objects": sorted(
            {
                variable.index or variable.meaning or variable.name
                for variable in problem.variables
            }
        ),
        "decision_variables": [
            {
                "name": variable.name,
                "symbol": variable.symbol,
                "index": variable.index,
                "type": variable.variable_type.value,
                "unit": variable.unit,
                "meaning": variable.meaning,
                "source": variable.source,
            }
            for variable in problem.variables
        ],
        "objectives": [
            {
                "name": objective.name,
                "sense": objective.sense.value,
                "unit": objective.unit,
                "source": objective.source,
            }
            for objective in problem.objectives
        ],
        "hard_constraints": hard,
        "soft_constraints": soft,
        "data_requirements": list(config["data"]["files"]),
        "candidate_baseline": config["baseline"]["method"],
        "candidate_exact_model": problem.task_type,
        "synthetic_engineering_validation": synthetic,
        "result_label": (
            "基于合成测试数据的工程验证结果。" if synthetic else None
        ),
        "scale_risks": [
            (
                "integer combinatorial growth"
                if problem.has_integer_variables
                else "coefficient scaling"
            ),
            (
                "Big-M numerical stability"
                if any(item.big_m is not None for item in problem.constraints)
                else "none identified automatically"
            ),
        ],
        "human_confirmations": [
            "parameter sources and units match the problem statement",
            "hard versus soft constraint classification is intentional",
            "decision horizon and real-world implementability are correct",
        ],
    }


def _task_markdown(payload: dict[str, Any]) -> str:
    lines = [
        "# 优化任务识别",
        "",
        f"- 小问：`{payload['question_id']}`",
        f"- 问题：`{payload['problem_name']}`",
        f"- 任务类型：`{payload['task_type']}`",
        f"- 决策主体：{payload['decision_maker']}",
        f"- 决策范围：{payload['decision_scope']}",
        f"- 决策变量数：{len(payload['decision_variables'])}",
        f"- 硬约束：{', '.join(payload['hard_constraints']) or '无'}",
        f"- 软约束：{', '.join(payload['soft_constraints']) or '无'}",
        f"- 可行基线：`{payload['candidate_baseline']}`",
        f"- 精确模型：`{payload['candidate_exact_model']}`",
        "",
        "## 需人工确认",
        "",
        *[f"- {item}" for item in payload["human_confirmations"]],
    ]
    if payload["synthetic_engineering_validation"]:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines)


def _write_task_and_audit(
    *,
    project: Path,
    problem: OptimizationProblem,
    config: dict[str, Any],
    prefix: str | None,
) -> tuple[dict[str, Any], dict[str, Any], list[Path]]:
    payload = _task_payload(problem, config)
    audit = audit_optimization_problem(problem)
    synthetic = bool(payload["synthetic_engineering_validation"])
    audit["synthetic_engineering_validation"] = synthetic
    audit["result_label"] = (
        "基于合成测试数据的工程验证结果。" if synthetic else None
    )
    audit_text = audit_markdown(audit)
    if synthetic:
        audit_text += "\n\n> 基于合成测试数据的工程验证结果。"
    stable_paths = [
        project / "analysis" / "optimization-task.json",
        project / "analysis" / "optimization-task.md",
        project / "analysis" / "optimization-audit.json",
        project / "analysis" / "optimization-audit.md",
    ]
    atomic_write_json(stable_paths[0], payload)
    _write_markdown(stable_paths[1], _task_markdown(payload))
    atomic_write_json(stable_paths[2], audit)
    _write_markdown(stable_paths[3], audit_text)
    if prefix is None:
        return payload, audit, stable_paths
    immutable = [
        project / "analysis" / f"{prefix}-optimization-task.json",
        project / "analysis" / f"{prefix}-optimization-task.md",
        project / "analysis" / f"{prefix}-optimization-audit.json",
        project / "analysis" / f"{prefix}-optimization-audit.md",
    ]
    atomic_write_json(immutable[0], payload)
    _write_markdown(immutable[1], _task_markdown(payload))
    atomic_write_json(immutable[2], audit)
    _write_markdown(immutable[3], audit_text)
    return payload, audit, immutable


def _baseline_payload(result: SolveResult, method: str) -> dict[str, Any]:
    return {
        "method": method,
        "status": result.status.value,
        "feasible": result.has_feasible_solution,
        "objective_value": result.objective_value,
        "runtime_seconds": result.runtime_seconds,
        "recovery_solve_invocations": result.metadata.get("solve_invocations", 0),
        "values": dict(result.values),
        "warnings": list(result.warnings),
        "rule": result.metadata.get("greedy_rule"),
        "feasibility_report": result.metadata.get("feasibility_report"),
    }


def _slim_feasibility_dict(raw_report: Any) -> dict[str, Any] | None:
    if not isinstance(raw_report, dict):
        return None
    return {
        key: raw_report.get(key)
        for key in (
            "feasible",
            "maximum_bound_violation",
            "maximum_integrality_violation",
            "maximum_constraint_violation",
            "objective_value_recalculated",
            "objective_recalculation_error",
        )
        if key in raw_report
    }


def _baseline_comparison(
    *,
    problem: OptimizationProblem,
    baseline: dict[str, Any],
    result: SolveResult,
) -> dict[str, Any]:
    baseline_value = baseline.get("objective_value")
    improvement: float | None = None
    if (
        baseline_value is not None
        and result.objective_value is not None
        and abs(float(baseline_value)) > 1e-12
    ):
        direction = (
            1.0
            if problem.primary_objective.sense.value == "minimize"
            else -1.0
        )
        improvement = (
            direction
            * (float(baseline_value) - float(result.objective_value))
            / abs(float(baseline_value))
        )
    slim_baseline = dict(baseline)
    raw_values = slim_baseline.get("values")
    if isinstance(raw_values, dict) and len(raw_values) > 64:
        slim_baseline["values_count"] = len(raw_values)
        slim_baseline.pop("values", None)
    if "feasibility_report" in slim_baseline:
        slim_baseline["feasibility_report"] = _slim_feasibility_dict(
            slim_baseline.get("feasibility_report")
        )
    return {
        **slim_baseline,
        "solver": result.solver_name,
        "solver_objective_value": result.objective_value,
        "relative_improvement": improvement,
        "comparison_note": (
            "The baseline is a comparison point and does not prove optimality."
        ),
    }


def _sensitivity_requests(
    config: dict[str, Any],
) -> tuple[bool, dict[str, list[float]] | None, dict[str, list[float]] | None, list[str]]:
    supplied = config["analysis"].get("sensitivity", False)
    if supplied is False:
        return False, {}, {}, []
    if supplied is True:
        return True, None, None, [
            "Sensitivity used the documented deterministic ±10% defaults because "
            "analysis.sensitivity=true did not list explicit values."
        ]
    rhs: dict[str, list[float]] = {}
    objective: dict[str, list[float]] = {}
    warnings: list[str] = []
    for request in supplied:
        kind = request["kind"]
        if kind == "constraint_rhs":
            rhs[str(request["name"])] = [float(item) for item in request["values"]]
        elif kind == "objective_coefficient":
            variable = request.get("variable")
            if not variable:
                raise ValueError("Objective sensitivity requires a variable name.")
            key = f"{request['name']}::{variable}"
            objective[key] = [float(item) for item in request["values"]]
        else:
            warnings.append(
                f"Sensitivity kind {kind!r} is recorded but not executed in v0.3.0."
            )
    return True, rhs, objective, warnings


def _scenario_signature(problem: OptimizationProblem) -> str:
    """Canonical digest of every solver-relevant input a scenario could touch.

    A scenario that declares keys the pipeline cannot apply (for example demand
    stored in variable bounds) used to run unchanged and still be reported as a
    completed scenario analysis.  Comparing this digest before and after makes
    "did the scenario change anything" a checked fact instead of an assumption.
    """

    import hashlib
    import json as _json

    valid_vars = set(problem.variable_names)

    def dump(item: Any) -> dict[str, Any]:
        data: dict[str, Any] = {}
        for key, value in vars(item).items():
            if value is None or isinstance(value, (bool, int, float, str)):
                data[key] = value
            elif hasattr(value, "coefficients") and hasattr(value, "constant"):
                data[key] = {
                    "coefficients": {
                        str(name): float(coeff)
                        for name, coeff in sorted(value.coefficients.items())
                        if name in valid_vars and abs(float(coeff)) > 0.0
                    },
                    "constant": float(value.constant),
                }
            elif isinstance(value, dict):
                data[key] = {
                    str(name): entry
                    for name, entry in sorted(value.items())
                    if entry is None or isinstance(entry, (bool, int, float, str))
                }
            else:
                data[key] = str(value)
        return data

    payload = _json.dumps(
        {
            "variables": [dump(variable) for variable in problem.variables],
            "constraints": [dump(constraint) for constraint in problem.constraints],
            "objectives": [dump(objective) for objective in problem.objectives],
        },
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


#: Scenario keys the pipeline can actually apply.  Anything else is recorded as
#: unsupported instead of being silently ignored.
SUPPORTED_SCENARIO_KEYS = frozenset(
    {"name", "description", "constraint_rhs", "objective_coefficients"}
)


def _scenario_rows(
    problem: OptimizationProblem,
    solver_config: dict[str, Any],
    scenarios: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    base_signature = _scenario_signature(problem)
    for scenario in scenarios:
        rhs_changes = {
            str(name): float(rhs)
            for name, rhs in scenario.get("constraint_rhs", {}).items()
        }
        obj_changes = {
            str(variable): float(coefficient)
            for variable, coefficient in scenario.get("objective_coefficients", {}).items()
        }
        declared: list[str] = [
            *(f"constraint_rhs:{name}" for name in rhs_changes),
            *(f"objective_coefficient:{variable}" for variable in obj_changes),
        ]
        applied: list[str] = list(declared)
        changed = (
            problem.with_perturbations(
                constraint_rhs=rhs_changes,
                objective_coefficients=(
                    {problem.primary_objective.name: obj_changes} if obj_changes else None
                ),
            )
            if (rhs_changes or obj_changes)
            else problem
        )
        unsupported = sorted(set(scenario) - SUPPORTED_SCENARIO_KEYS)
        effective = _scenario_signature(changed) != base_signature
        result, selection = solve(changed, solver_config)
        report = (
            validate_solution(
                changed,
                result.values,
                reported_objective=result.objective_value,
                weights=result.metadata.get("objective_weights"),
            )
            if result.has_feasible_solution
            else None
        )
        rows.append(
            {
                "analysis_type": "scenario",
                "scenario": str(scenario["name"]),
                "status": result.status.value,
                "solver": result.solver_name,
                "has_feasible_solution": result.has_feasible_solution,
                "independently_feasible": report.feasible if report else False,
                "objective_value": result.objective_value,
                "proven_optimal": result.proven_optimal,
                "relative_gap": result.relative_gap,
                "fallback_used": selection["fallback_used"],
                "values": dict(result.values),
                # verifiable evidence that the scenario really changed the inputs
                "declared_changes": list(declared),
                "applied_changes": list(applied),
                "unsupported_scenario_keys": unsupported,
                "effective_input_changed": effective,
            }
        )
    return rows


def _sensitivity_markdown(
    rows: list[dict[str, Any]],
    scenarios: list[dict[str, Any]],
    warnings: list[str],
    synthetic: bool,
) -> str:
    feasible = sum(bool(item.get("has_feasible_solution")) for item in [*rows, *scenarios])
    ineffective = [
        str(item.get("scenario")) for item in scenarios
        if item.get("analysis_type") == "scenario" and item.get("effective_input_changed") is False
    ]
    unsupported = sorted(
        {key for item in scenarios for key in item.get("unsupported_scenario_keys", [])}
    )
    lines = [
        "# 优化敏感性与情景分析",
        "",
        f"- 单因素扰动运行数：{len(rows)}",
        f"- 配置情景运行数：{len(scenarios)}",
        f"- 保持可行的运行数：{feasible}",
        "- 结论边界：只适用于本次明确执行的参数值，不向未运行区间外推。",
    ]
    if ineffective:
        lines.append(
            f"- 有效输入未变的情景 {len(ineffective)} 个（不得据此声称该情景已被分析）："
            + "、".join(ineffective)
        )
    if unsupported:
        lines.append(
            "- 本管线无法应用的情景键（已在行内登记为 unsupported_scenario_keys，未被静默忽略）："
            + "、".join(unsupported)
        )
    if warnings:
        lines.extend(["", "## 警告", "", *[f"- {item}" for item in warnings]])
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines)


def _failure_diagnostic(
    problem: OptimizationProblem,
    result: SolveResult | None,
) -> dict[str, Any]:
    if result is not None and result.status is OptimizationStatus.INFEASIBLE:
        return diagnose_infeasibility(problem)
    if result is not None and result.status is OptimizationStatus.UNBOUNDED:
        candidates = [
            variable.name
            for variable in problem.variables
            if variable.lower_bound is None or variable.upper_bound is None
        ]
        return {
            "diagnostic_type": "basic_unbounded_non_proof",
            "strict_certificate": False,
            "findings": [
                {
                    "kind": "missing_finite_bound_candidate",
                    "subject": name,
                    "message": "变量至少一侧缺少有限边界；需同时核对资源约束和目标方向",
                }
                for name in candidates
            ]
            or [
                {
                    "kind": "formulation_candidate",
                    "subject": "model",
                    "message": "核对目标方向、遗漏资源约束和可能的无限循环",
                }
            ],
            "limitations": ["该基础诊断不是求解器无界射线证明。"],
        }
    return {
        "diagnostic_type": "pipeline_failure",
        "strict_iis": False,
        "findings": [
            {
                "kind": "runtime_or_validation_failure",
                "subject": "pipeline",
                "message": "查看 error.log、solver-result.json 和配置审查记录。",
            }
        ],
        "limitations": ["未生成严格 IIS 或无界证书。"],
    }


def _diagnostic_markdown(
    diagnostic: dict[str, Any],
    result: SolveResult | None,
    synthetic: bool,
) -> str:
    lines = [
        "# 优化失败诊断",
        "",
        f"- 标准状态：`{result.status.value if result else 'pipeline_failure'}`",
        f"- 诊断类型：`{diagnostic['diagnostic_type']}`",
        "- 严格 IIS：否（除非求解器实际返回，否则不伪造）",
        "",
        "## 候选原因",
        "",
    ]
    for item in diagnostic.get("findings", []):
        lines.append(
            f"- `{item.get('kind')}` / `{item.get('subject')}`：{item.get('message')}"
        )
    lines.extend(["", "## 限制", ""])
    lines.extend(f"- {item}" for item in diagnostic.get("limitations", []))
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    return "\n".join(lines)


def _formulation_summary(problem: OptimizationProblem) -> dict[str, Any]:
    return {
        "variable_count": len(problem.variables),
        "integer_variable_count": problem.integer_variable_count,
        "binary_variable_count": problem.binary_variable_count,
        "constraint_count": len(problem.constraints),
        "nonzero_count": problem.nonzero_count,
        "objective_names": [item.name for item in problem.objectives],
        "units": sorted(
            {
                item
                for item in [
                    *[variable.unit for variable in problem.variables],
                    *[objective.unit for objective in problem.objectives],
                    *[constraint.unit for constraint in problem.constraints],
                ]
                if item
            }
        ),
        "sources": sorted(
            {
                *[variable.source for variable in problem.variables],
                *[objective.source for objective in problem.objectives],
                *[constraint.source for constraint in problem.constraints],
            }
        ),
    }


def _manifest_feasibility(report: FeasibilityReport) -> dict[str, Any]:
    return {
        "feasible": report.feasible,
        "maximum_bound_violation": report.maximum_bound_violation,
        "maximum_integrality_violation": report.maximum_integrality_violation,
        "maximum_constraint_violation": report.maximum_constraint_violation,
        "objective_value_recalculated": report.objective_value_recalculated,
        "objective_recalculation_error": report.objective_recalculation_error,
    }


def _experiment_detail(
    *,
    initial: dict[str, Any],
    experiment_id: str,
    problem: OptimizationProblem,
    config: dict[str, Any],
    config_file: str,
    configuration_hash: str,
    data_hash: str,
    baseline: dict[str, Any] | None,
    result: SolveResult | None,
    selection: dict[str, Any] | None,
    report: FeasibilityReport | None,
    output_files: list[dict[str, str]],
    status: str,
    decision_reason: str,
    warnings: list[str],
    error: Exception | None = None,
    diagnostic: dict[str, Any] | None = None,
    sensitivity_completed: bool = False,
) -> dict[str, Any]:
    solver_status = result.status.value if result is not None else "failed"
    return {
        "experiment_id": experiment_id,
        "question_id": problem.question_id,
        "timestamp": initial["timestamp"],
        "model_name": problem.name,
        "baseline_or_candidate": "candidate",
        "code_entry": "python -m cumcm_lab.cli optimization run",
        "code_version": __version__,
        "data_version": data_hash,
        "parameters": config,
        "random_seed": config["baseline"].get("random_seed"),
        "runtime_environment": initial["runtime_environment"],
        "solver": result.solver_name if result is not None else None,
        "status": status,
        "metrics": {
            "objective_value": result.objective_value if result else None,
            "relative_gap": result.relative_gap if result else None,
        },
        "output_files": output_files,
        "selected_for_paper": status == "succeeded",
        "decision_reason": decision_reason,
        "notes": (
            "基于合成测试数据的工程验证结果。"
            if bool(config["data"]["parameters"].get("synthetic", False))
            else "Optimization workflow result."
        ),
        "config_file": config_file,
        "data_hash": data_hash,
        "run_directory": experiment_id,
        "error_type": type(error).__name__ if error else None,
        "error_message": str(error) if error else None,
        "model_results": [],
        "workflow": "optimization",
        "task_type": problem.task_type,
        "model_type": problem.task_type,
        "formulation_version": "1",
        "configuration_hash": configuration_hash,
        "baseline_method": baseline["method"] if baseline else config["baseline"]["method"],
        "configured_baseline_method": config["baseline"]["method"],
        "computation_calls": {
            "feasibility_solve": (baseline or {}).get("recovery_solve_invocations", 0),
            "objective_solve": (selection or {}).get("objective_solve_invocations", 0),
            "infeasibility_diagnostic": (result.metadata if result else {}).get("diagnostic_solve_invocations", 0),
        },
        "solver_requested": config["solver"]["preferred"],
        "solver_used": result.solver_name if result else None,
        "solver_version": result.solver_version if result else None,
        "solver_status_raw": result.raw_status if result else None,
        "solver_status_normalized": solver_status,
        "objective_sense": problem.primary_objective.sense.value,
        "objective_value": result.objective_value if result else None,
        "best_bound": result.best_bound if result else None,
        "absolute_gap": result.absolute_gap if result else None,
        "relative_gap": result.relative_gap if result else None,
        "runtime_seconds": result.runtime_seconds if result else None,
        "variable_count": len(problem.variables),
        "integer_variable_count": problem.integer_variable_count,
        "binary_variable_count": problem.binary_variable_count,
        "constraint_count": len(problem.constraints),
        "nonzero_count": problem.nonzero_count,
        "feasibility_check": report.feasible if report else False,
        "maximum_bound_violation": report.maximum_bound_violation if report else None,
        "maximum_constraint_violation": (
            report.maximum_constraint_violation if report else None
        ),
        "maximum_integrality_violation": (
            report.maximum_integrality_violation if report else None
        ),
        "objective_recalculation_error": (
            report.objective_recalculation_error if report else None
        ),
        "sensitivity_completed": sensitivity_completed,
        "scenario_count": len(config["analysis"].get("scenarios", [])),
        "proven_optimal": result.proven_optimal if result else False,
        "warnings": warnings,
        "solver_capabilities": list(
            (selection or {}).get("capabilities", {}).values()
        ),
        "baseline_result": baseline,
        "feasibility_report": report.to_dict() if report else None,
        "diagnostic": diagnostic,
        "project_state": None,
    }


def run_optimization_pipeline(
    *,
    project: Path,
    config: dict[str, Any],
    config_path: Path,
    independent_validator: Callable[[Path, str], Path] | None = None,
    allow_baseline_recovery: bool = False,
    recovery_source: dict[str, Any] | None = None,
) -> OptimizationRunSummary:
    """Run audit, baseline, exact solve, validation, reporting, and provenance."""
    from .config import build_problem

    project = project.resolve()
    config_path = config_path.resolve()
    if not project.is_dir():
        raise FileNotFoundError(f"Project workspace does not exist: {project}")
    try:
        config_relative = _relative(project, config_path)
    except ValueError as exc:
        raise ValueError(
            "Optimization config must be stored inside the project workspace."
        ) from exc

    problem = build_problem(config)
    synthetic = bool(config["data"]["parameters"].get("synthetic", False))
    configuration_hash = config_sha256(config)
    data_hash, data_manifest_path, _ = _register_inputs(
        project=project,
        config=config,
        config_path=config_path,
    )
    _write_task_and_audit(
        project=project,
        problem=problem,
        config=config,
        prefix=None,
    )
    registry = ExperimentRegistry(
        project / "experiments" / "experiment-registry.csv",
        project / "experiments" / "runs",
    )
    seed = config["baseline"].get("random_seed")
    experiment_id, run_directory = registry.create_pending(
        question_id=problem.question_id,
        config=config,
        config_file=config_relative,
        random_seed=int(seed if seed is not None else 20260726),
        model_name=problem.name,
        code_entry="python -m cumcm_lab.cli optimization run",
        code_version=__version__,
        solver=config["solver"]["preferred"],
        decision_reason="Pending optimization pipeline execution.",
    )
    prefix = f"{experiment_id}-{problem.question_id}"
    _, audit, analysis_paths = _write_task_and_audit(
        project=project,
        problem=problem,
        config=config,
        prefix=prefix,
    )
    initial_detail = json.loads(
        (run_directory / "experiment.json").read_text(encoding="utf-8")
    )
    manifest_path = project / "outputs" / "results-manifest.json"
    state_path = project / "state" / "project-state.yaml"
    manifest_before = manifest_path.read_bytes()
    state_before = state_path.read_bytes()
    reasoning_before = snapshot_reasoning_contract(project, problem.question_id)
    artifacts: list[tuple[Path, str]] = [
        *((path, "other") for path in analysis_paths),
        (data_manifest_path, "data"),
    ]
    result: SolveResult | None = None
    baseline_result: SolveResult | None = None
    baseline_payload: dict[str, Any] | None = None
    selection: dict[str, Any] | None = None
    report: FeasibilityReport | None = None
    diagnostic: dict[str, Any] | None = None
    sensitivity_completed = False
    warnings: list[str] = []
    manifest_changed = False
    state_changed = False
    reasoning_changed = False
    paper_paths: list[Path] = []
    try:
        effective_config_path = run_directory / "effective-config.json"
        capabilities_path = run_directory / "solver-capabilities.json"
        atomic_write_json(effective_config_path, config)
        capabilities = capabilities_as_dict(detect_solver_capabilities())
        atomic_write_json(capabilities_path, capabilities)
        artifacts.extend(
            [(effective_config_path, "other"), (capabilities_path, "log")]
        )
        registry.update(
            experiment_id,
            status="running",
            model_name=problem.name,
            data_version=data_hash,
            metrics={},
            output_files=[_output_record(project, path, kind) for path, kind in artifacts],
            selected_for_paper=False,
            decision_reason="Optimization audit completed; baseline and solver are running.",
            notes=f"configuration_hash={configuration_hash}",
            solver=config["solver"]["preferred"],
        )

        if recovery_source is not None:
            # Reuse the preserved failed attempt as well as its initialization;
            # this is evidence reuse, not a new execution of the obsolete plan.
            old_receipt = copy.deepcopy(recovery_source["record"]["configured_baseline"]["result"])
            old_receipt["status"] = OptimizationStatus(old_receipt["status"])
            configured_baseline = SolveResult(**old_receipt)
        else:
            configured_baseline = run_baseline(problem, config["baseline"])
        baseline_result = configured_baseline
        recovery_record = None
        if not configured_baseline.has_feasible_solution and allow_baseline_recovery:
            configured_path = run_directory / "configured-baseline-result.json"
            atomic_write_json(configured_path, _clean_json(configured_baseline.to_dict()))
            artifacts.append((configured_path, "log"))
            if recovery_source is None:
                baseline_result, recovery_record = recover_feasible_initialization(
                    problem, configured_baseline, config["solver"],
                    time_limit_seconds=config["solver"].get("time_limit_seconds"),
                )
                recovery_record["solver_calls"] = int(recovery_record.get("solve_invocations", 0))
            else:
                # The domain adapter independently validates this completed source
                # experiment before passing it. Bind its bytes and model again here.
                source_id = recovery_source["experiment_id"]
                source_path = resolve_project_file(
                    project, f"experiments/runs/{source_id}/baseline-recovery.json")
                source_bytes = source_path.read_bytes()
                if hashlib.sha256(source_bytes).hexdigest() != recovery_source["sha256"]:
                    raise ValueError("BASELINE_RECOVERY_SOURCE_CHANGED")
                recovery_record = copy.deepcopy(recovery_source["record"])
                if json.loads(source_bytes) != recovery_record:
                    raise ValueError("BASELINE_RECOVERY_SOURCE_RECORD_CHANGED")
                if recovery_record.get("original_problem") != asdict(problem):
                    raise ValueError("BASELINE_RECOVERY_PROBLEM_CHANGED")
                if recovery_record["configured_baseline"]["result"] != configured_baseline.to_dict():
                    raise ValueError("BASELINE_RECOVERY_CONFIGURED_RECORD_CHANGED")
                if recovery_record.get("success") is not True:
                    raise ValueError("BASELINE_RECOVERY_SOURCE_NOT_FEASIBLE")
                restored = copy.deepcopy(recovery_record["initialization_result"])
                restored["status"] = OptimizationStatus(restored["status"])
                baseline_result = SolveResult(**restored)
                report_reuse = validate_solution(
                    problem,
                    baseline_result.values,
                    reported_objective=baseline_result.objective_value,
                    weights=baseline_result.metadata.get("objective_weights"),
                )
                if not report_reuse.feasible:
                    raise ValueError("BASELINE_RECOVERY_REUSE_INFEASIBLE")
                recovery_record["reused_from"] = {"experiment_id": source_id,
                                                  "sha256": recovery_source["sha256"]}
                recovery_record["solver_calls"] = 0
            if baseline_result.status is OptimizationStatus.INFEASIBLE and recovery_source is None:
                # An infeasible zero-objective solve needs a separately checked
                # mathematical certificate, never a placeholder feasible point.
                configured_limit = config["solver"].get("time_limit_seconds")
                certificate_budget = max(0.0, (float(configured_limit) if configured_limit is not None else 30.0)
                                         - float(baseline_result.runtime_seconds or 0.0))
                attempt = generate_linear_infeasibility_certificate(
                    problem, time_limit_seconds=certificate_budget)
                recovery_record["infeasibility_diagnostic"] = attempt
                baseline_result.metadata["diagnostic_solve_invocations"] = attempt.get("solve_invocations", 0)
                if attempt.get("certified") is True:
                    recovery_record["infeasibility_certificate"] = attempt["certificate"]
            recovery_path = run_directory / "baseline-recovery.json"
            atomic_write_json(recovery_path, _clean_json(recovery_record))
            artifacts.append((recovery_path, "log"))
            if not baseline_result.has_feasible_solution:
                # Preserve both attempts before returning a registered failure.
                baseline_path = run_directory / "baseline-result.json"
                atomic_write_json(baseline_path, _clean_json(baseline_result.to_dict()))
                artifacts.append((baseline_path, "log"))
                baseline_payload = _baseline_payload(baseline_result, "feasibility_initialization")
                baseline_payload["recovery_solve_invocations"] = recovery_record["solver_calls"]
                # Preserve the real normalized status even if no certificate is available.
                result = copy.deepcopy(baseline_result)
                solve_path = run_directory / "solver-result.json"
                atomic_write_json(solve_path, _clean_json(result.to_dict()))
                artifacts.append((solve_path, "log"))
                if recovery_record.get("infeasibility_certificate") is not None and independent_validator is not None:
                    verdict_path = run_directory / "scientific-verdict.json"
                    verdict = {"schema_version": 1, "scientific_outcome": "infeasible",
                               "solution_adopted": False, "missing_information": False,
                               "certificate": recovery_record["infeasibility_certificate"],
                               "baseline_valid_for_comparison": False}
                    atomic_write_json(verdict_path, verdict)
                    artifacts.append((verdict_path, "log"))
                    independent_path = independent_validator(project, experiment_id)
                    artifacts.append((independent_path, "log"))
                    output_files = [_output_record(project, path, kind) for path, kind in artifacts if path.exists()]
                    detail = _experiment_detail(
                        initial=initial_detail, experiment_id=experiment_id, problem=problem, config=config,
                        config_file=config_relative, configuration_hash=configuration_hash, data_hash=data_hash,
                        baseline=baseline_payload, result=result, selection=None, report=None,
                        output_files=output_files, status="succeeded",
                        decision_reason="Independent rational certificate proves infeasibility; no solution adopted.",
                        warnings=[])
                    detail.update(scientific_outcome="infeasible", solution_adopted=False, selected_for_paper=False,
                                  project_state="unchanged")
                    registry.write_detail(run_directory, _clean_json(detail))
                    registry.update(experiment_id, status="succeeded", model_name=problem.name, data_version=data_hash,
                                    metrics={"solver_status": "infeasible", "solution_adopted": False},
                                    output_files=output_files, selected_for_paper=False,
                                    decision_reason=detail["decision_reason"],
                                    notes="Certified infeasibility is a scientific outcome, not a feasible solution.",
                                    solver=result.solver_name)
                    return OptimizationRunSummary(experiment_id, problem.question_id, problem.name, "infeasible",
                                                  result.solver_name, False, "unchanged", manifest_path, (), 0)
                raise RuntimeError("baseline recovery failed: " + str(recovery_record.get("failure_reason")))
        baseline_method = ("feasibility_initialization" if recovery_record is not None
                           else config["baseline"]["method"])
        baseline_payload = _baseline_payload(baseline_result, baseline_method)
        if recovery_record is not None:
            baseline_payload["recovery_solve_invocations"] = recovery_record["solver_calls"]
            baseline_payload["configured_baseline"] = {
                "method": config["baseline"]["method"], "feasible": False,
                "objective_value": None, "valid_for_comparison": False,
                "evidence": _relative(project, configured_path),
                "recovery_evidence": _relative(project, recovery_path),
                "recovery_solve_invocations": recovery_record["solver_calls"],
            }
        baseline_path = run_directory / "baseline-result.json"
        atomic_write_json(baseline_path, _clean_json(baseline_result.to_dict()))
        artifacts.append((baseline_path, "log"))
        warnings.extend(baseline_result.warnings)

        if recovery_record is not None and config["solver"]["preferred"] == "baseline":
            # A baseline capability adopts the recovered feasible point. Re-running
            # the configured baseline would simply reproduce the old violation.
            result = copy.deepcopy(baseline_result)
            selection = {"requested": "baseline", "selected": "feasibility_initialization",
                         "solver_used": result.solver_name, "status": result.status.value,
                         "reason": "configured baseline infeasible; independently checked initialization",
                         "fallback_used": False, "objective_solve_invocations": 0}
        else:
            solver_config = {**config["solver"], "baseline": config["baseline"]}
            preflight = None
            if recovery_record is not None:
                preflight = select_solver(problem, solver_config, detect_solver_capabilities()).to_dict()
                if preflight["selected"] != "baseline":
                    solver_config.update(preferred=preflight["selected"], allow_fallback=False)
            if preflight is not None and preflight["selected"] == "baseline":
                result = unavailable_result("baseline", "Known infeasible configured baseline fallback is forbidden.")
                selection = {**preflight, "solver_used": result.solver_name,
                             "status": result.status.value, "objective_solve_invocations": 0}
            else:
                result, selection = solve(problem, solver_config)
                selection["objective_solve_invocations"] = int(selection.get("selected") != "baseline")
            if preflight is not None:
                selection["recovery_preflight_selection"] = preflight
                selection["requested"] = config["solver"]["preferred"]
                selection["effective_solver_config"] = solver_config
        result_path = run_directory / "solver-result.json"
        selection_path = run_directory / "solver-selection.json"
        atomic_write_json(result_path, _clean_json(result.to_dict()))
        atomic_write_json(selection_path, selection)
        artifacts.extend([(result_path, "log"), (selection_path, "log")])
        warnings.extend(result.warnings)
        if not result.has_feasible_solution:
            diagnostic = _failure_diagnostic(problem, result)
            diagnostic_json = project / "analysis" / f"{prefix}-diagnostic.json"
            diagnostic_md = project / "analysis" / f"{prefix}-diagnostic.md"
            atomic_write_json(diagnostic_json, diagnostic)
            _write_markdown(
                diagnostic_md,
                _diagnostic_markdown(diagnostic, result, synthetic),
            )
            artifacts.extend([(diagnostic_json, "log"), (diagnostic_md, "log")])
            raise RuntimeError(
                f"solver returned {result.status.value}; no feasible solution may "
                "enter the result manifest"
            )

        report = validate_solution(
            problem,
            result.values,
            reported_objective=result.objective_value,
            weights=result.metadata.get("objective_weights"),
        )
        validation_path = run_directory / "independent-validation.json"
        atomic_write_json(validation_path, _clean_json(report.to_dict()))
        artifacts.append((validation_path, "log"))
        if not report.feasible:
            raise RuntimeError(
                "independent feasibility, integrality, or objective check failed"
            )
        if result.proven_optimal and result.status is not OptimizationStatus.OPTIMAL:
            raise RuntimeError(
                "solver result marks proven_optimal outside normalized optimal status"
            )
        if (
            result.status is OptimizationStatus.TIME_LIMIT
            and result.relative_gap is None
        ):
            raise RuntimeError(
                "time-limit result lacks a relative gap and cannot enter the manifest"
            )
        if (
            not baseline_result.has_feasible_solution
            or baseline_result.objective_value is None
        ):
            raise RuntimeError(
                "the configured baseline did not pass independent feasibility "
                "validation with a registered objective value"
            )

        decision_path = (
            project / "outputs" / "tables" / f"{prefix}-decision-variables.csv"
        )
        constraint_path = (
            project / "outputs" / "tables" / f"{prefix}-constraint-check.csv"
        )
        comparison_path = (
            project / "outputs" / "tables" / f"{prefix}-baseline-comparison.csv"
        )
        feasibility_path = (
            project / "analysis" / f"{prefix}-feasibility-report.md"
        )
        write_decision_variables(
            problem=problem,
            result=result,
            path=decision_path,
            experiment_id=experiment_id,
        )
        write_constraint_checks(
            report=report,
            result=result,
            path=constraint_path,
            experiment_id=experiment_id,
            question_id=problem.question_id,
        )
        write_baseline_comparison(
            result=result,
            baseline=baseline_payload,
            path=comparison_path,
            experiment_id=experiment_id,
            question_id=problem.question_id,
            objective_sense=problem.primary_objective.sense.value,
        )
        write_feasibility_report(
            problem=problem,
            result=result,
            report=report,
            path=feasibility_path,
            synthetic=synthetic,
        )
        artifacts.extend(
            [
                (decision_path, "table"),
                (constraint_path, "table"),
                (comparison_path, "table"),
                (feasibility_path, "log"),
            ]
        )

        requested, rhs, objective, analysis_warnings = _sensitivity_requests(config)
        warnings.extend(analysis_warnings)
        sensitivity_rows: list[dict[str, Any]] = []
        sensitivity_files: list[Path] = []
        if requested:
            sensitivity_rows = run_sensitivity(
                problem,
                config["solver"],
                rhs_perturbations=rhs,
                objective_perturbations=objective,
            )
            sensitivity_path = (
                project / "outputs" / "tables" / f"{prefix}-sensitivity.csv"
            )
            write_sensitivity_rows(sensitivity_path, sensitivity_rows)
            sensitivity_files.append(sensitivity_path)
            artifacts.append((sensitivity_path, "table"))
            sensitivity_completed = True

        scenario_rows = _scenario_rows(
            problem,
            config["solver"],
            config["analysis"].get("scenarios", []),
        )
        scenario_files: list[Path] = []
        if scenario_rows:
            scenario_path = (
                project / "outputs" / "tables" / f"{prefix}-scenarios.csv"
            )
            write_sensitivity_rows(scenario_path, scenario_rows)
            scenario_files.append(scenario_path)
            artifacts.append((scenario_path, "table"))
        if (
            config["output"].get("update_state", True)
            and not sensitivity_rows
            and not scenario_rows
        ):
            raise RuntimeError(
                "VALIDATED requires at least one executed sensitivity or "
                "scenario analysis."
            )
        sensitivity_report_path = (
            project / "analysis" / f"{prefix}-sensitivity-report.md"
        )
        _write_markdown(
            sensitivity_report_path,
            _sensitivity_markdown(
                sensitivity_rows,
                scenario_rows,
                analysis_warnings,
                synthetic,
            ),
        )
        artifacts.append((sensitivity_report_path, "log"))

        figure_paths = generate_optimization_figures(
            result=result,
            report=report,
            output_directory=project / "outputs" / "figures",
            prefix=prefix,
            sensitivity_rows=sensitivity_rows,
            scenario_rows=scenario_rows,
            baseline=baseline_payload,
            problem=problem,
        )
        artifacts.extend((path, "figure") for path in figure_paths)

        comparison = _baseline_comparison(
            problem=problem,
            baseline=baseline_payload,
            result=result,
        )
        key_decisions = [
            {
                "variable": variable.name,
                "value": float(result.values[variable.name]),
                "unit": variable.unit,
                "meaning": variable.meaning,
            }
            for variable in problem.variables
            if variable.include_in_paper and abs(result.values[variable.name]) > 1e-10
        ][:30]
        binding_constraints = [
            {
                "constraint": str(item["name"]),
                "slack": float(item["slack"]),
                "unit": item.get("unit"),
                "dual_value": result.dual_values.get(str(item["name"])),
            }
            for item in report.constraint_checks
            if item.get("binding")
        ][:50]
        limitations = [
            "The mathematical formulation remains conditional on configured data, "
            "units, and assumptions.",
            "Baseline quality does not establish global optimality.",
            "Sensitivity conclusions apply only to explicitly executed perturbations.",
        ]
        if not result.proven_optimal:
            limitations.append(
                "The returned feasible solution was not proven globally optimal."
            )
        if problem.has_integer_variables:
            limitations.append(
                "Continuous-LP shadow-price interpretations are not applied to this integer model."
            )
        limitations.extend(warnings)
        solve_payload = result.to_dict()
        solve_payload["requested_solver"] = config["solver"]["preferred"]
        validation_files = [
            constraint_path,
            feasibility_path,
            validation_path,
            result_path,
            analysis_paths[2],
            sensitivity_report_path,
        ]
        constraint_ids = [constraint.name for constraint in problem.constraints]
        reasoning_contract = build_minimal_reasoning_contract(
            question_id=problem.question_id,
            source_experiment=experiment_id,
            problem_type="OPTIMIZATION",
            required_capability="OPTIMIZATION",
            objective_statement=(
                f"{problem.primary_objective.sense.value} the registered objective "
                f"{problem.primary_objective.name}"
            ),
            objective_source_ref=config_relative,
            objective_model_mapping="solver-objective-and-decision-output",
            selected_model_id=problem.name,
            model_class="OPTIMIZATION",
            candidate_model_ids=[
                problem.name,
                f"baseline:{baseline_payload['method']}",
            ],
            baseline_model_id=f"baseline:{baseline_payload['method']}",
            selection_evidence_refs=[
                _relative(project, selection_path),
                _relative(project, comparison_path),
            ],
            validation_methods=[
                "BASELINE_COMPARISON",
                "INDEPENDENT_FEASIBILITY",
                "OBJECTIVE_RECALCULATION",
            ],
            validation_evidence_refs=[
                _relative(project, comparison_path),
                _relative(project, validation_path),
                _relative(project, constraint_path),
                _relative(project, feasibility_path),
            ],
            interpretation_statement=(
                "the registered variables, objective, constraints, units, and solver "
                "configuration define the optimization task"
            ),
            interpretation_evidence_refs=[config_relative, _relative(project, analysis_paths[0])],
            data_requirements=[variable.name for variable in problem.variables],
            hard_constraints=[
                {"constraint_id": constraint_id, "status": "IMPLEMENTED"}
                for constraint_id in constraint_ids
            ],
            optimization={
                "applicable": True,
                "objective_alignment": "ALIGNED",
                "implemented_constraint_ids": constraint_ids,
                "method_class": result.solver_name,
                "certificate": (
                    "PROVEN_OPTIMAL" if result.proven_optimal else "FEASIBLE_ONLY"
                ),
                "solver_converged": result.status
                in {OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE},
                "engineering_feasibility": "PASSED" if report.feasible else "FAILED",
                "evidence_refs": [
                    _relative(project, validation_path),
                    _relative(project, constraint_path),
                ],
            },
            units={
                "applicable": any(variable.unit for variable in problem.variables),
                "status": "CONSISTENT",
                "checks": [
                    {"quantity": variable.name, "unit": variable.unit}
                    for variable in problem.variables
                    if variable.unit
                ],
            },
        )
        if independent_validator is not None:
            independent_path = independent_validator(project, experiment_id)
            artifacts.append((independent_path, "log"))
            validation_files.append(independent_path)

        reasoning_path = write_reasoning_contract(project, reasoning_contract)
        reasoning_changed = True
        artifacts.append((reasoning_path, "other"))
        manifest, _ = update_optimization_manifest(
            project=project,
            question_id=problem.question_id,
            experiment_id=experiment_id,
            selected_model=problem.name,
            task_type=problem.task_type,
            objective_sense=problem.primary_objective.sense.value,
            solve_result=solve_payload,
            baseline_comparison=comparison,
            formulation_summary=_formulation_summary(problem),
            feasibility=_manifest_feasibility(report),
            decision_variables=decision_path,
            constraint_checks=constraint_path,
            comparison_table=comparison_path,
            figures=figure_paths,
            validation_files=validation_files,
            sensitivity_files=sensitivity_files,
            scenario_files=scenario_files,
            key_decisions=key_decisions,
            binding_constraints=binding_constraints,
            limitations=list(dict.fromkeys(limitations)),
        )
        manifest_changed = True

        if config["output"].get("render_paper", True):
            paper_paths = render_optimization_fragments(
                manifest_path=manifest_path,
                question_id=problem.question_id,
                output_directory=project / "paper" / "generated",
                review_directory=project / "review",
                synthetic=synthetic,
            )
            artifacts.extend(
                (path, "log" if path.parent.name == "review" else "other")
                for path in paper_paths
            )

        evidence = {
            "PROBLEM_PARSED": [
                _relative(project, analysis_paths[0]),
                _relative(project, analysis_paths[1]),
                config_relative,
            ],
            "DATA_AUDITED": [
                _relative(project, analysis_paths[2]),
                _relative(project, analysis_paths[3]),
                _relative(project, data_manifest_path),
            ],
            "BASELINE_READY": [_relative(project, baseline_path)],
            "MODEL_SELECTED": [
                _relative(project, selection_path),
                _relative(project, comparison_path),
                _relative(project, reasoning_path),
            ],
            "IMPLEMENTED": [
                _relative(project, result_path),
                _relative(project, decision_path),
                _relative(project, constraint_path),
                _relative(project, run_directory / "experiment.json"),
            ],
            "VALIDATED": [
                _relative(project, validation_path),
                _relative(project, feasibility_path),
                _relative(project, sensitivity_report_path),
                _relative(project, reasoning_path),
                *[
                    _relative(project, path)
                    for path in [*sensitivity_files, *scenario_files]
                ],
                _relative(project, manifest_path),
            ],
        }
        project_state = (
            advance_state(
                project=project,
                target="VALIDATED",
                evidence=evidence,
                actor="cumcm_lab.optimization.pipeline",
                reason=(
                    "Optimization pipeline completed solver-independent feasibility, "
                    "objective, provenance, and result-manifest checks."
                ),
            )
            if config["output"].get("update_state", True)
            else json.loads(state_path.read_text(encoding="utf-8"))["current_state"]
        )
        state_changed = state_path.read_bytes() != state_before

        run_summary_path = run_directory / "run-summary.json"
        atomic_write_json(
            run_summary_path,
            {
                "status": "succeeded",
                "experiment_id": experiment_id,
                "question_id": problem.question_id,
                "solver_requested": config["solver"]["preferred"],
                "solver_used": result.solver_name,
                "solver_status": result.status.value,
                "objective_value": result.objective_value,
                "proven_optimal": result.proven_optimal,
                "best_bound": result.best_bound,
                "relative_gap": result.relative_gap,
                "feasible": report.feasible,
                "project_state": project_state,
                "manifest": _relative(project, manifest_path),
                "paper_paths": [_relative(project, path) for path in paper_paths],
                "warning_count": len(set(warnings)),
                "synthetic_engineering_validation": synthetic,
            },
        )
        artifacts.append((run_summary_path, "log"))
        output_files = [
            _output_record(project, path, kind)
            for path, kind in artifacts
            if path.exists()
        ]
        detail = _experiment_detail(
            initial=initial_detail,
            experiment_id=experiment_id,
            problem=problem,
            config=config,
            config_file=config_relative,
            configuration_hash=configuration_hash,
            data_hash=data_hash,
            baseline=baseline_payload,
            result=result,
            selection=selection,
            report=report,
            output_files=output_files,
            status="succeeded",
            decision_reason=(
                f"Selected {result.solver_name}; independently feasible "
                f"{result.status.value} solution registered."
            ),
            warnings=list(dict.fromkeys(warnings)),
            sensitivity_completed=sensitivity_completed,
        )
        detail["project_state"] = project_state
        registry.write_detail(run_directory, _clean_json(detail))
        registry.update(
            experiment_id,
            status="succeeded",
            model_name=problem.name,
            data_version=data_hash,
            metrics={
                "objective_value": result.objective_value,
                "solution_status": result.status.value,
                "proven_optimal": result.proven_optimal,
                "relative_gap": result.relative_gap,
                "maximum_constraint_violation": report.maximum_constraint_violation,
                "maximum_integrality_violation": report.maximum_integrality_violation,
            },
            output_files=output_files,
            selected_for_paper=True,
            decision_reason=detail["decision_reason"],
            notes=f"configuration_hash={configuration_hash}; state={project_state}",
            solver=result.solver_name,
        )
        return OptimizationRunSummary(
            experiment_id=experiment_id,
            question_id=problem.question_id,
            selected_model=problem.name,
            solution_status=result.status.value,
            solver_used=result.solver_name,
            proven_optimal=result.proven_optimal,
            project_state=project_state,
            manifest_path=manifest_path,
            paper_paths=tuple(paper_paths),
            warning_count=len(set(warnings)),
        )
    except Exception as exc:
        if manifest_changed:
            manifest_path.write_bytes(manifest_before)
        if state_changed:
            state_path.write_bytes(state_before)
        if reasoning_changed:
            restore_reasoning_contract(
                project,
                problem.question_id,
                reasoning_before,
            )
        if diagnostic is None:
            diagnostic = _failure_diagnostic(problem, result)
            diagnostic_json = project / "analysis" / f"{prefix}-diagnostic.json"
            diagnostic_md = project / "analysis" / f"{prefix}-diagnostic.md"
            atomic_write_json(diagnostic_json, diagnostic)
            _write_markdown(
                diagnostic_md,
                _diagnostic_markdown(diagnostic, result, synthetic),
            )
            artifacts.extend([(diagnostic_json, "log"), (diagnostic_md, "log")])
        error_path = run_directory / "error.log"
        error_path.write_text(traceback.format_exc(), encoding="utf-8")
        artifacts.append((error_path, "log"))
        failure_summary_path = run_directory / "run-summary.json"
        atomic_write_json(
            failure_summary_path,
            {
                "status": "failed",
                "experiment_id": experiment_id,
                "question_id": problem.question_id,
                "solver_requested": config["solver"]["preferred"],
                "solver_used": result.solver_name if result else None,
                "solver_status": result.status.value if result else "failed",
                "objective_value": result.objective_value if result else None,
                "proven_optimal": result.proven_optimal if result else False,
                "feasible": report.feasible if report else False,
                "manifest_updated": False,
                "state_updated": False,
                "error_type": type(exc).__name__,
                "error_message": str(exc),
                "synthetic_engineering_validation": synthetic,
            },
        )
        artifacts.append((failure_summary_path, "log"))
        output_files = [
            _output_record(project, path, kind)
            for path, kind in artifacts
            if path.exists()
        ]
        warnings.append(str(exc))
        detail = _experiment_detail(
            initial=initial_detail,
            experiment_id=experiment_id,
            problem=problem,
            config=config,
            config_file=config_relative,
            configuration_hash=configuration_hash,
            data_hash=data_hash,
            baseline=baseline_payload,
            result=result,
            selection=selection,
            report=report,
            output_files=output_files,
            status="failed",
            decision_reason=(
                "Optimization result was not registered because the solver or "
                "independent validation did not produce an admissible feasible result."
            ),
            warnings=list(dict.fromkeys(warnings)),
            error=exc,
            diagnostic=diagnostic,
            sensitivity_completed=sensitivity_completed,
        )
        detail.pop("project_state", None)
        registry.write_detail(run_directory, _clean_json(detail))
        registry.update(
            experiment_id,
            status="failed",
            model_name=problem.name,
            data_version=data_hash,
            metrics={
                "solver_status": result.status.value if result else "failed",
                "objective_value": result.objective_value if result else None,
            },
            output_files=output_files,
            selected_for_paper=False,
            decision_reason=detail["decision_reason"],
            notes=f"{type(exc).__name__}: {exc}",
            solver=result.solver_name if result else config["solver"]["preferred"],
        )
        raise OptimizationPipelineError(experiment_id, str(exc)) from exc
