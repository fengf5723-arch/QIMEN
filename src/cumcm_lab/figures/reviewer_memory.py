"""Domain reviewer questions used by the Figure Planner."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ReviewerConcern:
    concern_id: str
    task_types: tuple[str, ...]
    claim_types: tuple[str, ...]
    question: str
    evidence_roles: tuple[str, ...]
    preferred_modalities: tuple[str, ...]
    required_evidence_any: tuple[str, ...]
    risk_if_omitted: str


REVIEWER_MEMORY: tuple[ReviewerConcern, ...] = (
    ReviewerConcern(
        "prediction-main-effect",
        ("prediction",),
        ("forecast", "trend"),
        "Does the claimed trajectory remain visible together with its uncertainty and validation boundary?",
        ("conclusion", "robustness"),
        ("trend_uncertainty",),
        ("series", "interval"),
        "A point forecast may be mistaken for a certain future fact.",
    ),
    ReviewerConcern(
        "model-choice",
        ("prediction", "statistics", "evaluation"),
        ("comparison", "model_selection"),
        "Is the selected model or method better than a same-protocol baseline by a meaningful amount?",
        ("conclusion", "diagnostic"),
        ("model_comparison",),
        ("model_metrics", "baseline"),
        "Selection can look arbitrary or tuned to one metric.",
    ),
    ReviewerConcern(
        "model-adequacy",
        ("prediction", "statistics"),
        ("fit", "association", "forecast"),
        "Do residuals or calibration reveal structure that invalidates the headline model?",
        ("diagnostic",),
        ("residual_diagnostic",),
        ("residuals", "diagnostics"),
        "A headline metric can hide bias, heteroscedasticity, or influential cases.",
    ),
    ReviewerConcern(
        "robustness",
        ("prediction", "optimization", "evaluation", "statistics"),
        ("comparison", "ranking", "decision", "association", "forecast"),
        "Does the conclusion survive plausible parameter, sample, weight, or scenario changes?",
        ("robustness", "sensitivity"),
        ("sensitivity_robustness",),
        ("scenarios", "perturbations"),
        "The result may be an artifact of one arbitrary configuration.",
    ),
    ReviewerConcern(
        "feasibility-optimality",
        ("optimization",),
        ("decision", "tradeoff", "optimality"),
        "Where is the recommended decision relative to feasibility, trade-offs, bounds, and evaluated alternatives?",
        ("conclusion", "robustness"),
        ("pareto_feasible_region",),
        ("feasible_points", "frontier"),
        "A solver label can be misread as a verified or global optimum.",
    ),
    ReviewerConcern(
        "ranking-stability",
        ("evaluation",),
        ("ranking", "classification"),
        "Are the top objects stable across admissible methods, weights, and perturbations?",
        ("conclusion", "robustness"),
        ("heatmap_ranking_stability",),
        ("stability_matrix", "rankings"),
        "A single score ordering can overstate an unstable ranking.",
    ),
    ReviewerConcern(
        "structure-certificate",
        ("optimization", "graph_network", "geometry"),
        ("path", "structure", "connectivity", "decision"),
        "Can the claimed path, network, spatial relation, or solution structure be inspected directly?",
        ("conclusion", "explanatory"),
        ("structure_path_2d3d",),
        ("structure", "path"),
        "A table of node IDs or coordinates may not reveal topology or spatial ambiguity.",
    ),
    ReviewerConcern(
        "mechanism-strategy",
        ("prediction", "optimization", "evaluation", "statistics", "graph_network", "geometry"),
        ("mechanism", "workflow", "assumption"),
        "Which mechanism, abstraction, or strategy links the inputs to the evidence-producing calculation?",
        ("mechanism", "process", "explanatory"),
        ("mechanism_strategy",),
        ("mechanism", "workflow"),
        "The reader may not understand what is assumed versus what is measured or computed.",
    ),
)


def relevant_concerns(task_type: str, claim_type: str) -> tuple[ReviewerConcern, ...]:
    task = task_type.strip().lower()
    claim = claim_type.strip().lower()
    return tuple(
        item
        for item in REVIEWER_MEMORY
        if task in item.task_types and (claim in item.claim_types or claim == "general")
    )
