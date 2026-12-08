"""Split statistical workflow implementation; behavior preserved from v0.5.1."""


from dataclasses import dataclass, field
from typing import Any




@dataclass
class StatisticsEvidence:
    """Table-ready output of one complete method-execution stage."""

    task_type: str
    selected_model: str
    baseline_type: str
    estimation_method: str
    decision_reason: str
    coefficient_rows: list[dict[str, Any]] = field(default_factory=list)
    diagnostic_rows: list[dict[str, Any]] = field(default_factory=list)
    diagnostic_payload: dict[str, Any] = field(default_factory=dict)
    model_comparison_rows: list[dict[str, Any]] = field(default_factory=list)
    hypothesis_rows: list[dict[str, Any]] = field(default_factory=list)
    effect_size_rows: list[dict[str, Any]] = field(default_factory=list)
    primary_results: dict[str, Any] = field(default_factory=dict)
    robustness: dict[str, Any] = field(default_factory=dict)
    validation_flags: dict[str, bool] = field(default_factory=dict)
    correlation_rows: list[dict[str, Any]] = field(default_factory=list)
    vif_rows: list[dict[str, Any]] = field(default_factory=list)
    regularization_path_rows: list[dict[str, Any]] = field(default_factory=list)
    prediction_rows: list[dict[str, Any]] = field(default_factory=list)
    bootstrap_rows: list[dict[str, Any]] = field(default_factory=list)
    bootstrap_values: list[float] = field(default_factory=list)
    binary_truth: list[int] = field(default_factory=list)
    binary_probability: list[float] = field(default_factory=list)
    warnings: list[dict[str, str]] = field(default_factory=list)
