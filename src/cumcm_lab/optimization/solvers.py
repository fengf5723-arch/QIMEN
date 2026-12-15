"""Multi-solver LP/MILP dispatcher (SciPy HiGHS default + optional highspy/ortools/pulp/cvxpy)."""

from __future__ import annotations

import importlib.util
import itertools
import math
import time
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.optimize import Bounds, LinearConstraint as ScipyLinearConstraint, linprog, milp
from scipy.sparse import csc_matrix

from .model import (
    ConstraintSense, ObjectiveSense, OptimizationProblem, OptimizationStatus,
    SolveResult, VariableType, problem_from_spec,
)
from .verify import verify_solution


def detect_available_solvers() -> dict[str, bool]:
    """Probe installed solvers without eagerly importing optional libraries."""
    return {
        "scipy_highs": True, "scipy_milp": True, "enumeration": True,
        **{name: importlib.util.find_spec(name) is not None for name in ("highspy", "ortools", "pulp", "cvxpy")},
    }


def _fopt(val: Any) -> float | None:
    try:
        x = float(val)
        return x if math.isfinite(x) else None
    except (TypeError, ValueError):
        return None


def _finalize(
    prob: OptimizationProblem, *, solver: str, raw_status: str, status: OptimizationStatus,
    values: dict[str, float], dt: float, weights: Sequence[float] | None,
    best_bound: float | None = None, rel_gap: float | None = None,
    warnings: list[str] | None = None, metadata: dict[str, Any] | None = None,
) -> SolveResult:
    warns = list(warnings or [])
    if values:
        obj = prob.objective_value(values, weights=weights)
        ver = verify_solution(prob, values, reported_objective=obj, weights=weights, tol=1e-6, int_tol=1e-5)
        ok = ver.feasible
    else:
        obj, ver, ok = None, None, False
    if values and not ok:
        warns.append(f"Independent verification rejected solution: {ver.hard_violations if ver else []}")
        if status in {OptimizationStatus.OPTIMAL, OptimizationStatus.FEASIBLE}:
            status = OptimizationStatus.FAILED
    strict = bool(status is OptimizationStatus.OPTIMAL and ok and (not prob.has_integer_variables or rel_gap is None or rel_gap <= 1e-9))
    if status is OptimizationStatus.OPTIMAL and ok and not strict:
        status = OptimizationStatus.FEASIBLE
        warns.append(f"MILP stopped with non-zero gap ({rel_gap}); marked feasible only.")
    abs_gap = None if (obj is None or best_bound is None) else abs(float(obj) - float(best_bound))
    return SolveResult(status, solver, values, obj, best_bound, abs_gap, rel_gap, dt, bool(ok), strict, ver, warns, raw_status, dict(metadata or {}))


