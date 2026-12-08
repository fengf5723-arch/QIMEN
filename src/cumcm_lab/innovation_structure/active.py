"""ACTIVE_SEARCH / ACTIVE_SENSING: one-step lookahead without a full POMDP."""

from __future__ import annotations

from typing import Any

from .structural_model import gate_optional


def _candidate_active_sensing(problem: str, insight: str, voi: dict[str, Any]) -> dict[str, Any]:
    blob = problem + "\n" + insight
    applicable = any(
        w in blob
        for w in (
            "观测", "测量", "搜索", "自适应", "需求信号", "上下料",
            "observe", "search", "adaptive", "sensing", "demand",
        )
    )
    if not applicable:
        return {"schema_version": 1, "status": "NOT_APPLICABLE"}
    return {
        "schema_version": 1,
        "status": "PASS",
        "loop": [
            "current_belief_or_feasible_region",
            "candidate_actions",
            "predicted_observation",
            "future_state",
            "expected_value",
            "choose_action",
        ],
        "approximations": ["greedy", "lookahead", "beam", "monte_carlo_rollout", "heuristic_score"],
        "selected_approximation": "heuristic_score",
        "reason": "contest compute budget: not an exact POMDP",
        "score": voi.get("score"),
        "compute_budget": {
            "record": ["runtime", "calls", "candidate_count", "rollouts", "state_size"],
            "simplify_if_needed": ["reduce_dimension", "prune", "compress_candidates", "layer", "cache", "approximate"],
        },
    }


def active_sensing(problem: str, insight: str, voi: dict[str, Any], *, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return gate_optional(_candidate_active_sensing(problem, insight, voi), 'active_sensing', model, ('loop',))
