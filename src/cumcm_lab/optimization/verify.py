"""Independent feasibility check, event-ordering audit, exact rational ties, and Farkas proofs."""

from __future__ import annotations

import hashlib
import json
import math
import operator
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from numbers import Real
from typing import Any

from .model import ConstraintSense, FeasibilityReport, OptimizationProblem, VariableType, problem_from_spec

ExactNumber = int | Fraction | Decimal
_OUT = {"ship", "shipment", "demand", "consume", "out", "outbound", "delivery", "withdraw"}
_IN = {"produce", "production", "arrive", "arrival", "supply", "in", "inbound", "replenish", "receive"}


def verify_solution(
    problem_or_spec: OptimizationProblem | Mapping[str, Any], values: Mapping[str, float], *,
    reported_objective: float | None = None, weights: Sequence[float] | None = None,
    tol: float = 1e-7, int_tol: float = 1e-6,
) -> FeasibilityReport:
    """Independently check bounds, integrality, hard constraints, and objective value."""
    prob = problem_from_spec(problem_or_spec)
    hard_v = [f"missing_variable:{v.name}" for v in prob.variables if v.name not in values]
    soft_v, v_chk, c_chk = [], [], []
    max_b = max_i = max_c = 0.0
    norm: dict[str, float] = {}
    for v in prob.variables:
        val = float(values.get(v.name, math.nan))
        norm[v.name] = val
        bv = math.inf if not math.isfinite(val) else max(0.0, v.effective_lower_bound - val, val - v.effective_upper_bound)
        iv = math.inf if not math.isfinite(val) else (abs(val - round(val)) if v.variable_type in {VariableType.INTEGER, VariableType.BINARY} else 0.0)
        max_b, max_i = max(max_b, bv), max(max_i, iv)
        ok = bv <= tol and iv <= int_tol
        if not ok: hard_v.append(f"variable:{v.name}")
        v_chk.append({"name": v.name, "value": val, "bound_violation": bv, "integrality_violation": iv, "passed": ok})
    if all(math.isfinite(x) for x in norm.values()):
        for c in prob.constraints:
            lhs = c.lhs(norm)
            if c.sense is ConstraintSense.LESS_EQUAL: slack, viol = c.rhs - lhs, max(0.0, lhs - c.rhs)
            elif c.sense is ConstraintSense.GREATER_EQUAL: slack, viol = lhs - c.rhs, max(0.0, c.rhs - lhs)
            else: viol = abs(lhs - c.rhs); slack = -viol
            ok = viol <= tol
            if c.hard:
                max_c = max(max_c, viol)
                if not ok: hard_v.append(f"constraint:{c.name}")
            elif not ok:
                soft_v.append(f"soft_constraint:{c.name}")
            c_chk.append({"name": c.name, "sense": c.sense.value, "lhs": lhs, "rhs": c.rhs, "slack": slack, "violation": viol, "hard": c.hard, "passed": ok})
        recalc: float | None = prob.objective_value(norm, weights=weights)
    else:
        recalc, max_c = None, math.inf
    obj_err: float | None = None
    if reported_objective is not None:
        if not math.isfinite(float(reported_objective)):
            hard_v.append("objective_nonfinite:reported")
        elif recalc is not None and math.isfinite(recalc):
            obj_err = abs(float(reported_objective) - recalc)
            if obj_err > max(tol, 1e-6 * max(1.0, abs(recalc))):
                hard_v.append("objective_mismatch")
    if recalc is not None and not math.isfinite(recalc):
        hard_v.append("objective_nonfinite:recalculated")
    return FeasibilityReport(not hard_v and max_b <= tol and max_i <= int_tol and max_c <= tol, recalc, obj_err, max_b, max_i, max_c, hard_v, soft_v, v_chk, c_chk)


validate_solution = verify_solution