def _solve_scipy(prob: OptimizationProblem, *, time_limit: float | None, mip_gap: float | None, weights: Sequence[float] | None) -> SolveResult:
    names, col = prob.variable_names, {n: i for i, n in enumerate(prob.variable_names)}
    c_base, ic, _ = prob.objective_vector(weights=weights)
    c, lbs, ubs = list(c_base), [v.effective_lower_bound for v in prob.variables], [v.effective_upper_bound for v in prob.variables]
    integ = [0 if v.variable_type is VariableType.CONTINUOUS else 1 for v in prob.variables]
    active_rows: list[tuple[ConstraintSense, float, list[tuple[int, float]]]] = []
    warns: list[str] = []
    for con in prob.constraints:
        terms = [(col[k], float(v)) for k, v in con.expression.coefficients.items() if v]
        if not con.hard:
            if con.penalty <= 0.0:
                warns.append(f"Zero-penalty soft constraint {con.name!r} evaluated post-solve only.")
                continue
            if con.sense in {ConstraintSense.LESS_EQUAL, ConstraintSense.EQUAL}:
                terms.append((len(c), -1.0)); c.append(float(con.penalty)); lbs.append(0.0); ubs.append(math.inf); integ.append(0)
            if con.sense in {ConstraintSense.GREATER_EQUAL, ConstraintSense.EQUAL}:
                terms.append((len(c), 1.0)); c.append(float(con.penalty)); lbs.append(0.0); ubs.append(math.inf); integ.append(0)
        active_rows.append((con.sense, float(con.rhs - con.expression.constant), terms))
    n_tot, t0 = len(c), time.perf_counter()
    if not prob.has_integer_variables:
        ur, uc, ud, bu, er, ec, ed, be = [], [], [], [], [], [], [], []
        for sense, rhs, terms in active_rows:
            if sense is ConstraintSense.EQUAL:
                ri = len(be); be.append(rhs)
                for j, v in terms: er.append(ri); ec.append(j); ed.append(v)
            else:
                s = 1.0 if sense is ConstraintSense.LESS_EQUAL else -1.0
                ri = len(bu); bu.append(s * rhs)
                for j, v in terms: ur.append(ri); uc.append(j); ud.append(s * v)
        a_ub = csc_matrix((ud, (ur, uc)), shape=(len(bu), n_tot)) if bu else None
        a_eq = csc_matrix((ed, (er, ec)), shape=(len(be), n_tot)) if be else None
        opts = {"time_limit": float(time_limit)} if time_limit is not None else {}
        raw = linprog(c, A_ub=a_ub, b_ub=bu or None, A_eq=a_eq, b_eq=be or None, bounds=list(zip(lbs, ubs, strict=True)), method="highs", options=opts)
        st = {0: OptimizationStatus.OPTIMAL, 1: OptimizationStatus.TIME_LIMIT if "time" in str(raw.message).lower() else OptimizationStatus.ITERATION_LIMIT, 2: OptimizationStatus.INFEASIBLE, 3: OptimizationStatus.UNBOUNDED}.get(int(raw.status), OptimizationStatus.FAILED)
        vals = {n: float(raw.x[i]) for i, n in enumerate(names)} if (raw.x is not None and np.all(np.isfinite(raw.x[:len(names)]))) else {}
        return _finalize(prob, solver="scipy_highs", raw_status=f"{raw.status}: {raw.message}", status=st, values=vals, dt=time.perf_counter() - t0, weights=weights, warnings=warns)
    ri_l, ci_l, dv_l, lo, hi = [], [], [], [], []
    for ri, (sense, rhs, terms) in enumerate(active_rows):
        for j, v in terms: ri_l.append(ri); ci_l.append(j); dv_l.append(v)
        lo.append(-math.inf if sense is ConstraintSense.LESS_EQUAL else rhs)
        hi.append(math.inf if sense is ConstraintSense.GREATER_EQUAL else rhs)
    sc = ScipyLinearConstraint(csc_matrix((dv_l, (ri_l, ci_l)), shape=(len(active_rows), n_tot)), lo, hi) if active_rows else None
    opts = {k: v for k, v in (("time_limit", float(time_limit) if time_limit is not None else None), ("mip_rel_gap", float(mip_gap) if mip_gap is not None else None)) if v is not None}
    raw = milp(c=np.asarray(c, dtype=float), integrality=np.asarray(integ, dtype=int), bounds=Bounds(lbs, ubs), constraints=sc, options=opts)
    vals = {n: float(raw.x[i]) for i, n in enumerate(names)} if (raw.x is not None and np.all(np.isfinite(raw.x[:len(names)]))) else {}
    st = {0: OptimizationStatus.OPTIMAL, 1: OptimizationStatus.TIME_LIMIT if "time" in str(raw.message).lower() else OptimizationStatus.ITERATION_LIMIT, 2: OptimizationStatus.INFEASIBLE, 3: OptimizationStatus.UNBOUNDED}.get(int(raw.status), OptimizationStatus.FEASIBLE if vals else OptimizationStatus.FAILED)
    rb, rg = _fopt(getattr(raw, "mip_dual_bound", None)), _fopt(getattr(raw, "mip_gap", None))
    bb = (-(rb + ic) if prob.primary_objective.sense is ObjectiveSense.MAXIMIZE else (rb + ic)) if (rb is not None and n_tot == len(names) and len(prob.objectives) == 1 and weights is None) else None
    return _finalize(prob, solver="scipy_milp", raw_status=f"{raw.status}: {raw.message}", status=st, values=vals, dt=time.perf_counter() - t0, weights=weights, best_bound=bb, rel_gap=rg, warnings=warns)


