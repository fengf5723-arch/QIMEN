"""Coverage efficiency and complementary (blind-spot) observation."""

from __future__ import annotations

from typing import Any

from .structural_model import gate_optional


def _candidate_coverage_efficiency(problem: str, insight: str) -> dict[str, Any]:
    blob = problem + "\n" + insight
    applicable = any(
        w in blob
        for w in (
            "搜索", "覆盖", "观测", "测量", "出警", "管辖", "围堵", "封锁", "3分钟",
            "search", "cover", "measure", "sensing",
        )
    )
    if not applicable:
        return {"schema_version": 1, "status": "NOT_APPLICABLE", "metrics": [], "reason": "not a search/coverage task"}
    metrics = [
        {"id": "coverage_gain_per_time", "formula": "new_covered_measure / time"},
        {"id": "information_gain_per_distance", "formula": "delta_uncertainty / path_length"},
        {"id": "uncertainty_reduction_per_cost", "formula": "delta_feasible_volume / action_cost"},
    ]
    score = {
        "id": "voi_minus_cost",
        "formula": "expected_information_gain(p) - lambda * travel_cost(p)",
        "note": "lambda is a declared tradeoff, not a fitted magic number",
    }
    return {
        "schema_version": 1,
        "status": "PASS",
        "metrics": metrics,
        "joint_score": score,
        "not_only_shortest_path": True,
    }


def _candidate_complementary_observation(problem: str, insight: str) -> dict[str, Any]:
    blob = problem + "\n" + insight
    applicable = any(
        w in blob for w in ("观测", "测量", "补", "盲区", "未覆盖", "observe", "blind", "overlap")
    )
    if not applicable:
        return {"schema_version": 1, "status": "NOT_APPLICABLE", "reason": "no sequential observation"}
    return {
        "schema_version": 1,
        "status": "PASS",
        "criteria": ["new_coverage", "overlap", "information_gain", "movement_cost", "future_value"],
        "preference": "cover current information blind spots; do not repeat covered regions",
        "user_phrase_bound": any(w in insight for w in ("补", "未覆盖", "盲", "自适应", "关键点")),
    }


def coverage_efficiency(problem: str, insight: str, *, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return gate_optional(_candidate_coverage_efficiency(problem, insight), 'coverage', model, ('metrics',))


def complementary_observation(problem: str, insight: str, *, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return gate_optional(_candidate_complementary_observation(problem, insight), 'active_sensing', model, ('criteria',))
