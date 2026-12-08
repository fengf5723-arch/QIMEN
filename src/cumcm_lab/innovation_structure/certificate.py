"""CERTIFICATE_DESIGN: a checkable stopping / completion condition."""

from __future__ import annotations

from typing import Any

from .structural_model import gate_optional


def _candidate_design_certificates(problem: str, insight: str, geometry: dict[str, Any], backward: dict[str, Any]) -> dict[str, Any]:
    items: list[dict[str, Any]] = []
    blob = problem + "\n" + insight
    if any(w in blob for w in ("清除", "20 m", "clear", "执行范围")):
        items.append(
            {
                "id": "clearance_cover",
                "predicate": "feasible_set ⊆ execution_disk",
                "verifiable": True,
                "reduces_sensing": True,
                "aligned_with_rules": True,
                "paper_role": "early-stop certificate",
            }
        )
    if any(w in blob for w in ("骨架", "skeleton")) or (
        any(w in blob for w in ("覆盖", "cover", "关键点"))
        and any(w in blob for w in ("搜索", "圆盘", "路口", "半径", "平台", "disk"))
    ):
        items.append(
            {
                "id": "discovery_cover",
                "predicate": "worst_nearest(skeleton, workspace) ≤ min_sensor_range",
                "verifiable": True,
                "reduces_sensing": True,
                "aligned_with_rules": True,
                "paper_role": "worst-case discovery guarantee",
            }
        )
    if any(w in blob for w in ("连通", "导通", "SOURCE", "SINK", "connect")):
        items.append(
            {
                "id": "connectivity",
                "predicate": "SOURCE ~_G SINK",
                "verifiable": True,
                "reduces_sensing": False,
                "aligned_with_rules": True,
                "paper_role": "task completion on a contact graph",
            }
        )
    if any(w in blob for w in ("油箱", "燃料", "电量", "capacity")):
        items.append(
            {
                "id": "resource_invariant",
                "predicate": "stock_before_leg ≥ consumption(leg)",
                "verifiable": True,
                "reduces_sensing": False,
                "aligned_with_rules": True,
                "paper_role": "feasibility certificate before optimization",
            }
        )
    if any(w in blob for w in ("3分钟", "出警", "管辖范围", "到达事发")):
        items.append(
            {
                "id": "response_cover",
                "predicate": "max_shortest_path_time(node, platforms) ≤ 3 min",
                "verifiable": True,
                "reduces_sensing": False,
                "aligned_with_rules": True,
                "paper_role": "coverage completion certificate",
            }
        )
    if any(w in blob for w in ("RGV", "CNC", "上下料")):
        items.append(
            {
                "id": "no_unserved_demand",
                "predicate": "all executed services respect fixed tools, part precedence, RGV exclusivity and horizon; finished products require final cleaning",
                "verifiable": True,
                "reduces_sensing": False,
                "aligned_with_rules": True,
                "paper_role": "schedule feasibility predicate requiring trace replay; pending end-of-shift demand is permitted",
            }
        )
    if any(w in blob for w in ("影子", "可行位置", "可能的地点")):
        items.append(
            {
                "id": "feasible_location_set",
                "predicate": "location set defined by geometric constraints is small enough to report",
                "verifiable": True,
                "reduces_sensing": True,
                "aligned_with_rules": True,
                "paper_role": "sufficient-knowledge uniqueness certificate",
            }
        )
    if not items:
        return {
            "schema_version": 1,
            "status": "NOT_APPLICABLE",
            "certificates": [],
            "geometry_used": [row.get("geometry") for row in geometry.get("translations") or []],
            "backward_goal": backward.get("sufficient_knowledge"),
            "note": "No checkable completion/stop certificate is forced when the task has no such structure.",
        }
    ok = all(item["verifiable"] and item["aligned_with_rules"] for item in items)
    return {
        "schema_version": 1,
        "status": "PASS" if ok else "PARTIAL",
        "certificates": items,
        "geometry_used": [row.get("geometry") for row in geometry.get("translations") or []],
        "backward_goal": backward.get("sufficient_knowledge"),
        "note": "Certificates formalize the user stop/complete idea; they are not a new model.",
    }


def design_certificates(problem: str, insight: str, geometry: dict[str, Any], backward: dict[str, Any], *, model: dict[str, Any] | None = None) -> dict[str, Any]:
    return gate_optional(_candidate_design_certificates(problem, insight, geometry, backward), 'certificate', model, ('certificates',))