def check_event_ordering(initial_inventory: float, events: Sequence[Mapping[str, Any]], *, min_inventory: float = 0.0, tolerance: float = 1e-9) -> dict[str, Any]:
    """Audit chronological intra-period event ordering (catches ship-before-produce stockouts)."""
    inv, min_obs, max_sf = float(initial_inventory), float(initial_inventory), 0.0
    if not (math.isfinite(inv) and math.isfinite(float(min_inventory))):
        raise ValueError("initial_inventory and min_inventory must be finite.")
    violations, trace, per_end = [], [], {}
    for idx, ev in enumerate(events):
        if "delta" in ev:
            delta, kind = float(ev["delta"]), str(ev.get("kind", ev.get("event", ev.get("type", "delta"))))
        else:
            kind = str(ev.get("kind", ev.get("event", ev.get("type", "")))).strip().lower()
            raw_q = float(ev.get("quantity", ev.get("qty", ev.get("amount", 0.0))))
            if not math.isfinite(raw_q) or raw_q < 0.0:
                raise ValueError(f"Event {idx} quantity must be finite and >= 0 (use 'delta' for signed changes).")
            if kind in _OUT: delta = -raw_q
            elif kind in _IN: delta = raw_q
            else: raise ValueError(f"Event {idx} needs 'delta' or recognized kind (got {kind!r}).")
        period, before = ev.get("period", ev.get("day", idx)), inv
        inv = before + delta
        min_obs = min(min_obs, inv)
        sf = max(0.0, float(min_inventory) - inv)
        if sf > tolerance:
            max_sf = max(max_sf, sf)
            violations.append({"index": idx, "period": period, "kind": kind, "name": ev.get("name", f"event_{idx}"), "inventory_before": before, "delta": delta, "inventory_after": inv, "shortfall": sf})
        per_end[period] = inv
        trace.append({"index": idx, "period": period, "kind": kind, "before": before, "delta": delta, "after": inv})
    agg_ok = all(v >= float(min_inventory) - tolerance for v in per_end.values()) if per_end else inv >= float(min_inventory) - tolerance
    return {"feasible": len(violations) == 0, "initial_inventory": float(initial_inventory), "end_inventory": inv, "min_inventory": min_obs, "max_shortfall": max_sf, "aggregate_end_feasible": bool(agg_ok), "masked_by_aggregate": bool(violations and agg_ok), "violations": violations, "trace": trace}


def _to_frac(v: Any) -> Fraction:
    if isinstance(v, (bool, float)):
        raise TypeError(f"Exact tie resolution requires int/Fraction/Decimal, got {type(v).__name__}.")
    if isinstance(v, Fraction): return v
    if isinstance(v, Decimal):
        if not v.is_finite(): raise ValueError("Non-finite Decimal.")
        return Fraction(v)
    return Fraction(operator.index(v))


def resolve_exact_ties(candidates: Iterable[Any], exact_score_fn: Callable[[Any], ExactNumber], *, sense: str = "maximize", tie_break: str = "smallest", float_score_fn: Callable[[Any], float] | None = None, rel_tol: float = 1e-12) -> dict[str, Any]:
    """Resolve discrete optimum ties using exact Fraction/Decimal arithmetic."""
    sn, tn, items = sense.strip().lower(), tie_break.strip().lower(), list(candidates)
    if sn not in {"maximize", "minimize"} or tn not in {"smallest", "largest", "first"} or not items:
        raise ValueError("Invalid sense/tie_break or empty candidates.")
    scored = [(c, _to_frac(exact_score_fn(c)), None if float_score_fn is None else float(float_score_fn(c))) for c in items]
    best = max(x[1] for x in scored) if sn == "maximize" else min(x[1] for x in scored)
    wins = [x for x in scored if x[1] == best]
    chosen = wins[0] if tn == "first" else (min(wins, key=lambda x: x[0]) if tn == "smallest" else max(wins, key=lambda x: x[0]))
    f_cl: list[Any] = []
    if float_score_fn is not None:
        anc = max(x[2] for x in scored if x[2] is not None) if sn == "maximize" else min(x[2] for x in scored if x[2] is not None)
        f_cl = [x[0] for x in scored if x[2] is not None and abs(x[2] - anc) <= rel_tol * max(1.0, abs(anc), abs(x[2]))]
    return {"best_candidate": chosen[0], "exact_best_score": f"{best.numerator}/{best.denominator}", "best_score_float": float(best), "tied_winners": [x[0] for x in wins], "tie_count": len(wins), "float_near_tie_cluster": f_cl, "tie_break": tn}


