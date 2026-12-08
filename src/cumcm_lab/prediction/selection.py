"""Evidence-aware model ranking with a baseline retention rule."""

from __future__ import annotations

import math
from typing import Any, Sequence


def _metric(result: dict[str, Any], name: str) -> float:
    value = result.get("metrics", {}).get(name)
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        return math.inf
    return float(value)


def _ranking_metric(result: dict[str, Any], name: str) -> float:
    """Return a lower-is-better tie breaker, including higher-is-better R²."""
    value = result.get("metrics", {}).get(name)
    if not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        return math.inf
    number = float(value)
    return -number if name == "r2" else number


def _diagnostic_factors(
    result: dict[str, Any],
) -> tuple[float, float]:
    """Return fold-instability and residual-bias ratios for controlled scoring."""
    stability = result.get("stability", {})
    stability_mean = stability.get("fold_rmse_mean")
    stability_std = stability.get("fold_rmse_std")
    instability = (
        float(stability_std) / max(abs(float(stability_mean)), 1e-12)
        if isinstance(stability_mean, (int, float))
        and isinstance(stability_std, (int, float))
        else 0.0
    )
    residuals = [
        float(item["residual"])
        for item in result.get("predictions", [])
        if isinstance(item, dict)
        and isinstance(item.get("residual"), (int, float))
        and math.isfinite(float(item["residual"]))
    ]
    if residuals:
        mean_residual = sum(residuals) / len(residuals)
        mean_absolute = sum(abs(item) for item in residuals) / len(residuals)
        bias_ratio = abs(mean_residual) / max(mean_absolute, 1e-12)
    else:
        bias_ratio = 0.0
    return max(instability, 0.0), max(bias_ratio, 0.0)


def _selection_score(
    result: dict[str, Any],
    *,
    primary_metric: str,
    complexity_penalty: bool,
) -> float:
    """Combine error with small, explicit stability/dependency/complexity penalties."""
    primary = _metric(result, primary_metric)
    instability, bias_ratio = _diagnostic_factors(result)
    complexity = float(result.get("complexity", 0) or 0)
    parameter_count = float(result.get("parameter_count", 0) or 0)
    dependency = 1.0 if result.get("requires_extra_dependency", False) else 0.0
    penalty = 1.0 + 0.02 * min(instability, 5.0) + 0.01 * min(bias_ratio, 5.0)
    penalty += 0.002 * dependency
    if complexity_penalty:
        penalty += 0.01 * complexity + 0.0001 * min(parameter_count, 1000.0)
    return primary * penalty


