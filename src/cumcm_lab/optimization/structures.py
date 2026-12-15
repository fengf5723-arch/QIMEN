"""Shortcut builders/solvers for classic OR structures (knapsack, assignment, transport, facility, cover, network)."""

from __future__ import annotations

import heapq
import math
from collections import deque
from typing import Any, Mapping, Sequence

import numpy as np
from scipy.optimize import linear_sum_assignment

from .model import ConstraintSense, DecisionVariable, LinearConstraint, LinearExpression, LinearObjective, ObjectiveSense, OptimizationProblem, VariableType
from .solvers import enumerate_problem, solve_lp_milp


def solve_knapsack(values: Sequence[float], weights: Sequence[float], capacity: float, *, mutually_exclusive: Sequence[tuple[int, int]] = (), dependencies: Sequence[tuple[int, int]] = (), verify_exact: bool = False) -> dict[str, Any]:
    """Solve 0-1 knapsack via MILP with value-density greedy baseline and optional brute-force check."""
    vals, wts = [float(v) for v in values], [float(w) for w in weights]
    if not vals or len(vals) != len(wts) or capacity < 0 or any(w < 0 for w in wts):
        raise ValueError("Invalid knapsack inputs.")
    vs = [DecisionVariable(f"x_{i}", VariableType.BINARY, 0.0, 1.0) for i in range(len(vals))]
    cons = [LinearConstraint("capacity", LinearExpression({f"x_{i}": w for i, w in enumerate(wts)}), ConstraintSense.LESS_EQUAL, float(capacity))]
    cons += [LinearConstraint(f"excl_{k}", LinearExpression({f"x_{a}": 1.0, f"x_{b}": 1.0}), ConstraintSense.LESS_EQUAL, 1.0) for k, (a, b) in enumerate(mutually_exclusive)]
    cons += [LinearConstraint(f"dep_{k}", LinearExpression({f"x_{d}": 1.0, f"x_{p}": -1.0}), ConstraintSense.LESS_EQUAL, 0.0) for k, (d, p) in enumerate(dependencies)]
    prob = OptimizationProblem("knapsack", vs, [LinearObjective("value", LinearExpression({f"x_{i}": v for i, v in enumerate(vals)}), ObjectiveSense.MAXIMIZE)], cons, task_type="knapsack")
    sol = solve_lp_milp(prob)
    order = sorted(range(len(vals)), key=lambda i: (-(vals[i] / wts[i] if wts[i] > 0 else math.inf), -vals[i], i))
    g_sel, rem = set(), float(capacity)
    for i in order:
        if wts[i] <= rem + 1e-12 and all(not (i in p and (set(p) - {i}) <= g_sel) for p in mutually_exclusive) and all(pre in g_sel for dep, pre in dependencies if dep == i):
            g_sel.add(i); rem -= wts[i]
    out: dict[str, Any] = {"solution": sol.to_dict(), "selected_indices": [i for i in range(len(vals)) if sol.values.get(f"x_{i}", 0.0) > 0.5], "greedy_baseline": {"selected_indices": sorted(g_sel), "objective_value": sum(vals[i] for i in g_sel)}}
    if verify_exact:
        ex = enumerate_problem(prob)
        out["exact_verification"] = {"matches_exact": bool(sol.objective_value is not None and ex.objective_value is not None and abs(sol.objective_value - ex.objective_value) <= 1e-9), "exact_objective": ex.objective_value}
    return out