@dataclass(frozen=True)
class _RRow:
    row_id: str; coeffs: dict[str, Fraction]; rhs: Fraction


def _rat(v: Any) -> Fraction:
    if isinstance(v, bool) or not isinstance(v, Real) or not math.isfinite(float(v)):
        raise ValueError(f"Invalid coefficient: {v!r}")
    return Fraction(str(v))


def _ftxt(v: Fraction) -> str: return f"{v.numerator}/{v.denominator}"


def _pfrac(v: Any) -> Fraction:
    if not isinstance(v, str) or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)/[1-9][0-9]*", v):
        raise ValueError(f"Invalid rational string: {v!r}")
    f = Fraction(v)
    if _ftxt(f) != v: raise ValueError(f"Non-canonical rational: {v!r}")
    return f


def _rat_rows(prob: OptimizationProblem) -> tuple[list[str], list[_RRow]]:
    names, rows = prob.variable_names, []
    for v in prob.variables:
        lb = None if v.lower_bound is None else _rat(v.lower_bound)
        ub = None if v.upper_bound is None else _rat(v.upper_bound)
        if v.variable_type is VariableType.BINARY:
            lb, ub = (Fraction(0) if lb is None else max(Fraction(0), lb)), (Fraction(1) if ub is None else min(Fraction(1), ub))
        if lb is not None: rows.append(_RRow(f"variable:{v.name}:lower", {v.name: Fraction(-1)}, -lb))
        if ub is not None: rows.append(_RRow(f"variable:{v.name}:upper", {v.name: Fraction(1)}, ub))
    for c in prob.constraints:
        if not c.hard: continue
        cs = {k: _rat(val) for k, val in c.expression.coefficients.items() if _rat(val) != 0}
        rhs = _rat(c.rhs) - _rat(c.expression.constant)
        if c.sense in {ConstraintSense.LESS_EQUAL, ConstraintSense.EQUAL}: rows.append(_RRow(f"constraint:{c.name}:upper", cs, rhs))
        if c.sense in {ConstraintSense.GREATER_EQUAL, ConstraintSense.EQUAL}: rows.append(_RRow(f"constraint:{c.name}:lower", {k: -val for k, val in cs.items()}, -rhs))
    return names, rows


def _shash(names: list[str], rows: list[_RRow]) -> str:
    body = {"variable_names": names, "rows": [{"row_id": r.row_id, "coeffs": {k: _ftxt(v) for k, v in r.coeffs.items()}, "rhs": _ftxt(r.rhs)} for r in rows]}
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def verify_farkas_certificate(problem_or_spec: OptimizationProblem | Mapping[str, Any], certificate: Mapping[str, Any]) -> dict[str, Any]:
    """Independently replay an exact rational Farkas infeasibility proof (0 <= negative)."""
    names, rows = _rat_rows(problem_from_spec(problem_or_spec))
    if certificate.get("kind") != "linear_farkas" or certificate.get("system_sha256") != _shash(names, rows):
        raise ValueError("Farkas certificate kind or system_sha256 mismatch.")
    by_id, weights, seen = {r.row_id: i for i, r in enumerate(rows)}, [Fraction(0)] * len(rows), set()
    for it in certificate.get("multipliers", []):
        rid = str(it["row_id"])
        if rid not in by_id or rid in seen: raise ValueError(f"Invalid/duplicate Farkas row: {rid!r}")
        seen.add(rid)
        w = _pfrac(it["value"])
        if w < 0: raise ValueError("Negative Farkas multiplier.")
        weights[by_id[rid]] = w
    tot, rhs = dict.fromkeys(names, Fraction(0)), Fraction(0)
    for row, w in zip(rows, weights, strict=True):
        if w:
            for k, val in row.coeffs.items(): tot[k] += w * val
            rhs += w * row.rhs
    if any(tot.values()) or rhs >= 0 or _pfrac(certificate.get("weighted_rhs")) != rhs:
        raise ValueError("Farkas exact rational combination failed contradiction check.")
    return {"passed": True, "infeasible": True, "weighted_rhs": _ftxt(rhs), "system_sha256": certificate["system_sha256"]}


