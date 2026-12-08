"""Value of information versus cost of action."""

from __future__ import annotations

from typing import Any

from .structural_model import gate_optional


def _candidate_value_vs_cost(problem: str, insight: str) -> dict[str, Any]:
    blob = problem + "\n" + insight
    sequential = any(
        w in blob
        for w in (
            "观测", "测量", "测向", "搜索", "需求信号", "上下料", "自适应",
            "observe", "measure", "sensing", "search", "demand",
        )
    )
    if not sequential:
        return {
            "schema_version": 1,
            "status": "NOT_APPLICABLE",
            "reason": "no sequential observation/action tradeoff in the statement",
        }
    families = ["clear_now", "measure_again", "move_then_measure", "skip_or_switch", "stop"]
    return {
        "schema_version": 1,
        "status": "PASS",
        "principle": "information has cost; more information is not automatically better",
        "score": "E[information_gain] - lambda * action_cost",
        "action_families": families,
        "default_rejected": "information_maximization_without_cost",
        "user_bound": "stop" in insight.lower() or any(w in insight for w in ("停止", "不必", "无效", "减少")),
    }


def value_vs_cost(problem: str, insight: str, *, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return gate_optional(_candidate_value_vs_cost(problem, insight), 'VOI', model, ('action_families',))