def solve_assignment(costs: Sequence[Sequence[float]], *, maximize: bool = False, forbidden: Sequence[tuple[int, int]] = (), capacities: Sequence[int] | None = None) -> dict[str, Any]:
    mat = np.asarray(costs, dtype=float)
    if mat.ndim != 2 or not bool(np.all(np.isfinite(mat))):
        raise ValueError("Assignment costs must be finite 2D.")
    m, n = mat.shape
    if not forbidden and capacities is None and m == n:
        r_i, c_i = linear_sum_assignment(-mat if maximize else mat)
        pairs = [(int(r), int(c)) for r, c in zip(r_i, c_i, strict=True)]
        return {"status": "optimal", "solver_name": "scipy_linear_sum_assignment", "assignments": pairs, "objective_value": float(sum(mat[r, c] for r, c in pairs)), "feasible": True}
    forb, caps = {(int(i), int(j)) for i, j in forbidden}, ([1] * m if capacities is None else [int(c) for c in capacities])
    vs = [DecisionVariable(f"x_{i}_{j}", VariableType.BINARY, 0.0, 0.0 if (i, j) in forb else 1.0) for i in range(m) for j in range(n)]
    cons = [LinearConstraint(f"t_{j}", LinearExpression({f"x_{i}_{j}": 1.0 for i in range(m)}), ConstraintSense.EQUAL, 1.0) for j in range(n)] + [LinearConstraint(f"c_{i}", LinearExpression({f"x_{i}_{j}": 1.0 for j in range(n)}), ConstraintSense.LESS_EQUAL, float(caps[i])) for i in range(m)]
    sol = solve_lp_milp(OptimizationProblem("assignment", vs, [LinearObjective("cost", LinearExpression({f"x_{i}_{j}": float(mat[i, j]) for i in range(m) for j in range(n)}), ObjectiveSense.MAXIMIZE if maximize else ObjectiveSense.MINIMIZE)], cons, task_type="assignment"))
    return {"status": sol.status.value, "solver_name": sol.solver_name, "assignments": [(i, j) for i in range(m) for j in range(n) if sol.values.get(f"x_{i}_{j}", 0.0) > 0.5], "objective_value": sol.objective_value, "feasible": sol.feasible, "solution": sol.to_dict()}


def solve_transportation(supply: Sequence[float], demand: Sequence[float], costs: Sequence[Sequence[float]], *, forbidden: Sequence[tuple[int, int]] = (), route_capacities: Mapping[tuple[int, int], float] | None = None, integer: bool = False) -> dict[str, Any]:
    sup, dem, mat = [float(x) for x in supply], [float(x) for x in demand], np.asarray(costs, dtype=float)
    m, n = len(sup), len(dem)
    if mat.shape != (m, n): raise ValueError("Transportation dimensions mismatch.")
    forb, caps, vt = {(int(i), int(j)) for i, j in forbidden}, dict(route_capacities or {}), (VariableType.INTEGER if integer else VariableType.CONTINUOUS)
    vs = [DecisionVariable(f"x_{i}_{j}", vt, 0.0, 0.0 if (i, j) in forb else caps.get((i, j))) for i in range(m) for j in range(n)]
    cons = [LinearConstraint(f"s_{i}", LinearExpression({f"x_{i}_{j}": 1.0 for j in range(n)}), ConstraintSense.LESS_EQUAL, sup[i]) for i in range(m)] + [LinearConstraint(f"d_{j}", LinearExpression({f"x_{i}_{j}": 1.0 for i in range(m)}), ConstraintSense.EQUAL, dem[j]) for j in range(n)]
    sol = solve_lp_milp(OptimizationProblem("transportation", vs, [LinearObjective("cost", LinearExpression({f"x_{i}_{j}": float(mat[i, j]) for i in range(m) for j in range(n)}), ObjectiveSense.MINIMIZE)], cons, task_type="transportation"))
    return {"solution": sol.to_dict(), "shipments": [[sol.values.get(f"x_{i}_{j}", 0.0) for j in range(n)] for i in range(m)], "objective_value": sol.objective_value, "feasible": sol.feasible}


