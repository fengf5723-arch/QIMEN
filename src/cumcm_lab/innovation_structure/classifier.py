"""STRUCTURAL_INNOVATION_CLASSIFIER: is this a state/obs/action/strategy problem?"""

from __future__ import annotations

from typing import Any

FEATURE_LEXICON: dict[str, tuple[str, ...]] = {
    "A_state": (
        "状态", "当前位置", "已观测", "未搜索", "可行域", "剩余", "频道", "电量", "库存",
        "路口", "平台", "节点", "地点", "空闲", "位置",
        "belief", "feasible", "uncovered", "remaining", "channel", "battery", "inventory",
        "state", "history",
    ),
    "B_observation": (
        "观测", "测量", "检测", "测向", "有无信号", "未知", "信息不完全", "逐步",
        "observe", "measure", "sensing", "bearing", "unknown", "partial information",
        "signal", "no signal",
    ),
    "C_action": (
        "移动", "测量", "选择", "清除", "调度", "搜索", "分配", "停止", "换电", "补给",
        "设置", "封锁", "围堵", "上下料", "定位",
        "move", "search", "clear", "schedule", "allocate", "stop", "dispatch", "route", "localize",
    ),
    "D_constraint": (
        "约束", "半径", "距离", "时间窗", "容量", "几何", "成本上限", "阈值", "覆盖",
        "3分钟", "8小时", "时速",
        "constraint", "radius", "distance", "capacity", "geometry", "threshold", "cover",
        "time window",
    ),
    "E_objective": (
        "最短", "最少", "最大", "时间", "距离", "覆盖率", "发现", "成本", "风险", "信息增益",
        "minimize", "maximize", "coverage", "discovery", "cost", "risk", "information gain",
        "virtual time",
    ),
    "F_strategy": (
        "再观测", "更新", "自适应", "在线", "策略", "序贯", "下一动作", "反馈",
        "adaptive", "online", "policy", "sequential", "next action", "feedback", "rollout",
    ),
    "G_innovation": (
        "骨架", "停止规则", "证书", "关键点", "分层", "不必全部", "保证覆盖", "提前停止",
        "certificate", "skeleton", "stopping", "not all points", "guarantee", "structure",
    ),
}

NEGATIVE_LEXICON = (
    "时间序列预测", "纯回归", "调参", "描述统计", "拟合曲线", "机器学习分类准确率",
    "time series forecast", "pure regression", "hyperparameter tuning",
)


def _hits(text: str, words: tuple[str, ...]) -> list[str]:
    lowered = text.lower()
    found = []
    for word in words:
        if word.lower() in lowered:
            found.append(word)
    return found


def classify_structural_innovation(problem: str, insight: str = "") -> dict[str, Any]:
    blob = f"{problem}\n{insight}"
    features: dict[str, Any] = {}
    score = 0
    for key, words in FEATURE_LEXICON.items():
        matched = _hits(blob, words)
        present = bool(matched)
        features[key] = {"present": present, "hits": matched[:8]}
        if present:
            score += 1
    negative = _hits(blob, NEGATIVE_LEXICON)
    if negative and score <= 3:
        score = max(0, score - 1)
    n_features = len(FEATURE_LEXICON)
    ratio = score / n_features
    if ratio >= 0.55:
        label = True
        status = "PASS"
    elif ratio >= 0.35:
        label = True
        status = "PARTIAL"
    else:
        label = False
        status = "FAIL"
    category = "none"
    geo = any(
        w in blob
        for w in ("影子", "接触", "定日镜", "阴影", "geometry", "shadow", "contact", "heliostat")
    )
    search = any(
        w in blob
        for w in (
            "搜索", "测向", "出警", "围堵", "管辖", "封锁", "接收半径",
            "search", "bearing", "clearance",
        )
    ) or (
        ("覆盖" in blob or "cover" in blob.lower())
        and any(w in blob for w in ("半径", "路口", "平台", "圆盘", "骨架", "关键点", "disk", "skeleton"))
    )
    sched = any(
        w in blob
        for w in ("调度", "路径", "补给", "换电", "RGV", "CNC", "上下料", "schedule", "route", "path")
    )
    if any(w in blob for w in ("RGV", "CNC", "上下料")):
        category = "B_path_schedule"
    elif geo and not search:
        category = "C_geometry_resource"
    elif search:
        category = "A_search_coverage"
    elif sched:
        category = "B_path_schedule"
    elif geo:
        category = "C_geometry_resource"
    elif features["A_state"]["present"] and features["C_action"]["present"]:
        category = "B_path_schedule"
    return {
        "schema_version": 1,
        "STRUCTURAL_INNOVATION_TASK": label,
        "status": status,
        "score": score,
        "n_features": n_features,
        "ratio": round(ratio, 3),
        "features": features,
        "negative_hits": negative,
        "category": category,
        "reason": (
            "enough state/obs/action/constraint/objective/strategy/innovation cues"
            if label
            else "too few structural-innovation cues; may be forecast/regression/descriptive"
        ),
    }
