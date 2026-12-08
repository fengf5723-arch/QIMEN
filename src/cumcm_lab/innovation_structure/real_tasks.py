"""Three real historical structural-innovation problems with HUMAN_SEEDED insights.

Identities are bound to on-disk official extracts. Insights are seeded for audit
and must not be labeled as this user's historical original work.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ..runtime.resources import bundle_resource, locate_bundle_root

TASK_A = "REAL-A-2011B-POLICE-COVER"
TASK_B = "REAL-B-2018B-RGV-SCHED"
TASK_C = "REAL-C-2015A-SHADOW-GEO"


def _sha_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha_text(text: str) -> str:
    return _sha_bytes(text.encode("utf-8"))


def _load_document_text(relative: str) -> dict[str, Any]:
    path = bundle_resource(*relative.split("/"), bundle_root=locate_bundle_root(start=__file__))
    raw = path.read_bytes()
    payload = json.loads(raw.decode("utf-8"))
    text = str(payload.get("text") or "")
    if not text.strip():
        raise ValueError(f"EMPTY_OFFICIAL_TEXT:{relative}")
    return {
        "path": relative,
        "file_sha256": _sha_bytes(raw),
        "statement": text,
        "statement_sha256": _sha_text(text),
    }


def _load_source_facts(relative: str) -> dict[str, Any]:
    path = bundle_resource(*relative.split("/"), bundle_root=locate_bundle_root(start=__file__))
    raw = path.read_bytes()
    return {"path": relative, "file_sha256": _sha_bytes(raw), "payload": json.loads(raw.decode("utf-8"))}


def real_task_catalog() -> tuple[dict[str, Any], ...]:
    police = _load_document_text("knowledge/cumcm-history/documents/FILE-cfade4dddb6a54f1.json")
    rgv = _load_document_text("knowledge/cumcm-history/documents/FILE-b59ec7073bb6423f.json")
    rgv_flow = _load_document_text("knowledge/cumcm-history/documents/FILE-e98533d788096c8f.json")
    shadow = _load_document_text("knowledge/cumcm-history/documents/FILE-3b495a7b5bcdafb5.json")
    shadow_facts = _load_source_facts("benchmarks/real-modeling-v2-1/solar-shadow-root/source-facts.json")
    police_insight = "不要按路口逐点加平台，只保留真正决定 3 分钟覆盖边界的关键路口。"
    rgv_insight = "先保证每台 CNC 都能被及时上下料而不空转，再让后续动作只补当前调度没覆盖到的等待。"
    shadow_insight = "把影子当成几何观测而不是曲线拟合；先刻画可行位置集合，再谈唯一性。"
    return (
        {
            "id": TASK_A,
            "audit_class": "A",
            "category_expected": "A_search_coverage",
            "title": "交巡警服务平台的设置与调度",
            "contest": "CUMCM",
            "year": 2011,
            "problem_code": "B",
            "stable_id": "CUMCM-2011-B",
            "source": police["path"],
            "source_file_sha256": police["file_sha256"],
            "problem_statement": police["statement"],
            "problem_statement_sha256": police["statement_sha256"],
            "insight": police_insight,
            "insight_sha256": _sha_text(police_insight),
            "insight_origin": "HUMAN_SEEDED",
            "insight_note": "Seeded for real-task audit; not claimed as this user's historical original.",
            "ablation_components": ["structural_simplification", "certificate"],
            "baseline_ids": ["uniform_every_k", "greedy_add_nearest"],
            "structural_model": {
                "objects": ["intersection", "road_segment", "police_platform", "incident", "exit_node"],
                "state_variables": [
                    "platform_locations",
                    "uncovered_nodes",
                    "jurisdiction_assignment",
                    "max_response_time_min",
                ],
                "observations": ["network_graph", "travel_time", "incident_node"],
                "actions": ["place_or_keep_platform", "assign_jurisdiction", "dispatch_to_incident"],
                "transitions": [
                    {
                        "from": "uncovered_nodes",
                        "on": "place_or_keep_platform",
                        "to": "updated_cover",
                        "note": "a 3-minute ball is subtracted from the uncovered set",
                    }
                ],
                "constraints": [
                    "response_time ≤ 3 min at 60 km/h",
                    "one platform blocks at most one exit",
                    "add 2 to 5 platforms in district A analog",
                ],
                "objectives": ["cover all nodes", "then reduce added platforms and imbalance"],
                "uncertainties": ["incident location", "travel-time perturbation"],
                "termination_conditions": ["all nodes inside some 3-minute ball", "budget of added platforms exhausted"],
                "certificates": [
                    {
                        "id": "response_cover",
                        "statement": "Exact future incidents are not required. Covering every node by a 3-minute ball is sufficient.",
                    }
                ],
                "not_forced_state": "no belief over hidden criminals in the covering subproblem",
            },
            "scale": "controlled reduced-scale: 12-node road graph, 3 existing platforms, add ≤3",
        },
        {
            "id": TASK_B,
            "audit_class": "B",
            "category_expected": "B_path_schedule",
            "title": "智能RGV的动态调度策略",
            "contest": "CUMCM",
            "year": 2018,
            "problem_code": "B",
            "stable_id": "CUMCM-2018-B",
            "source": rgv["path"],
            "source_file_sha256": rgv["file_sha256"],
            "supporting_source": rgv_flow["path"],
            "supporting_source_sha256": rgv_flow["file_sha256"],
            "problem_statement": rgv["statement"] + "\n\n" + rgv_flow["statement"],
            "problem_statement_sha256": _sha_text(rgv["statement"] + "\n\n" + rgv_flow["statement"]),
            "insight": rgv_insight,
            "insight_sha256": _sha_text(rgv_insight),
            "insight_origin": "HUMAN_SEEDED",
            "insight_note": "Seeded for real-task audit; not claimed as this user's historical original.",
            "ablation_components": ["blind_spot_fill", "cost_penalty", "structural_simplification"],
            "baseline_ids": ["fixed_order", "greedy_nearest"],
            "structural_model": {
                "objects": ["RGV", "CNC", "raw_part", "finished_part", "linear_track"],
                "state_variables": [
                    "rgv_position",
                    "rgv_busy_until",
                    "cnc_mode",
                    "cnc_remaining_process",
                    "pending_demand",
                    "carried_semi_finished_part",
                    "part_stage_precedence",
                    "finished_after_cleaning",
                ],
                "observations": ["CNC demand signal", "RGV location", "shift clock"],
                "actions": ["move", "load_unload", "wash", "wait"],
                "transitions": [
                    {
                        "from": "pending_demand",
                        "on": "load_unload",
                        "to": "processing_or_cleared",
                        "note": "serving a demand removes one uncovered idle interval",
                    }
                ],
                "constraints": [
                    "RGV one operation at a time",
                    "official Group-1 move/load/process/wash times",
                    "one-process material in the reduced experiment",
                ],
                "objectives": ["maximize completed parts in the horizon", "then cut idle wait"],
                "uncertainties": ["demand arrival times determined by process", "two-process stress case"],
                "termination_conditions": ["horizon reached (reduced 3600 s; official shift 8 h)"],
                "certificates": [
                    {
                        "id": "no_unserved_demand",
                        "statement": "An idle CNC requires compatible material and fixed tools; action trace must conserve parts, stage order and RGV exclusivity.",
                    }
                ],
                "not_forced_state": "no full POMDP belief; demand flags plus remaining process times",
            },
            "scale": "controlled reduced-scale: 4 CNC, Group-1 times, horizon 3600 s vs official 8 h / 8 CNC",
        },
        {
            "id": TASK_C,
            "audit_class": "C",
            "category_expected": "C_geometry_resource",
            "title": "太阳影子定位",
            "contest": "CUMCM",
            "year": 2015,
            "problem_code": "A",
            "stable_id": "CUMCM-2015-A",
            "source": shadow["path"],
            "source_file_sha256": shadow["file_sha256"],
            "attachment_facts": shadow_facts["path"],
            "attachment_facts_sha256": shadow_facts["file_sha256"],
            "problem_statement": shadow["statement"],
            "problem_statement_sha256": shadow["statement_sha256"],
            "insight": shadow_insight,
            "insight_sha256": _sha_text(shadow_insight),
            "insight_origin": "HUMAN_SEEDED",
            "insight_note": "Seeded for real-task audit; not claimed as this user's historical original.",
            "ablation_components": ["certificate", "structural_simplification"],
            "baseline_ids": ["length_only_curve_fit"],
            "observations": shadow_facts["payload"]["observations"],
            "structural_model": {
                "objects": ["vertical_rod", "shadow_tip", "sun_direction", "ground_plane"],
                "state_variables": [
                    "latitude",
                    "longitude",
                    "rod_height",
                    "frame_rotation",
                    "feasible_location_set",
                ],
                "observations": ["Beijing-time shadow-tip coordinates"],
                "actions": ["add_geometric_constraint", "report_feasible_set", "stop_when_set_small"],
                "transitions": [
                    {
                        "from": "feasible_location_set",
                        "on": "add_geometric_constraint",
                        "to": "intersected_feasible_set",
                        "note": "each 2-D shadow tip is a geometric constraint, not a fitting residual to minimize first",
                    }
                ],
                "constraints": [
                    "rod foot origin, ground xy, rod vertical",
                    "solar elevation > 0",
                    "Attachment 1 measurement date 2015-04-18",
                ],
                "objectives": ["report possible locations", "then discuss uniqueness"],
                "uncertainties": ["frame rotation", "short-arc degeneracy"],
                "termination_conditions": [
                    "feasible set small enough to report",
                    "or remaining observations used only as validators",
                ],
                "certificates": [
                    {
                        "id": "feasible_location_set",
                        "statement": "Exact unique (φ,λ) is not required. A small feasible set from geometric constraints is sufficient knowledge.",
                    }
                ],
                "not_forced_state": "no sequential search agent; the state is the feasible set in parameter space",
            },
            "scale": "reduced-scale grid over official Attachment 1 retained rows (9 observations)",
        },
    )


def get_real_task(task_id: str) -> dict[str, Any]:
    for task in real_task_catalog():
        if task["id"] == task_id:
            return task
    raise KeyError(f"UNKNOWN_REAL_TASK:{task_id}")


def all_real_task_ids() -> tuple[str, ...]:
    return tuple(task["id"] for task in real_task_catalog())