def enumerate_problem(problem_or_spec: OptimizationProblem | Mapping[str, Any], *, max_combinations: int = 200_000, weights: Sequence[float] | None = None) -> SolveResult:
    """Exact brute-force enumeration over finite integer/binary decision domains."""
    prob = problem_from_spec(problem_or_spec)
    doms, total = [], 1
    for v in prob.variables:
        if v.variable_type is VariableType.CONTINUOUS or not (math.isfinite(v.effective_lower_bound) and math.isfinite(v.effective_upper_bound)):
            raise ValueError(f"Enumeration requires bounded integer/binary variable: {v.name}")
        d = range(math.ceil(v.effective_lower_bound), math.floor(v.effective_upper_bound) + 1)
        total *= len(d)
        if total > max_combinations: raise ValueError(f"Domain size {total} > max_combinations={max_combinations}.")
        doms.append(d)
    t0, names, maxi = time.perf_counter(), prob.variable_names, prob.primary_objective.sense is ObjectiveSense.MAXIMIZE
    best_v, best_o = None, None
    for combo in itertools.product(*doms):
        cand = {n: float(x) for n, x in zip(names, combo, strict=True)}
        rep = verify_solution(prob, cand, weights=weights)
        if rep.feasible and rep.objective_recalculated is not None and (best_o is None or (rep.objective_recalculated > best_o if maxi else rep.objective_recalculated < best_o)):
            best_o, best_v = rep.objective_recalculated, cand
    dt = time.perf_counter() - t0
    if best_v is None:
        return SolveResult(OptimizationStatus.INFEASIBLE, "enumeration", runtime_seconds=dt, raw_status="infeasible")
    return _finalize(prob, solver="enumeration", raw_status="optimal_by_enumeration", status=OptimizationStatus.OPTIMAL, values=best_v, dt=dt, weights=weights, best_bound=best_o, rel_gap=0.0, metadata={"combinations_checked": total})


