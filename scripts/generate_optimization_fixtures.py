"""Generate deterministic synthetic optimization fixtures for engineering tests."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def _variable(
    name: str,
    variable_type: str,
    *,
    upper: float | None,
    meaning: str,
    unit: str = "quantity",
) -> dict[str, Any]:
    return {
        "name": name,
        "symbol": name,
        "index": None,
        "type": variable_type,
        "lower_bound": 0,
        "upper_bound": upper,
        "unit": unit,
        "meaning": meaning,
        "include_in_paper": True,
        "source": "deterministic synthetic fixture",
    }


def _config(
    *,
    question_id: str,
    task_type: str,
    name: str,
    sense: str,
    variables: list[dict[str, Any]],
    objectives: list[dict[str, Any]],
    constraints: list[dict[str, Any]],
    baseline_values: dict[str, float],
    preferred_solver: str = "auto",
    sensitivity: bool | list[dict[str, Any]] = True,
    scenarios: list[dict[str, Any]] | None = None,
    multiobjective: bool | dict[str, Any] = False,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "task": {
            "question_id": question_id,
            "type": task_type,
            "objective_sense": sense,
            "name": name,
        },
        "data": {
            "files": [],
            "parameters": {
                "synthetic": True,
                "fixture_seed": 20260726,
                "decision_maker": "synthetic test planner",
                "decision_scope": "engineering workflow verification only",
            },
            "units": {"quantity": "synthetic unit", "objective": "synthetic score"},
        },
        "variables": variables,
        "objectives": objectives,
        "constraints": {"groups": constraints},
        "solver": {
            "preferred": preferred_solver,
            "time_limit_seconds": 30.0,
            "mip_gap": 0.0,
            "threads": None,
            "allow_fallback": True,
            "allow_commercial": False,
            "enumeration_limit": 200000,
        },
        "baseline": {
            "enabled": True,
            "method": "explicit",
            "random_seed": 20260726,
            "iterations": 1000,
            "values": baseline_values,
        },
        "analysis": {
            "sensitivity": sensitivity,
            "scenarios": scenarios or [],
            "multiobjective": multiobjective,
        },
        "output": {
            "save_solution": True,
            "save_tables": True,
            "save_figures": True,
            "update_manifest": True,
            "render_paper": True,
            "update_state": True,
        },
    }


def fixtures() -> dict[str, dict[str, Any]]:
    """Return seven fixed fixtures with known structural expectations."""
    lp = _config(
        question_id="Q1",
        task_type="linear_programming",
        name="synthetic_linear_production_plan",
        sense="maximize",
        variables=[
            _variable("x_product_a", "continuous", upper=10, meaning="product A output"),
            _variable("x_product_b", "continuous", upper=10, meaning="product B output"),
        ],
        objectives=[
            {
                "name": "total_profit",
                "sense": "maximize",
                "weight": 1.0,
                "unit": "synthetic profit",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x_product_a": 3.0, "x_product_b": 5.0},
                "constant": 0.0,
            }
        ],
        constraints=[
            {
                "name": "resource_one",
                "type": "less_equal",
                "hard": True,
                "rhs": 8.0,
                "unit": "resource unit",
                "meaning": "first synthetic capacity",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x_product_a": 2.0, "x_product_b": 1.0},
            },
            {
                "name": "resource_two",
                "type": "less_equal",
                "hard": True,
                "rhs": 8.0,
                "unit": "resource unit",
                "meaning": "second synthetic capacity",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x_product_a": 1.0, "x_product_b": 2.0},
            },
        ],
        baseline_values={"x_product_a": 0.0, "x_product_b": 0.0},
        preferred_solver="scipy_highs",
        sensitivity=[
            {
                "kind": "constraint_rhs",
                "name": "resource_one",
                "values": [7.2, 8.0, 8.8],
            }
        ],
        scenarios=[
            {"name": "pessimistic", "constraint_rhs": {"resource_two": 7.2}},
            {"name": "baseline", "constraint_rhs": {"resource_two": 8.0}},
            {"name": "optimistic", "constraint_rhs": {"resource_two": 8.8}},
        ],
    )
    knapsack = _config(
        question_id="Q2",
        task_type="knapsack",
        name="synthetic_binary_knapsack",
        sense="maximize",
        variables=[
            _variable(f"select_{index}", "binary", upper=1, meaning=f"select item {index}")
            for index in range(1, 5)
        ],
        objectives=[
            {
                "name": "total_value",
                "sense": "maximize",
                "weight": 1.0,
                "unit": "synthetic value",
                "source": "deterministic synthetic fixture",
                "coefficients": {
                    "select_1": 10.0,
                    "select_2": 7.0,
                    "select_3": 12.0,
                    "select_4": 8.0,
                },
            }
        ],
        constraints=[
            {
                "name": "capacity",
                "type": "less_equal",
                "hard": True,
                "rhs": 10.0,
                "unit": "weight unit",
                "meaning": "synthetic knapsack capacity",
                "source": "deterministic synthetic fixture",
                "coefficients": {
                    "select_1": 4.0,
                    "select_2": 3.0,
                    "select_3": 6.0,
                    "select_4": 5.0,
                },
            }
        ],
        baseline_values={f"select_{index}": 0.0 for index in range(1, 5)},
        preferred_solver="scipy_milp",
        sensitivity=[
            {
                "kind": "constraint_rhs",
                "name": "capacity",
                "values": [9.0, 10.0, 11.0],
            }
        ],
    )
    assignment = _config(
        question_id="Q4",
        task_type="assignment",
        name="synthetic_assignment_with_forbidden_pair",
        sense="minimize",
        variables=[
            {
                **_variable(name, "binary", upper=upper, meaning=meaning),
                "index": "agents_by_tasks",
            }
            for name, upper, meaning in (
                ("x_a_1", 1, "assign agent a to task 1"),
                ("x_a_2", 1, "assign agent a to task 2"),
                ("x_b_1", 0, "forbidden agent b to task 1"),
                ("x_b_2", 1, "assign agent b to task 2"),
            )
        ],
        objectives=[
            {
                "name": "assignment_cost",
                "sense": "minimize",
                "weight": 1.0,
                "unit": "synthetic cost",
                "source": "deterministic synthetic fixture",
                "coefficients": {
                    "x_a_1": 1.0,
                    "x_a_2": 4.0,
                    "x_b_1": 2.0,
                    "x_b_2": 1.0,
                },
            }
        ],
        constraints=[
            {
                "name": "task_1_once",
                "type": "equal",
                "hard": True,
                "rhs": 1.0,
                "coefficients": {"x_a_1": 1.0, "x_b_1": 1.0},
                "unit": "assignment",
                "source": "deterministic synthetic fixture",
            },
            {
                "name": "task_2_once",
                "type": "equal",
                "hard": True,
                "rhs": 1.0,
                "coefficients": {"x_a_2": 1.0, "x_b_2": 1.0},
                "unit": "assignment",
                "source": "deterministic synthetic fixture",
            },
            {
                "name": "agent_a_capacity",
                "type": "less_equal",
                "hard": True,
                "rhs": 1.0,
                "coefficients": {"x_a_1": 1.0, "x_a_2": 1.0},
                "unit": "assignment",
                "source": "deterministic synthetic fixture",
            },
            {
                "name": "agent_b_capacity",
                "type": "less_equal",
                "hard": True,
                "rhs": 1.0,
                "coefficients": {"x_b_1": 1.0, "x_b_2": 1.0},
                "unit": "assignment",
                "source": "deterministic synthetic fixture",
            },
        ],
        baseline_values={"x_a_1": 1.0, "x_a_2": 0.0, "x_b_1": 0.0, "x_b_2": 1.0},
        preferred_solver="enumeration",
    )
    transportation = _config(
        question_id="Q5",
        task_type="transportation",
        name="synthetic_balanced_transportation",
        sense="minimize",
        variables=[
            _variable(name, "continuous", upper=5, meaning=f"shipment {name}")
            for name in ("x_00", "x_01", "x_10", "x_11")
        ],
        objectives=[
            {
                "name": "transport_cost",
                "sense": "minimize",
                "weight": 1.0,
                "unit": "synthetic cost",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x_00": 1.0, "x_01": 3.0, "x_10": 2.0, "x_11": 1.0},
            }
        ],
        constraints=[
            {
                "name": name,
                "type": "equal",
                "hard": True,
                "rhs": rhs,
                "coefficients": coefficients,
                "unit": "quantity",
                "source": "deterministic synthetic fixture",
            }
            for name, rhs, coefficients in (
                ("supply_0", 3.0, {"x_00": 1.0, "x_01": 1.0}),
                ("supply_1", 2.0, {"x_10": 1.0, "x_11": 1.0}),
                ("demand_0", 2.0, {"x_00": 1.0, "x_10": 1.0}),
                ("demand_1", 3.0, {"x_01": 1.0, "x_11": 1.0}),
            )
        ],
        baseline_values={"x_00": 2.0, "x_01": 1.0, "x_10": 0.0, "x_11": 2.0},
        preferred_solver="scipy_highs",
    )
    infeasible = _config(
        question_id="Q3",
        task_type="linear_programming",
        name="synthetic_infeasible_constraints",
        sense="minimize",
        variables=[_variable("x", "continuous", upper=10, meaning="conflicted quantity")],
        objectives=[
            {
                "name": "cost",
                "sense": "minimize",
                "weight": 1.0,
                "unit": "synthetic cost",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x": 1.0},
            }
        ],
        constraints=[
            {
                "name": "minimum_x",
                "type": "greater_equal",
                "hard": True,
                "rhs": 5.0,
                "unit": "quantity",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x": 1.0},
            },
            {
                "name": "maximum_x",
                "type": "less_equal",
                "hard": True,
                "rhs": 3.0,
                "unit": "quantity",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x": 1.0},
            },
        ],
        baseline_values={"x": 0.0},
        preferred_solver="scipy_highs",
    )
    unbounded = _config(
        question_id="Q6",
        task_type="linear_programming",
        name="synthetic_unbounded_objective",
        sense="maximize",
        variables=[_variable("x", "continuous", upper=None, meaning="unbounded quantity")],
        objectives=[
            {
                "name": "reward",
                "sense": "maximize",
                "weight": 1.0,
                "unit": "synthetic reward",
                "source": "deterministic synthetic fixture",
                "coefficients": {"x": 1.0},
            }
        ],
        constraints=[],
        baseline_values={"x": 0.0},
        preferred_solver="scipy_highs",
    )
    multiobjective = _config(
        question_id="Q7",
        task_type="multiobjective",
        name="synthetic_cost_service_tradeoff",
        sense="minimize",
        variables=[_variable("service", "continuous", upper=10, meaning="service level")],
        objectives=[
            {
                "name": "cost",
                "sense": "minimize",
                "weight": 0.5,
                "unit": "synthetic cost",
                "source": "deterministic synthetic fixture",
                "coefficients": {"service": 1.0},
                "normalization": {"min": 0.0, "max": 10.0},
            },
            {
                "name": "service_level",
                "sense": "maximize",
                "weight": 0.5,
                "unit": "synthetic service",
                "source": "deterministic synthetic fixture",
                "coefficients": {"service": 1.0},
                "normalization": {"min": 0.0, "max": 10.0},
            },
        ],
        constraints=[],
        baseline_values={"service": 0.0},
        preferred_solver="scipy_highs",
        multiobjective={
            "method": "weighted_sum",
            "weight_sets": [[0.2, 0.8], [0.5, 0.5], [0.8, 0.2]],
            "epsilon_values": [],
        },
    )
    return {
        "fixture-a-linear-production.json": lp,
        "fixture-b-binary-knapsack.json": knapsack,
        "fixture-c-assignment.json": assignment,
        "fixture-d-transportation.json": transportation,
        "fixture-e-infeasible.json": infeasible,
        "fixture-f-unbounded.json": unbounded,
        "fixture-g-multiobjective.json": multiobjective,
    }


def generate(output_directory: Path) -> list[Path]:
    """Write every fixture and a provenance notice."""
    output_directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    for filename, payload in fixtures().items():
        path = output_directory / filename
        path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        paths.append(path)
    readme = output_directory / "README.md"
    readme.write_text(
        "# Synthetic optimization fixtures\n\n"
        "All files in this directory are deterministic engineering fixtures generated "
        "with seed `20260726`. They are not real CUMCM data and must be described as:\n\n"
        "> 基于合成测试数据的工程验证结果。\n\n"
        "Known checks include LP production planning, binary knapsack, assignment, "
        "transportation, infeasibility, unboundedness, and a two-objective trade-off.\n",
        encoding="utf-8",
    )
    paths.append(readme)
    return paths


def parse_args() -> argparse.Namespace:
    """Parse the target fixture directory."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "evals" / "fixtures" / "optimization",
    )
    return parser.parse_args()


def main() -> int:
    """Generate fixtures and report their exact scope."""
    paths = generate(parse_args().output.resolve())
    print(f"[OK] Generated {len(paths) - 1} deterministic optimization fixtures.")
    print("[INFO] 基于合成测试数据的工程验证结果。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