def _reconstruct(names: list[str], rows: list[_RRow], approx: list[float], supp: list[int]) -> list[Fraction] | None:
    if not supp: return None
    w = len(supp)
    mat = [[rows[i].coeffs.get(n, Fraction(0)) for i in supp] + [Fraction(0)] for n in names] + [[Fraction(1)] * w + [Fraction(1)]]
    pivs, pr = [], 0
    for col in range(w):
        f = next((r for r in range(pr, len(mat)) if mat[r][col]), None)
        if f is None: continue
        mat[pr], mat[f] = mat[f], mat[pr]
        div = mat[pr][col]
        mat[pr] = [v / div for v in mat[pr]]
        for r in range(len(mat)):
            if r != pr and mat[r][col]:
                fac = mat[r][col]
                mat[r] = [a - fac * b for a, b in zip(mat[r], mat[pr], strict=True)]
        pivs.append(col); pr += 1
        if pr == len(mat): break
    if any(not any(row[:-1]) and row[-1] for row in mat): return None
    free = [c for c in range(w) if c not in pivs]
    sol = [Fraction(str(max(0.0, approx[i]))).limit_denominator(1_000_000) for i in supp]
    for r, col in enumerate(pivs):
        sol[col] = mat[r][-1] - sum((mat[r][j] * sol[j] for j in free), Fraction(0))
    if any(v < 0 for v in sol): return None
    out = [Fraction(0)] * len(rows)
    for i, val in zip(supp, sol, strict=True): out[i] = val
    return out


def certify_linear_infeasibility(problem_or_spec: OptimizationProblem | Mapping[str, Any], *, time_limit: float = 5.0) -> dict[str, Any]:
    """Generate and independently verify an exact rational Farkas infeasibility certificate."""
    from scipy.optimize import linprog
    prob = problem_from_spec(problem_or_spec)
    names, rows = _rat_rows(prob)
    if not rows: return {"certified": False, "certificate": None, "reason": "no_rows"}
    c = [float(r.rhs) for r in rows]
    a_eq = [[float(r.coeffs.get(n, 0)) for r in rows] for n in names] + [[1.0] * len(rows)]
    raw = linprog(c, A_eq=a_eq, b_eq=[0.0] * len(names) + [1.0], bounds=(0.0, None), method="highs", options={"time_limit": float(time_limit)})
    if raw.x is None or not all(math.isfinite(float(v)) for v in raw.x):
        return {"certified": False, "certificate": None, "reason": "no_farkas_ray"}
    approx = [float(v) for v in raw.x]

    def _try(ws: list[Fraction]) -> dict[str, Any] | None:
        tot, rhs = dict.fromkeys(names, Fraction(0)), Fraction(0)
        for row, w in zip(rows, ws, strict=True):
            if w < 0: return None
            if w:
                for k, val in row.coeffs.items(): tot[k] += w * val
                rhs += w * row.rhs
        if any(tot.values()) or rhs >= 0: return None
        cert = {"kind": "linear_farkas", "scope": "linear_relaxation", "variable_names": names, "system_sha256": _shash(names, rows), "multipliers": [{"row_id": r.row_id, "value": _ftxt(w)} for r, w in zip(rows, ws, strict=True) if w], "weighted_rhs": _ftxt(rhs)}
        return {"certified": True, "certificate": cert, "verification": verify_farkas_certificate(prob, cert)}

    res = _try([Fraction(str(max(0.0, v))).limit_denominator(1_000_000) for v in approx])
    if res is not None: return res
    sc = max(approx, default=0.0)
    for supp in ([i for i, v in enumerate(approx) if v > max(0.0, sc * 1e-9)], [i for i, v in enumerate(approx) if v > 0.0]):
        recon = _reconstruct(names, rows, approx, supp)
        if recon is not None and (res := _try(recon)) is not None: return res
    return {"certified": False, "certificate": None, "reason": "rational_reconstruction_failed"}
