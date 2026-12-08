"""Traceable tables and figures for optimization experiments."""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Any, Sequence

from ..optimization.problem import OptimizationProblem
from ..optimization.types import FeasibilityReport, SolveResult


def _write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)
    return path


def write_decision_variables(
    *,
    problem: OptimizationProblem,
    result: SolveResult,
    path: Path,
    experiment_id: str,
) -> Path:
    """Write every decision variable with domain, bounds, meaning, and provenance."""
    rows = [
        {
            "experiment_id": experiment_id,
            "question_id": problem.question_id,
            "variable": variable.name,
            "symbol": variable.symbol or "",
            "index": variable.index or "",
            "value": result.values[variable.name],
            "type": variable.variable_type.value,
            "lower_bound": variable.lower_bound,
            "upper_bound": variable.upper_bound,
            "unit": variable.unit or "",
            "meaning": variable.meaning,
            "source": variable.source,
        }
        for variable in problem.variables
    ]
    return _write_csv(
        path,
        [
            "experiment_id",
            "question_id",
            "variable",
            "symbol",
            "index",
            "value",
            "type",
            "lower_bound",
            "upper_bound",
            "unit",
            "meaning",
            "source",
        ],
        rows,
    )


def write_constraint_checks(
    *,
    report: FeasibilityReport,
    result: SolveResult,
    path: Path,
    experiment_id: str,
    question_id: str,
) -> Path:
    """Write independent residual checks, adding real duals only when available."""
    rows = []
    for check in report.constraint_checks:
        row = {
            "experiment_id": experiment_id,
            "question_id": question_id,
            **check,
            "dual_value": result.dual_values.get(str(check["name"]), ""),
        }
        rows.append(row)
    return _write_csv(
        path,
        [
            "experiment_id",
            "question_id",
            "name",
            "sense",
            "lhs",
            "rhs",
            "slack",
            "violation",
            "hard",
            "binding",
            "passed",
            "unit",
            "dual_value",
        ],
        rows,
    )


def write_baseline_comparison(
    *,
    result: SolveResult,
    baseline: dict[str, Any],
    path: Path,
    experiment_id: str,
    question_id: str,
    objective_sense: str,
) -> Path:
    """Write an honest baseline-versus-solver comparison."""
    solver_value = result.objective_value
    baseline_value = baseline.get("objective_value")
    improvement: float | None = None
    if (
        solver_value is not None
        and baseline_value is not None
        and abs(float(baseline_value)) > 1e-12
    ):
        direction = 1.0 if objective_sense == "minimize" else -1.0
        improvement = (
            direction * float(baseline_value - solver_value) / abs(float(baseline_value))
        )
    row = {
        "experiment_id": experiment_id,
        "question_id": question_id,
        "baseline_method": baseline.get("method", "unknown"),
        "baseline_feasible": bool(baseline.get("feasible", False)),
        "baseline_objective": baseline_value,
        "solver": result.solver_name,
        "solution_status": result.status.value,
        "solver_objective": solver_value,
        "objective_sense": objective_sense,
        "relative_improvement": improvement,
        "proven_optimal": result.proven_optimal,
        "relative_gap": result.relative_gap,
    }
    return _write_csv(path, list(row), [row])


def write_sensitivity_rows(path: Path, rows: Sequence[dict[str, Any]]) -> Path:
    """Write sensitivity/scenario records using a stable superset of keys."""
    records = [dict(row) for row in rows]
    fieldnames: list[str] = []
    for row in records:
        for key in row:
            if key not in fieldnames:
                fieldnames.append(key)
    if not fieldnames:
        fieldnames = ["analysis_status"]
        records = [{"analysis_status": "not_requested"}]
    return _write_csv(path, fieldnames, records)


