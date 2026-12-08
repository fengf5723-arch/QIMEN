"""Route innovation effort to the main bottleneck without auto-selecting it."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterable


class Bottleneck(str, Enum):
    COMPUTATIONAL_COMPLEXITY = "COMPUTATIONAL_COMPLEXITY"
    SEARCH_SPACE_EXPLOSION = "SEARCH_SPACE_EXPLOSION"
    DATA_SCARCITY = "DATA_SCARCITY"
    UNCERTAINTY = "UNCERTAINTY"
    TEMPORAL_COMPLEXITY = "TEMPORAL_COMPLEXITY"
    SPATIAL_COMPLEXITY = "SPATIAL_COMPLEXITY"
    MODEL_REALISM = "MODEL_REALISM"
    MULTI_OBJECTIVE_CONFLICT = "MULTI_OBJECTIVE_CONFLICT"
    ROBUSTNESS = "ROBUSTNESS"
    INTERPRETABILITY = "INTERPRETABILITY"
    GEOMETRIC_COMPLEXITY = "GEOMETRIC_COMPLEXITY"
    PAIRWISE_COMBINATORICS = "PAIRWISE_COMBINATORICS"
    SIMULATION_COST = "SIMULATION_COST"
    MONTE_CARLO_VARIANCE = "MONTE_CARLO_VARIANCE"
    OPTIMIZATION_SEARCH_SPACE = "OPTIMIZATION_SEARCH_SPACE"
    STATE_EXPLOSION = "STATE_EXPLOSION"
    REDUNDANT_RECOMPUTATION = "REDUNDANT_RECOMPUTATION"
    DATA_QUALITY = "DATA_QUALITY"
    PARAMETER_IDENTIFIABILITY = "PARAMETER_IDENTIFIABILITY"
    NUMERICAL_STABILITY = "NUMERICAL_STABILITY"
    MODEL_MISMATCH = "MODEL_MISMATCH"


@dataclass(frozen=True, slots=True)
class BottleneckAssessment:
    primary: Bottleneck
    rationale: str
    evidence: tuple[str, ...]
    secondary: Bottleneck | None = None


@dataclass(frozen=True, slots=True)
class InnovationDirection:
    direction_id: str
    bottleneck: Bottleneck
    proposal: str
    mathematical_value: str
    baseline_method: str
    comparison_metrics: tuple[str, ...]
    risks: tuple[str, ...]
    structure_probe_ids: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class InnovationRoute:
    bottlenecks: BottleneckAssessment
    candidates: tuple[InnovationDirection, ...]
    deferred: tuple[InnovationDirection, ...]
    user_selection_required: bool = True
    selected_direction_id: str | None = None


def route_innovations(
    assessment: BottleneckAssessment, directions: Iterable[InnovationDirection]
) -> InnovationRoute:
    """Keep candidates tied to the reasoned bottleneck; preserve user authority."""

    if not assessment.rationale.strip():
        raise ValueError("bottleneck assessment needs a mathematical rationale")
    values = tuple(directions)
    if len({item.direction_id for item in values}) != len(values):
        raise ValueError("innovation direction ids must be unique")
    relevant_bottlenecks = {assessment.primary, assessment.secondary}
    candidates = tuple(item for item in values if item.bottleneck in relevant_bottlenecks)
    deferred = tuple(item for item in values if item.bottleneck not in relevant_bottlenecks)
    if not candidates:
        raise ValueError("at least one direction must address the primary or secondary bottleneck")
    for item in candidates:
        if not all(
            (
                item.direction_id.strip(),
                item.proposal.strip(),
                item.mathematical_value.strip(),
                item.baseline_method.strip(),
                item.comparison_metrics,
                item.risks,
            )
        ):
            raise ValueError("each innovation candidate needs value, baseline, metrics, and risks")
    return InnovationRoute(assessment, candidates, deferred)


def confirm_user_selection(route: InnovationRoute, direction_id: str) -> InnovationRoute:
    """Freeze a direction only after an explicit user choice."""

    if direction_id not in {item.direction_id for item in route.candidates}:
        raise ValueError("selected direction is not a routed candidate")
    return replace(route, selected_direction_id=direction_id)