def solve_facility_location(fixed_costs: Sequence[float], assignment_costs: Sequence[Sequence[float]], *, demands: Sequence[float] | None = None, capacities: Sequence[float] | None = None, max_open: int | None = None) -> dict[str, Any]:
    fixed, mat = [float(f) for f in fixed_costs], np.asarray(assignment_costs, dtype=float)
    m, n = mat.shape
    dem = [1.0] * n if demands is None else [float(d) for d in demands]
    cap = [sum(dem)] * m if capacities is None else [float(c) for c in capacities]
    vs = [DecisionVariable(f"y_{i}", VariableType.BINARY, 0.0, 1.0) for i in range(m)] + [DecisionVariable(f"x_{i}_{j}", VariableType.CONTINUOUS, 0.0, dem[j]) for i in range(m) for j in range(n)]
    cons = [LinearConstraint(f"d_{j}", LinearExpression({f"x_{i}_{j}": 1.0 for i in range(m)}), ConstraintSense.EQUAL, dem[j]) for j in range(n)] + [LinearConstraint(f"c_{i}", LinearExpression({**{f"x_{i}_{j}": 1.0 for j in range(n)}, f"y_{i}": -cap[i]}), ConstraintSense.LESS_EQUAL, 0.0) for i in range(m)]
    if max_open is not None: cons.append(LinearConstraint("max_open", LinearExpression({f"y_{i}": 1.0 for i in range(m)}), ConstraintSense.LESS_EQUAL, float(max_open)))
    sol = solve_lp_milp(OptimizationProblem("facility_location", vs, [LinearObjective("total_cost", LinearExpression({**{f"y_{i}": fixed[i] for i in range(m)}, **{f"x_{i}_{j}": float(mat[i, j]) for i in range(m) for j in range(n)}}), ObjectiveSense.MINIMIZE)], cons, task_type="facility_location"))
    return {"solution": sol.to_dict(), "open_facilities": [i for i in range(m) if sol.values.get(f"y_{i}", 0.0) > 0.5], "objective_value": sol.objective_value, "feasible": sol.feasible}


def solve_set_cover(coverage: Sequence[Sequence[int | float]], costs: Sequence[float], *, requirements: Sequence[int] | None = None) -> dict[str, Any]:
    mat, c = np.asarray(coverage, dtype=float), [float(x) for x in costs]
    if mat.ndim != 2 or len(c) != mat.shape[0]:
        raise ValueError("Set cover dimensions mismatch.")
    m, n = mat.shape
    req = [1] * n if requirements is None else [int(r) for r in requirements]
    vs = [DecisionVariable(f"x_{i}", VariableType.BINARY, 0.0, 1.0) for i in range(m)]
    cons = [LinearConstraint(f"cov_{j}", LinearExpression({f"x_{i}": float(mat[i, j]) for i in range(m) if mat[i, j] != 0}), ConstraintSense.GREATER_EQUAL, float(req[j])) for j in range(n)]
    sol = solve_lp_milp(OptimizationProblem("set_cover", vs, [LinearObjective("cost", LinearExpression({f"x_{i}": c[i] for i in range(m)}), ObjectiveSense.MINIMIZE)], cons, task_type="set_cover"))
    return {"solution": sol.to_dict(), "selected_sets": [i for i in range(m) if sol.values.get(f"x_{i}", 0.0) > 0.5], "objective_value": sol.objective_value, "feasible": sol.feasible}