def _solve_optional(solver: str, prob: OptimizationProblem, *, time_limit: float | None, weights: Sequence[float] | None) -> SolveResult:
    t0, names = time.perf_counter(), prob.variable_names
    c, _, _ = prob.objective_vector(weights=weights)
    if solver == "pulp":
        import pulp
        p = pulp.LpProblem(prob.name, pulp.LpMinimize)
        cat = {VariableType.CONTINUOUS: "Continuous", VariableType.INTEGER: "Integer", VariableType.BINARY: "Binary"}
        vs = {v.name: pulp.LpVariable(v.name, v.lower_bound, v.upper_bound, cat=cat[v.variable_type]) for v in prob.variables}
        p += pulp.lpSum(ci * vs[n] for ci, n in zip(c, names, strict=True))
        for con in prob.constraints:
            lhs = pulp.lpSum(a * vs[k] for k, a in con.expression.coefficients.items()) + con.expression.constant
            p += (lhs <= con.rhs) if con.sense is ConstraintSense.LESS_EQUAL else ((lhs >= con.rhs) if con.sense is ConstraintSense.GREATER_EQUAL else (lhs == con.rhs))
        p.solve(pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit))
        st = pulp.LpStatus[p.status]
        return _finalize(prob, solver="pulp", raw_status=st, status=OptimizationStatus.OPTIMAL if st == "Optimal" else OptimizationStatus.INFEASIBLE, values={n: float(pulp.value(vs[n])) for n in names} if st == "Optimal" else {}, dt=time.perf_counter() - t0, weights=weights)
    if solver == "cvxpy":
        import cvxpy as cp
        vs = {v.name: cp.Variable(boolean=v.variable_type is VariableType.BINARY, integer=v.variable_type is VariableType.INTEGER) for v in prob.variables}
        cons = [cnd for v in prob.variables for cnd in (([vs[v.name] >= v.lower_bound] if v.lower_bound is not None else []) + ([vs[v.name] <= v.upper_bound] if v.upper_bound is not None else []))]
        for con in prob.constraints:
            lhs = sum(a * vs[k] for k, a in con.expression.coefficients.items()) + con.expression.constant
            cons.append((lhs <= con.rhs) if con.sense is ConstraintSense.LESS_EQUAL else ((lhs >= con.rhs) if con.sense is ConstraintSense.GREATER_EQUAL else (lhs == con.rhs)))
        p = cp.Problem(cp.Minimize(sum(ci * vs[n] for ci, n in zip(c, names, strict=True))), cons); p.solve()
        vals = {n: float(vs[n].value) for n in names} if all(vs[n].value is not None for n in names) else {}
        return _finalize(prob, solver="cvxpy", raw_status=str(p.status), status=OptimizationStatus.OPTIMAL if p.status == cp.OPTIMAL else OptimizationStatus.INFEASIBLE, values=vals, dt=time.perf_counter() - t0, weights=weights)
    if solver == "ortools":
        from ortools.linear_solver import pywraplp
        slv = pywraplp.Solver.CreateSolver("SCIP" if prob.has_integer_variables else "GLOP")
        if time_limit is not None: slv.SetTimeLimit(int(time_limit * 1000))
        vs = {v.name: (slv.IntVar if v.variable_type is not VariableType.CONTINUOUS else slv.NumVar)(v.effective_lower_bound, v.effective_upper_bound, v.name) for v in prob.variables}
        for con in prob.constraints:
            rhs = con.rhs - con.expression.constant
            ct = slv.Constraint(-slv.infinity() if con.sense is ConstraintSense.LESS_EQUAL else rhs, slv.infinity() if con.sense is ConstraintSense.GREATER_EQUAL else rhs, con.name)
            for k, a in con.expression.coefficients.items(): ct.SetCoefficient(vs[k], a)
        obj = slv.Objective(); [obj.SetCoefficient(vs[n], ci) for ci, n in zip(c, names, strict=True)]; obj.SetMinimization()
        rc = slv.Solve()
        vals = {n: float(vs[n].solution_value()) for n in names} if rc in {pywraplp.Solver.OPTIMAL, pywraplp.Solver.FEASIBLE} else {}
        return _finalize(prob, solver="ortools", raw_status=str(rc), status=OptimizationStatus.OPTIMAL if rc == pywraplp.Solver.OPTIMAL else (OptimizationStatus.FEASIBLE if rc == pywraplp.Solver.FEASIBLE else OptimizationStatus.INFEASIBLE), values=vals, dt=time.perf_counter() - t0, weights=weights)
    if solver == "highspy":
        import highspy
        h = highspy.Highs(); h.silent()
        for i, v in enumerate(prob.variables):
            h.addVar(v.effective_lower_bound, v.effective_upper_bound); h.changeColCost(i, c[i])
            if v.variable_type is not VariableType.CONTINUOUS: h.changeColIntegrality(i, highspy.HighsVarType.kInteger)
        col = {n: i for i, n in enumerate(names)}
        for con in prob.constraints:
            rhs = con.rhs - con.expression.constant
            h.addRow(-highspy.kHighsInf if con.sense is ConstraintSense.LESS_EQUAL else rhs, highspy.kHighsInf if con.sense is ConstraintSense.GREATER_EQUAL else rhs, len(con.expression.coefficients), [col[k] for k in con.expression.coefficients], list(con.expression.coefficients.values()))
        h.run(); sol = h.getSolution().col_value; ms = str(h.getModelStatus())
        return _finalize(prob, solver="highspy", raw_status=ms, status=OptimizationStatus.OPTIMAL if "Optimal" in ms else OptimizationStatus.INFEASIBLE, values={n: float(x) for n, x in zip(names, sol, strict=True)} if len(sol) == len(names) else {}, dt=time.perf_counter() - t0, weights=weights)
    raise ValueError(f"Unsupported solver: {solver!r}")


def solve_lp_milp(problem_or_spec: OptimizationProblem | Mapping[str, Any], *, solver: str = "auto", time_limit: float | None = None, mip_gap: float | None = None, weights: Sequence[float] | None = None, enumeration_limit: int = 200_000) -> SolveResult:
    """Solve any LP/MILP via SciPy HiGHS (or requested backend) with independent verification."""
    prob = problem_from_spec(problem_or_spec)
    req = solver.strip().lower()
    if req == "enumeration": return enumerate_problem(prob, max_combinations=enumeration_limit, weights=weights)
    if req in {"auto", "scipy", "scipy_highs", "scipy_milp"}: return _solve_scipy(prob, time_limit=time_limit, mip_gap=mip_gap, weights=weights)
    if not detect_available_solvers().get(req, False):
        return SolveResult(OptimizationStatus.UNAVAILABLE, req, raw_status=f"solver '{req}' not installed", warnings=[f"Optional solver {req!r} not installed."])
    return _solve_optional(req, prob, time_limit=time_limit, weights=weights)