def select_model(
    results: Sequence[dict[str, Any]],
    *,
    primary_metric: str,
    secondary_metrics: Sequence[str],
    minimum_improvement: float,
    complexity_penalty: bool,
    baseline_name: str = "last_value",
) -> dict[str, Any]:
    """Rank successful models and avoid unjustified complexity upgrades."""
    successful = [
        result
        for result in results
        if result.get("status") == "succeeded"
        and math.isfinite(_metric(result, primary_metric))
    ]
    if not successful:
        failures = "; ".join(
            f"{item.get('model')}: {item.get('error_message')}" for item in results
        )
        raise ValueError(f"No model completed backtesting successfully. {failures}")
    baseline = next(
        (item for item in successful if item.get("model") == baseline_name),
        min(successful, key=lambda item: (item.get("complexity", 99), _metric(item, primary_metric))),
    )
    baseline_metric = _metric(baseline, primary_metric)

    def rank_key(item: dict[str, Any]) -> tuple[float, ...]:
        score = _selection_score(
            item,
            primary_metric=primary_metric,
            complexity_penalty=complexity_penalty,
        )
        complexity = float(item.get("complexity", 99))
        secondary = tuple(_ranking_metric(item, name) for name in secondary_metrics)
        return (score, *secondary, complexity)

    ranked = sorted(successful, key=rank_key)
    raw_best = ranked[0]
    raw_metric = _metric(raw_best, primary_metric)
    if baseline_metric > 1e-12:
        improvement = (baseline_metric - raw_metric) / abs(baseline_metric)
    elif _ranking_metric(raw_best, primary_metric) > _ranking_metric(baseline, primary_metric) + 1e-12:
        improvement = -1.0
    else:
        improvement = 0.0
    selected = raw_best
    retention_applied = False
    worse_than_baseline = (
        raw_best.get("model") != baseline.get("model")
        and (
            _ranking_metric(raw_best, primary_metric)
            > _ranking_metric(baseline, primary_metric)
            or improvement < 0.0
        )
    )
    if worse_than_baseline or (
        raw_best.get("complexity", 99) > baseline.get("complexity", 99)
        and improvement < minimum_improvement
    ):
        selected = baseline
        retention_applied = True

    ranking: list[dict[str, Any]] = []
    for position, result in enumerate(ranked, start=1):
        metric_value = _metric(result, primary_metric)
        relative = (
            (baseline_metric - metric_value) / abs(baseline_metric)
            if baseline_metric > 1e-12
            else 0.0
        )
        instability_ratio, residual_bias_ratio = _diagnostic_factors(result)
        selection_score = _selection_score(
            result,
            primary_metric=primary_metric,
            complexity_penalty=complexity_penalty,
        )
        ranking.append(
            {
                "rank": position,
                "model": result["model"],
                "metrics": result["metrics"],
                "complexity": result.get("complexity"),
                "parameter_count": result.get("parameter_count"),
                "requires_extra_dependency": result.get("requires_extra_dependency", False),
                "relative_to_baseline": relative,
                "instability_ratio": instability_ratio,
                "residual_bias_ratio": residual_bias_ratio,
                "selection_score": selection_score,
                "warnings": result.get("warnings", []),
            }
        )

    failed = [
        {
            "model": result.get("model"),
            "reason": result.get("error_message") or "model did not succeed",
        }
        for result in results
        if result.get("status") != "succeeded"
    ]
    selected_rank = next(item for item in ranking if item["model"] == selected["model"])
    risks: list[str] = []
    if selected_rank["instability_ratio"] is not None and selected_rank["instability_ratio"] > 0.5:
        risks.append("各折 RMSE 波动较大，存在稳定性风险")
    if selected.get("complexity", 0) >= 4:
        risks.append("所选模型复杂度较高，需额外检查解释性和外推稳定性")
    if primary_metric == "r2":
        risks.append("R² 只应作为补充指标，不能单独证明时间序列预测能力")
    decision = (
        f"选择 {selected['model']}：在相同时间顺序回测中，"
        f"{primary_metric}={_metric(selected, primary_metric):.6g}。"
    )
    if retention_applied:
        if worse_than_baseline:
            decision += (
                f"候选 {raw_best['model']} 在主要指标上劣于 {baseline['model']} "
                f"（改善 {improvement:.2%}），因此保留朴素基线。"
            )
        else:
            decision += (
                f"复杂候选相对 {baseline['model']} 的改善仅为 {improvement:.2%}，"
                "低于配置门槛，因此保留朴素基线。"
            )
    else:
        decision += f"相对 {baseline['model']} 改善 {improvement:.2%}。"
    return {
        "selected_model": selected["model"],
        "baseline_model": baseline["model"],
        "primary_metric": primary_metric,
        "baseline_metric": baseline_metric,
        "selected_metric": _metric(selected, primary_metric),
        "relative_improvement": (
            (baseline_metric - _metric(selected, primary_metric)) / abs(baseline_metric)
            if baseline_metric > 1e-12
            else 0.0
        ),
        "selection_reason": decision,
        "retention_rule_applied": retention_applied,
        "ranking": ranking,
        "failed_models": failed,
        "risks": risks,
        "recommend_upgrade": bool(
            selected["model"] == baseline["model"] and improvement < minimum_improvement
        ),
        "selection_criteria": [
            "primary_metric",
            "secondary_metrics",
            "successful_execution",
            "fold_stability",
            "residual_bias",
            "complexity_and_parameter_count_when_enabled",
            "extra_dependency",
            "minimum_improvement_over_naive_baseline",
        ],
    }
