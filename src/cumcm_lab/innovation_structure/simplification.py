"""STRUCTURAL_SIMPLIFICATION: keep points that change the decision."""

from __future__ import annotations

from typing import Any

from .structural_model import gate_optional


def _candidate_simplify_structure(problem: str, insight: str, category: str) -> dict[str, Any]:
    candidates = ["critical_points", "skeleton_sites", "cluster_representatives", "boundary_points", "extrema", "topological_nodes", "event_points"]
    preferred = []
    blob = insight + problem
    if any(w in blob for w in ("骨架", "关键点", "skeleton", "few sites")):
        preferred.append("skeleton_sites")
    if any(w in blob for w in ("边界", "boundary", "frontier")):
        preferred.append("boundary_points")
    if any(w in blob for w in ("事件", "首次", "event", "first passage")):
        preferred.append("event_points")
    if not preferred:
        preferred = ["critical_points", "skeleton_sites"]
    return {
        "schema_version": 1,
        "status": "PASS",
        "question": "Which information actually changes the optimal decision?",
        "candidates": candidates,
        "preferred": preferred,
        "not_brute_force": True,
        "category": category,
        "before": {"state_count": None, "candidate_count": None, "runtime": None, "quality": None},
        "after": {"state_count": None, "candidate_count": None, "runtime": None, "quality": None},
        "counts_filled_by_experiment": False,
    }


def simplify_structure(problem: str, insight: str, category: str, *, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return gate_optional(_candidate_simplify_structure(problem, insight, category), 'simplification', model, ('preferred',))