def shortest_path(nodes: Sequence[str], edges: Sequence[tuple[str, str, float]], source: str, target: str, *, directed: bool = True, forbidden: Sequence[tuple[str, str]] = ()) -> dict[str, Any]:
    """Exact shortest path using Dijkstra (w >= 0) or Bellman-Ford (w < 0 + negative-cycle check)."""
    ns = list(dict.fromkeys([*(str(x) for x in nodes), *(str(a) for a, _, _ in edges), *(str(b) for _, b, _ in edges)]))
    src, dst = str(source), str(target)
    if src not in ns or dst not in ns:
        raise ValueError("source and target must belong to graph nodes.")
    forb = {(str(a), str(b)) for a, b in forbidden}
    arcs = [(u, v, float(w)) for a, b, w in edges for u, v in ([(str(a), str(b))] if directed else [(str(a), str(b)), (str(b), str(a))]) if (u, v) not in forb]
    dist, prev = {n: math.inf for n in ns}, {}
    dist[src] = 0.0
    if any(w < 0 for _, _, w in arcs):
        alg = "bellman_ford"
        for _ in range(len(ns) - 1):
            chg = False
            for u, v, w in arcs:
                if dist[u] + w < dist[v] - 1e-12: dist[v], prev[v], chg = dist[u] + w, u, True
            if not chg: break
        if any(dist[u] + w < dist[v] - 1e-12 for u, v, w in arcs): raise ValueError("Reachable negative cycle.")
    else:
        alg = "dijkstra"
        adj: dict[str, list[tuple[str, float]]] = {n: [] for n in ns}
        for u, v, w in arcs: adj[u].append((v, w))
        pq = [(0.0, str(source))]
        while pq:
            d, u = heapq.heappop(pq)
            if d > dist[u] + 1e-12: continue
            if u == str(target): break
            for v, w in adj[u]:
                if d + w < dist[v] - 1e-12: dist[v], prev[v] = d + w, u; heapq.heappush(pq, (d + w, v))
    if not math.isfinite(dist[str(target)]): return {"reachable": False, "path": [], "cost": None, "algorithm": alg}
    path = [str(target)]
    while path[-1] != str(source): path.append(prev[path[-1]])
    path.reverse()
    return {"reachable": True, "path": path, "cost": float(dist[str(target)]), "algorithm": alg}


def max_flow(nodes: Sequence[str], arcs: Sequence[tuple[str, str, float]], source: str, target: str) -> dict[str, Any]:
    """Exact Edmonds-Karp maximum flow with min-cut optimality certificate."""
    ns = list(dict.fromkeys([*(str(n) for n in nodes), *(str(u) for u, _, _ in arcs), *(str(v) for _, v, _ in arcs)]))
    s, t = str(source), str(target)
    if s == t or s not in ns or t not in ns:
        raise ValueError("Distinct valid source and target nodes required.")
    cap: dict[str, dict[str, float]] = {n: {} for n in ns}
    for u, v, c in arcs:
        u, v, cf = str(u), str(v), float(c)
        if cf < 0 or not math.isfinite(cf): raise ValueError("Arc capacities must be finite and >= 0.")
        cap[u][v] = cap[u].get(v, 0.0) + cf; cap[v].setdefault(u, 0.0)
    fl = {u: {v: 0.0 for v in nbrs} for u, nbrs in cap.items()}
    total = 0.0
    while True:
        par: dict[str, str | None] = {s: None}; q = deque([s])
        while q and t not in par:
            u = q.popleft()
            for v, c_uv in cap[u].items():
                if v not in par and c_uv - fl[u][v] > 1e-12: par[v] = u; q.append(v)
        if t not in par: break
        bn, cur = math.inf, t
        while cur != s: p = par[cur]; assert p is not None; bn = min(bn, cap[p][cur] - fl[p][cur]); cur = p
        cur = t
        while cur != s: p = par[cur]; assert p is not None; fl[p][cur] += bn; fl[cur][p] -= bn; cur = p
        total += bn
    reach = set(par)
    cuts = [(str(u), str(v), float(c)) for u, v, c in arcs if str(u) in reach and str(v) not in reach]
    mc = float(sum(c for _, _, c in cuts))
    return {"max_flow": float(total), "min_cut_capacity": mc, "certified_optimal": abs(total - mc) <= 1e-9, "min_cut_edges": [list(x) for x in cuts], "flows": {f"{u}->{v}": float(fl[str(u)][str(v)]) for u, v, _ in arcs if fl[str(u)][str(v)] > 1e-12}}
