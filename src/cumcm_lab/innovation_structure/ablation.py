"""Ablation design: which part of the user structure actually pays off."""

from __future__ import annotations

from typing import Any

COMPONENTS = (
    ("early_stop", ("停止", "证书", "stop", "certificate")),
    ("information_gain", ("信息", "自适应", "information", "adaptive")),
    ("blind_spot_fill", ("补", "盲", "未覆盖", "complement")),
    ("path_coupling", ("路径", "联合", "path", "travel")),
    ("threshold_geometry", ("阈值", "几何", "threshold", "disk", "wedge")),
    ("history_state", ("历史", "全部测向", "history")),
    ("prediction", ("预测", "lookahead", "rollout")),
    ("structural_simplification", ("关键点", "骨架", "边界", "不必全部", "逐点", "skeleton", "critical")),
    ("certificate", ("证书", "可行位置", "3分钟", "保证", "certificate", "feasible")),
    ("cost_penalty", ("成本", "无效", "空转", "travel", "cost")),
)


def design_ablation(
    insight: str,
    structural_model: dict[str, Any],
    *,
    components: list[str] | None = None,
) -> dict[str, Any]:
    rows = []
    forced = list(components or [])
    cue_map = {name: cues for name, cues in COMPONENTS}
    for name, cues in COMPONENTS:
        in_insight = any(cue.lower() in insight.lower() for cue in cues)
        required = name in forced or in_insight
        rows.append(
            {
                "drop": name,
                "in_user_insight": in_insight,
                "mapped_from_task": name in forced,
                "question": f"What happens to the metric if {name} is removed?",
                "required": required,
            }
        )
    if forced:
        active = [
            {
                "drop": name,
                "in_user_insight": any(
                    cue.lower() in insight.lower() for cue in cue_map.get(name, ())
                ),
                "mapped_from_task": True,
                "question": f"What happens to the metric if {name} is removed?",
                "required": True,
            }
            for name in forced
        ]
    else:
        active = [row for row in rows if row["required"]]
    if not active:
        active = [
            {
                "drop": "early_stop",
                "in_user_insight": False,
                "mapped_from_task": False,
                "question": "Does a stop rule change the metric even if not in the quote?",
                "required": False,
            }
        ]
    return {
        "schema_version": 1,
        "status": "DESIGNED_NOT_RUN",
        "design_status": "PASS" if any(row.get("required") for row in active) else "PARTIAL",
        "execution_status": "NOT_RUN",
        "effective_input_changed": False,
        "full_model": "user_insight_policy",
        "ablations": active,
        "catalog": rows,
        "answer_target": "which component actually produces the gain",
        "layers": structural_model.get("layers") or [],
    }
