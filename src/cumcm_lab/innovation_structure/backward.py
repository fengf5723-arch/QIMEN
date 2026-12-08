"""GOAL_BACKWARD_REASONING: exact knowledge vs sufficient knowledge."""

from __future__ import annotations

from typing import Any


def backward_goal(problem: str, insight: str, structural_model: dict[str, Any]) -> dict[str, Any]:
    if structural_model.get("forced_generic_state") or "domain_structure" in structural_model:
        return {
            "schema_version": 1, "status": "PARTIAL",
            "goals": ["complete_declared_task"],
            "exact_knowledge": "Not determined without a task-bound model",
            "sufficient_knowledge": "Identify which observations can change a feasible decision; a task-bound model and verification are required before asserting sufficiency.",
            "question": "What information can change the feasible action or objective?",
            "bound_to_user_insight": False, "certificates": [],
            "reason": "NO_VERIFIED_SUFFICIENCY_ARGUMENT; executability alone is not a sufficiency proof",
        }
    goals = []
    blob = problem + insight
    if any(w in blob for w in ("找到", "定位", "发现", "围堵", "搜捕", "find", "localiz", "discover")):
        goals.append("locate_or_discover")
    if any(w in blob for w in ("清除", "完成", "覆盖", "出警", "管辖", "clear", "complete", "cover")):
        goals.append("execute_or_cover")
    if any(w in blob for w in ("调度", "补给", "RGV", "schedule", "replenish")):
        goals.append("keep_feasible_over_horizon")
    if any(w in blob for w in ("影子", "地点", "shadow")):
        goals.append("report_feasible_location_set")
    if not goals:
        goals = ["complete_declared_task"]
    sufficient = (
        "不一定要知道全部信息。达到什么状态就已经足够完成任务？"
        "Exact knowledge of every hidden variable is not required; a covering of the "
        "remaining feasible set by the execution region is sufficient."
    )
    if any(w in insight for w in ("停止", "证书", "可行域", "关键点", "骨架")) or (
        "覆盖" in insight and any(w in insight for w in ("停止", "半径", "圆盘", "路口", "3分钟"))
    ):
        sufficient = (
            "User insight already separates discovery from execution: once the feasible "
            "set is covered by the action region, further sensing has no task value."
        )
    elif any(w in blob for w in ("RGV", "CNC", "上下料")):
        sufficient = (
            "An idle-with-demand CNC is actionable only with compatible material, "
            "fixed tooling and a free RGV. Track part precedence and future availability; "
            "an idle signal alone is insufficient in a two-stage production chain."
        )
    elif any(w in blob for w in ("影子", "shadow")):
        sufficient = (
            "Exact unique coordinates are not required. A small feasible location set "
            "from geometric constraints is sufficient to report possible sites."
        )
    return {
        "schema_version": 1,
        "status": "PASS",
        "goals": goals,
        "exact_knowledge": "full hidden state (usually unavailable and unnecessary)",
        "sufficient_knowledge": sufficient,
        "question": "What state is already enough to finish, without more observation?",
        "bound_to_user_insight": True,
        "certificates": list(structural_model.get("certificates") or []),
    }
