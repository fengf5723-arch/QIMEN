"""Structure-aware selection of one main evaluation and weighting method."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class SelectionContext:
    """Facts used for method choice; no keyword-triggered fixed pipeline."""

    output_type: str = "ranking"
    has_expert_judgment: bool = False
    expert_source_recorded: bool = False
    emphasize_sample_dispersion: bool = False
    emphasize_correlation_conflict: bool = False
    needs_ideal_point_distance: bool = False
    needs_fuzzy_grades: bool = False
    high_indicator_correlation: bool = False
    needs_dimension_reduction: bool = False
    needs_indicator_contributions: bool = True
    ranking_stability_required: bool = True
    object_count: int = 0
    indicator_count: int = 0


@dataclass
class MethodSelection:
    """A deliberately small method set with a written reason."""

    baseline_weight_method: str
    selected_weight_method: str
    selected_evaluation_method: str
    comparison_methods: list[str]
    auxiliary_methods: list[str]
    reasons: list[str]
    cautions: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "baseline_weight_method": self.baseline_weight_method,
            "selected_weight_method": self.selected_weight_method,
            "selected_evaluation_method": self.selected_evaluation_method,
            "comparison_methods": list(self.comparison_methods),
            "auxiliary_methods": list(self.auxiliary_methods),
            "reasons": list(self.reasons),
            "cautions": list(self.cautions),
        }


def select_evaluation_methods(context: SelectionContext) -> MethodSelection:
    """Choose one main method, one weight source, and minimal controls."""
    reasons = ["Equal weighting is retained as the mandatory transparent baseline."]
    cautions: list[str] = []
    if context.has_expert_judgment:
        if not context.expert_source_recorded:
            raise ValueError(
                "Expert judgment was requested but its source is not recorded; "
                "AHP weights cannot be used."
            )
        weight_method = "ahp"
        reasons.append("AHP is selected because real, sourced judgments are available.")
        cautions.append("AHP expresses sourced subjective judgments, not objective fact.")
    elif context.emphasize_correlation_conflict or context.high_indicator_correlation:
        weight_method = "critic"
        reasons.append("CRITIC is selected to represent variability and correlation conflict.")
        cautions.append("High correlation is reported and does not trigger automatic deletion.")
    elif context.emphasize_sample_dispersion:
        weight_method = "entropy"
        reasons.append("Entropy is selected to represent dispersion in the observed sample.")
        cautions.append("Entropy dispersion does not imply real-world importance.")
    else:
        weight_method = "equal"
        reasons.append("No defensible non-equal source was supplied, so equal weights remain main.")
    if context.needs_fuzzy_grades or context.output_type == "grading":
        evaluation_method = "fuzzy"
        reasons.append("Fuzzy evaluation is selected because the output is an explicit grade.")
    elif context.needs_ideal_point_distance:
        evaluation_method = "topsis"
        reasons.append("TOPSIS is selected because distance to sample ideal points is required.")
        cautions.append("TOPSIS depends on the current sample, normalization, and weights.")
    else:
        evaluation_method = "weighted_score"
        reasons.append("Weighted score is selected for transparent additive contributions.")
    auxiliary: list[str] = []
    if context.high_indicator_correlation and context.needs_dimension_reduction:
        if context.object_count <= context.indicator_count:
            cautions.append(
                "PCA auxiliary analysis is withheld because object count is not above "
                "indicator count."
            )
        else:
            auxiliary.append("pca")
            reasons.append("PCA is auxiliary only, to inspect correlated variation structure.")
    comparisons = ["equal_weight_" + evaluation_method]
    if evaluation_method != "weighted_score" and context.needs_indicator_contributions:
        comparisons.append("weighted_score")
    if not context.ranking_stability_required:
        cautions.append(
            "Ranking stability was marked unnecessary, so this selection cannot by itself "
            "support the closed-loop VALIDATED state."
        )
    return MethodSelection(
        "equal",
        weight_method,
        evaluation_method,
        comparisons,
        auxiliary,
        reasons,
        cautions,
    )