def write_feasibility_report(
    *,
    problem: OptimizationProblem,
    result: SolveResult,
    report: FeasibilityReport,
    path: Path,
    synthetic: bool,
) -> Path:
    """Write a readable verification report grounded in the independent checker."""
    lines = [
        f"# {problem.question_id} 优化可行性报告",
        "",
        f"- 求解器标准状态：`{result.status.value}`",
        f"- 是否存在求解器返回的可行解：`{result.has_feasible_solution}`",
        f"- 独立硬约束检查是否通过：`{report.feasible}`",
        f"- 最大边界违反量：{report.maximum_bound_violation:.8g}",
        f"- 最大整数性违反量：{report.maximum_integrality_violation:.8g}",
        f"- 最大约束违反量：{report.maximum_constraint_violation:.8g}",
        f"- 目标重算值：{report.objective_value_recalculated}",
        f"- 目标重算误差：{report.objective_recalculation_error}",
        "",
        "## 紧约束",
        "",
    ]
    binding = [item for item in report.constraint_checks if item.get("binding")]
    lines.extend(
        f"- `{item['name']}`：slack={float(item['slack']):.8g}" for item in binding
    )
    if not binding:
        lines.append("- 在当前容差下未识别到紧约束。")
    if synthetic:
        lines.extend(["", "> 基于合成测试数据的工程验证结果。"])
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def generate_optimization_figures(
    *,
    result: SolveResult,
    report: FeasibilityReport,
    output_directory: Path,
    prefix: str,
    sensitivity_rows: Sequence[dict[str, Any]] | None = None,
    scenario_rows: Sequence[dict[str, Any]] | None = None,
    baseline: dict[str, Any] | None = None,
    problem: OptimizationProblem | None = None,
) -> list[Path]:
    """Generate generic comparison, feasibility, sensitivity, and structure figures."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output_directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []

    items = sorted(result.values.items(), key=lambda item: abs(item[1]), reverse=True)[:24]
    decision_path = output_directory / f"{prefix}-decision-variables.png"
    plt.figure(figsize=(max(7.0, len(items) * 0.38), 4.6))
    plt.bar([name for name, _ in items], [value for _, value in items], color="#4c78a8")
    plt.title("Decision-variable values")
    plt.ylabel("Value")
    plt.xticks(rotation=45, ha="right")
    plt.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    plt.savefig(decision_path, dpi=180, bbox_inches="tight")
    plt.close()
    paths.append(decision_path)

    checks = report.constraint_checks[:30]
    slack_path = output_directory / f"{prefix}-constraint-slacks.png"
    plt.figure(figsize=(max(7.0, len(checks) * 0.38), 4.6))
    plt.bar(
        [str(item["name"]) for item in checks],
        [float(item["slack"]) for item in checks],
        color=["#e45756" if float(item["slack"]) < 0 else "#72b7b2" for item in checks],
    )
    plt.axhline(0.0, color="black", linewidth=0.8)
    plt.title("Constraint slack (negative indicates violation)")
    plt.ylabel("Slack")
    plt.xticks(rotation=45, ha="right")
    plt.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    plt.savefig(slack_path, dpi=180, bbox_inches="tight")
    plt.close()
    paths.append(slack_path)

    utilization_path = output_directory / f"{prefix}-constraint-utilization.png"
    utilization: list[float] = []
    for item in checks:
        rhs = float(item["rhs"])
        lhs = float(item["lhs"])
        utilization.append(
            abs(lhs / rhs) if abs(rhs) > 1e-12 else (0.0 if abs(lhs) <= 1e-12 else math.nan)
        )
    plt.figure(figsize=(max(7.0, len(checks) * 0.38), 4.6))
    plt.bar(
        [str(item["name"]) for item in checks],
        utilization,
        color="#54a24b",
    )
    plt.axhline(1.0, color="black", linewidth=0.8, linestyle="--")
    plt.title("Constraint utilization (absolute LHS/RHS)")
    plt.ylabel("Utilization ratio")
    plt.xticks(rotation=45, ha="right")
    plt.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    plt.savefig(utilization_path, dpi=180, bbox_inches="tight")
    plt.close()
    paths.append(utilization_path)

    baseline_value = (baseline or {}).get("objective_value")
    if baseline_value is not None and result.objective_value is not None:
        comparison_path = output_directory / f"{prefix}-baseline-comparison.png"
        plt.figure(figsize=(6.8, 4.6))
        plt.bar(
            ["Feasible baseline", "Solver result"],
            [float(baseline_value), float(result.objective_value)],
            color=["#b9b9b9", "#4c78a8"],
        )
        plt.title("Baseline and solver objective comparison")
        plt.ylabel("Objective value")
        plt.grid(axis="y", alpha=0.25)
        plt.tight_layout()
        plt.savefig(comparison_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(comparison_path)

    objective_path = output_directory / f"{prefix}-objective-summary.png"
    labels = ["Incumbent"]
    objective_values = [float(result.objective_value or 0.0)]
    if result.best_bound is not None:
        labels.append("Best bound")
        objective_values.append(float(result.best_bound))
    plt.figure(figsize=(6.8, 4.6))
    plt.bar(labels, objective_values, color=["#4c78a8", "#f58518"][: len(labels)])
    plt.title(f"Objective summary: {result.status.value}")
    plt.ylabel("Objective value")
    plt.grid(axis="y", alpha=0.25)
    plt.tight_layout()
    plt.savefig(objective_path, dpi=180, bbox_inches="tight")
    plt.close()
    paths.append(objective_path)

    sensitivity = [
        row
        for row in (sensitivity_rows or [])
        if row.get("objective_value") is not None
        and row.get("analysis_type") != "scenario"
    ]
    if sensitivity:
        sensitivity_path = output_directory / f"{prefix}-sensitivity.png"
        plt.figure(figsize=(7.5, 4.6))
        plt.plot(
            range(len(sensitivity)),
            [float(row["objective_value"]) for row in sensitivity],
            marker="o",
            color="#f58518",
        )
        plt.xticks(
            range(len(sensitivity)),
            [
                str(row.get("scenario") or row.get("label") or index)
                for index, row in enumerate(sensitivity)
            ],
            rotation=35,
            ha="right",
        )
        plt.title("Sensitivity objective values")
        plt.ylabel("Objective value")
        plt.grid(alpha=0.25)
        plt.tight_layout()
        plt.savefig(sensitivity_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(sensitivity_path)

    scenarios = [
        row
        for row in (scenario_rows or [])
        if row.get("objective_value") is not None
    ]
    if scenarios:
        scenario_path = output_directory / f"{prefix}-scenario-comparison.png"
        plt.figure(figsize=(7.5, 4.6))
        plt.bar(
            [str(row.get("scenario", index)) for index, row in enumerate(scenarios)],
            [float(row["objective_value"]) for row in scenarios],
            color="#eeca3b",
        )
        plt.title("Configured scenario objective comparison")
        plt.ylabel("Objective value")
        plt.xticks(rotation=30, ha="right")
        plt.grid(axis="y", alpha=0.25)
        plt.tight_layout()
        plt.savefig(scenario_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(scenario_path)
    if problem is not None:
        paths.extend(
            generate_structure_figures(
                problem=problem,
                result=result,
                output_directory=output_directory,
                prefix=prefix,
            )
        )
    return paths


def generate_pareto_figure(
    *,
    rows: Sequence[dict[str, Any]],
    objective_names: Sequence[str],
    output_directory: Path,
    prefix: str,
) -> Path:
    """Plot a two-objective Pareto result set from actual objective records."""
    if len(objective_names) != 2:
        raise ValueError("The first Pareto plot supports exactly two objectives.")
    points = [
        row
        for row in rows
        if isinstance(row.get("objective_values"), dict)
        and all(name in row["objective_values"] for name in objective_names)
    ]
    if not points:
        raise ValueError("No feasible objective-value pairs are available for plotting.")
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    path = output_directory / f"{prefix}-pareto.png"
    output_directory.mkdir(parents=True, exist_ok=True)
    colors = [
        "#e45756" if row.get("non_dominated") else "#b9b9b9" for row in points
    ]
    plt.figure(figsize=(6.6, 5.0))
    plt.scatter(
        [float(row["objective_values"][objective_names[0]]) for row in points],
        [float(row["objective_values"][objective_names[1]]) for row in points],
        c=colors,
        s=45,
    )
    plt.xlabel(objective_names[0])
    plt.ylabel(objective_names[1])
    plt.title("Objective trade-offs (red = non-dominated)")
    plt.grid(alpha=0.25)
    plt.tight_layout()
    plt.savefig(path, dpi=180, bbox_inches="tight")
    plt.close()
    return path


def _indexed_matrix(
    values: dict[str, float],
    pattern: str,
) -> tuple[list[list[float]], int, int] | None:
    matched: list[tuple[int, int, float]] = []
    for name, value in values.items():
        found = re.fullmatch(pattern, name)
        if found:
            matched.append((int(found.group(1)), int(found.group(2)), float(value)))
    if not matched:
        return None
    rows = max(item[0] for item in matched) + 1
    columns = max(item[1] for item in matched) + 1
    matrix = [[0.0 for _ in range(columns)] for _ in range(rows)]
    for row, column, value in matched:
        matrix[row][column] = value
    return matrix, rows, columns


def generate_structure_figures(
    *,
    problem: OptimizationProblem,
    result: SolveResult,
    output_directory: Path,
    prefix: str,
) -> list[Path]:
    """Generate verification-oriented figures for supported classic structures."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    output_directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    patterns = {
        "assignment": r"x_a(\d+)_t(\d+)",
        "transportation": r"x_o(\d+)_d(\d+)",
        "facility_location": r"x_f(\d+)_c(\d+)",
    }
    pattern = patterns.get(problem.task_type)
    indexed = _indexed_matrix(result.values, pattern) if pattern else None
    if indexed is not None:
        matrix, rows, columns = indexed
        matrix_path = output_directory / f"{prefix}-{problem.task_type}-matrix.png"
        plt.figure(figsize=(max(5.5, columns * 0.7), max(4.2, rows * 0.55)))
        image = plt.imshow(matrix, cmap="Blues", aspect="auto")
        plt.colorbar(image, label="Decision value")
        for i in range(rows):
            for j in range(columns):
                plt.text(j, i, f"{matrix[i][j]:.3g}", ha="center", va="center")
        plt.xlabel("Task / destination / client")
        plt.ylabel("Agent / origin / facility")
        plt.title(f"{problem.task_type.replace('_', ' ').title()} decision matrix")
        plt.tight_layout()
        plt.savefig(matrix_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(matrix_path)

        totals_path = output_directory / f"{prefix}-{problem.task_type}-totals.png"
        row_totals = [sum(row) for row in matrix]
        column_totals = [
            sum(matrix[i][j] for i in range(rows)) for j in range(columns)
        ]
        plt.figure(figsize=(7.2, 4.6))
        positions = list(range(max(rows, columns)))
        plt.bar(
            [position - 0.18 for position in positions[:rows]],
            row_totals,
            width=0.36,
            label="row totals",
        )
        plt.bar(
            [position + 0.18 for position in positions[:columns]],
            column_totals,
            width=0.36,
            label="column totals",
        )
        plt.title(f"{problem.task_type.replace('_', ' ').title()} totals")
        plt.xlabel("Index")
        plt.ylabel("Decision quantity")
        plt.legend()
        plt.grid(axis="y", alpha=0.25)
        plt.tight_layout()
        plt.savefig(totals_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(totals_path)

        relationship_path = (
            output_directory / f"{prefix}-{problem.task_type}-relationships.png"
        )
        plt.figure(figsize=(7.2, max(4.6, max(rows, columns) * 0.55)))
        row_y = [
            0.0 if rows == 1 else 1.0 - 2.0 * index / (rows - 1)
            for index in range(rows)
        ]
        column_y = [
            0.0 if columns == 1 else 1.0 - 2.0 * index / (columns - 1)
            for index in range(columns)
        ]
        for i in range(rows):
            for j in range(columns):
                value = matrix[i][j]
                if abs(value) <= 1e-10:
                    continue
                plt.plot(
                    [-1.0, 1.0],
                    [row_y[i], column_y[j]],
                    linewidth=1.0 + min(5.0, abs(value)),
                    alpha=0.65,
                    color="#e45756",
                )
        plt.scatter([-1.0] * rows, row_y, s=100, color="#4c78a8")
        plt.scatter([1.0] * columns, column_y, s=100, color="#72b7b2")
        for index, y_value in enumerate(row_y):
            plt.text(-1.08, y_value, f"row {index}", ha="right", va="center")
        for index, y_value in enumerate(column_y):
            plt.text(1.08, y_value, f"column {index}", ha="left", va="center")
        plt.title(
            f"{problem.task_type.replace('_', ' ').title()} positive relationships"
        )
        plt.axis("off")
        plt.tight_layout()
        plt.savefig(relationship_path, dpi=180, bbox_inches="tight")
        plt.close()
        paths.append(relationship_path)

        if problem.task_type == "facility_location":
            capacity = [
                float(item) for item in problem.metadata.get("capacities", [])
            ]
            if len(capacity) == rows:
                facility_path = (
                    output_directory / f"{prefix}-facility-capacity-utilization.png"
                )
                opened = [
                    float(result.values.get(f"y_f{index}", 0.0))
                    for index in range(rows)
                ]
                ratios = [
                    0.0 if limit <= 1e-12 else row_totals[index] / limit
                    for index, limit in enumerate(capacity)
                ]
                positions = list(range(rows))
                plt.figure(figsize=(max(6.5, rows * 0.75), 4.6))
                plt.bar(
                    [value - 0.18 for value in positions],
                    opened,
                    width=0.36,
                    label="open indicator",
                )
                plt.bar(
                    [value + 0.18 for value in positions],
                    ratios,
                    width=0.36,
                    label="capacity utilization",
                )
                plt.axhline(1.0, color="black", linewidth=0.8, linestyle="--")
                plt.title("Facility selection and capacity utilization")
                plt.xlabel("Facility index")
                plt.ylabel("Indicator / ratio")
                plt.legend()
                plt.grid(axis="y", alpha=0.25)
                plt.tight_layout()
                plt.savefig(facility_path, dpi=180, bbox_inches="tight")
                plt.close()
                paths.append(facility_path)

    if problem.task_type in {"shortest_path", "min_cost_flow"}:
        arcs = list(problem.metadata.get("arcs", []))
        nodes = list(problem.metadata.get("nodes", []))
        if arcs and nodes:
            network_path = output_directory / f"{prefix}-network-solution.png"
            angles = {
                node: 2.0 * math.pi * index / len(nodes)
                for index, node in enumerate(nodes)
            }
            positions = {
                node: (math.cos(angle), math.sin(angle))
                for node, angle in angles.items()
            }
            plt.figure(figsize=(6.4, 6.0))
            for index, arc in enumerate(arcs):
                left, right = str(arc[0]), str(arc[1])
                value = float(result.values.get(f"x_e{index}", 0.0))
                x_values = [positions[left][0], positions[right][0]]
                y_values = [positions[left][1], positions[right][1]]
                plt.plot(
                    x_values,
                    y_values,
                    color="#e45756" if value > 1e-8 else "#b9b9b9",
                    linewidth=2.8 if value > 1e-8 else 0.8,
                )
            for node, (x_value, y_value) in positions.items():
                plt.scatter([x_value], [y_value], s=120, color="#4c78a8")
                plt.text(x_value, y_value + 0.08, str(node), ha="center")
            plt.title("Network solution (selected arcs highlighted)")
            plt.axis("off")
            plt.tight_layout()
            plt.savefig(network_path, dpi=180, bbox_inches="tight")
            plt.close()
            paths.append(network_path)
    return paths
