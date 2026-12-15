"""QIMEN v2.0 LP/MILP optimization, verification, and OR structures engine (Python API + CLI)."""

from __future__ import annotations

import argparse
import json
import math
import sys
from pathlib import Path
from typing import Any, Sequence

import pandas as pd

from ..core.io import atomic_write_json, read_json, write_text
from .model import (
    ConstraintSense, DecisionVariable, FeasibilityReport, LinearConstraint, LinearExpression,
    LinearObjective, ObjectiveSense, OptimizationProblem, OptimizationStatus, SolveResult,
    VariableType, problem_from_spec,
)
from .solvers import detect_available_solvers, enumerate_problem, solve_lp_milp
from .structures import max_flow, shortest_path, solve_assignment, solve_facility_location, solve_knapsack, solve_set_cover, solve_transportation
from .verify import certify_linear_infeasibility, check_event_ordering, resolve_exact_ties, validate_solution, verify_farkas_certificate, verify_solution

__all__ = [
    "ConstraintSense", "DecisionVariable", "FeasibilityReport", "LinearConstraint", "LinearExpression",
    "LinearObjective", "ObjectiveSense", "OptimizationProblem", "OptimizationStatus", "SolveResult",
    "VariableType", "certify_linear_infeasibility", "check_event_ordering", "detect_available_solvers",
    "enumerate_problem", "main", "max_flow", "problem_from_spec", "resolve_exact_ties", "shortest_path",
    "solve_assignment", "solve_facility_location", "solve_knapsack", "solve_lp_milp",
    "solve_set_cover", "solve_transportation", "validate_solution", "verify_farkas_certificate", "verify_solution",
]


def _clean(v: Any) -> Any:
    if hasattr(v, "tolist"): v = v.tolist()
    if isinstance(v, dict): return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)): return [_clean(x) for x in v]
    return None if (isinstance(v, float) and not math.isfinite(v)) else v


def _run_spec(cfg: dict[str, Any], solver: str) -> dict[str, Any]:
    task = str(cfg.get("task", "lp")).strip().lower()
    if task == "knapsack": return solve_knapsack(cfg["values"], cfg["weights"], cfg["capacity"], verify_exact=bool(cfg.get("verify_exact", False)))
    if task == "assignment": return solve_assignment(cfg["costs"], maximize=bool(cfg.get("maximize", False)))
    if task == "transportation": return solve_transportation(cfg["supply"], cfg["demand"], cfg["costs"], integer=bool(cfg.get("integer", False)))
    if task == "facility": return solve_facility_location(cfg["fixed_costs"], cfg["assignment_costs"], demands=cfg.get("demands"), capacities=cfg.get("capacities"), max_open=cfg.get("max_open"))
    if task == "set_cover": return solve_set_cover(cfg["coverage"], cfg["costs"], requirements=cfg.get("requirements"))
    if task == "shortest_path": return shortest_path(cfg["nodes"], cfg["edges"], cfg["source"], cfg["target"], directed=bool(cfg.get("directed", True)))
    if task == "max_flow": return max_flow(cfg["nodes"], cfg["arcs"], cfg["source"], cfg["target"])
    if task == "event_ordering": return check_event_ordering(cfg["initial_inventory"], cfg["events"], min_inventory=float(cfg.get("min_inventory", 0.0)))
    res = solve_lp_milp(cfg, solver=solver, time_limit=cfg.get("time_limit"), mip_gap=cfg.get("mip_gap"))
    payload = res.to_dict()
    if res.status is OptimizationStatus.INFEASIBLE and not problem_from_spec(cfg).has_integer_variables:
        payload["farkas"] = certify_linear_infeasibility(cfg)
    return payload


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="qimen optimization", description="LP/MILP optimization, OR structures, and independent verification.")
    sub = parser.add_subparsers(dest="cmd")
    p = sub.add_parser("run", help="Solve LP/MILP or OR structure from JSON --config.")
    p.add_argument("--config", "--data", dest="config", type=Path, required=True)
    p.add_argument("--out", "--output", dest="out", type=Path, default=Path("optimization-output"))
    p.add_argument("--solver", default="auto")
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    if args.cmd != "run":
        parser.print_help(); return 0
    try:
        res = _run_spec(dict(read_json(args.config)), solver=args.solver)
    except (ValueError, KeyError, TypeError, FileNotFoundError, RuntimeError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False), file=sys.stderr); return 1
    args.out.mkdir(parents=True, exist_ok=True)
    atomic_write_json(args.out / "result.json", _clean(res), allow_nan=False)
    sol = res.get("solution", res)
    vals = sol.get("values", res.get("flows", {}))
    rows = [{"name": k, "value": v} for k, v in vals.items()] if isinstance(vals, dict) else []
    obj, st = sol.get("objective_value", res.get("max_flow", res.get("cost"))), sol.get("status", res.get("status", "ok"))
    sdf = pd.DataFrame(rows or [{"status": st, "objective_value": obj}]); sdf.to_csv(args.out / "summary.csv", index=False)
    write_text(args.out / "summary.md", f"# Optimization Summary (`{st}`, objective `{obj}`)\n\n" + sdf.to_string(index=False) + "\n")
    print(json.dumps(_clean({"status": st, "objective_value": obj, "feasible": sol.get("feasible", res.get("feasible")), "out": str(args.out)}), ensure_ascii=False))
    return 0
