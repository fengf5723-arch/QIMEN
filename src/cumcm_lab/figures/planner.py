"""Reviewer-first selection of figure modalities from registered evidence."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable

from .reviewer_memory import REVIEWER_MEMORY, ReviewerConcern
from .style import resolve_language
from .semantics import (
    DataSemantics,
    FigureImportance,
    FigureIntent,
    FigureMode,
    FigureRole,
    FigureSelectionRequest,
    FigureValueSignals,
    ResultType,
    VisualizationCandidate,
    annotation_policy,
    assess_figure_value,
    detect_result_type,
    figure_priority,
    select_figure,
)


@dataclass(frozen=True)
class TemplateCandidate:
    template_id: str
    modality: str
    primary_role: str
    page_cost: int
    evidence_keys: tuple[str, ...]
    reviewer_focus: str
    figure_role: FigureRole = FigureRole.RESULT
    importance: FigureImportance = FigureImportance.MEDIUM
    innovation_visible: bool = False


TEMPLATE_LIBRARY: tuple[TemplateCandidate, ...] = (
    TemplateCandidate("trend-uncertainty", "trend_uncertainty", "conclusion", 2, ("series", "interval"), "prediction-main-effect", FigureRole.UNCERTAINTY, FigureImportance.HIGH),
    TemplateCandidate("model-comparison", "model_comparison", "conclusion", 1, ("model_metrics", "baseline"), "model-choice", FigureRole.COMPARISON, FigureImportance.HIGH),
    TemplateCandidate("residual-diagnostic", "residual_diagnostic", "diagnostic", 1, ("residuals", "diagnostics"), "model-adequacy", FigureRole.DIAGNOSTIC),
    TemplateCandidate("sensitivity-robustness", "sensitivity_robustness", "robustness", 2, ("scenarios", "perturbations"), "robustness", FigureRole.SENSITIVITY),
    TemplateCandidate("pareto-feasible-region", "pareto_feasible_region", "conclusion", 2, ("feasible_points", "frontier"), "feasibility-optimality", FigureRole.OPTIMIZATION, FigureImportance.HIGH),
    TemplateCandidate("heatmap-ranking-stability", "heatmap_ranking_stability", "robustness", 2, ("stability_matrix", "rankings"), "ranking-stability", FigureRole.SENSITIVITY),
    TemplateCandidate("structure-path-2d3d", "structure_path_2d3d", "conclusion", 2, ("structure", "path"), "structure-certificate", FigureRole.STRUCTURE, FigureImportance.HIGH, True),
    TemplateCandidate("mechanism-strategy", "mechanism_strategy", "mechanism", 2, ("mechanism", "workflow"), "mechanism-strategy", FigureRole.MECHANISM, FigureImportance.HIGH, True),
    TemplateCandidate("threshold-phase", "threshold_phase", "conclusion", 1, ("ordered_values", "threshold"), "threshold-phase", FigureRole.STRUCTURE, FigureImportance.HIGH, True),
    TemplateCandidate("search-space-compression", "search_space_compression", "explanatory", 1, ("search_space_counts",), "innovation-search-compression", FigureRole.STRUCTURE, FigureImportance.HIGH, True),
)


@dataclass(frozen=True)
class PlanningRequest:
    task_type: str
    claim_type: str
    core_conclusion: str
    available_evidence: frozenset[str]
    reviewer_risks: tuple[str, ...] = ()
    max_figures: int = 4
    page_budget: int = 7
    prefer_table_for_exact_values: bool = True
    explicit_modalities: tuple[str, ...] = ()
    result_type: ResultType | str = ResultType.EMPIRICAL
    registered_repeats: int = 0
    figure_mode: FigureMode | str = FigureMode.REDESIGN
    data_semantics: DataSemantics | str | None = None
    value_signals: FigureValueSignals | None = None
    visualization_candidates: tuple[VisualizationCandidate, ...] = ()
    reader_takeaway: str | None = None
    language: str = "zh"
    contest: str | None = None

    def __post_init__(self) -> None:
        if not self.task_type.strip() or not self.claim_type.strip():
            raise ValueError("task_type and claim_type are required")
        if not self.core_conclusion.strip():
            raise ValueError("core_conclusion is required")
        if self.max_figures < 0 or self.page_budget < 0:
            raise ValueError("figure and page budgets cannot be negative")
        if self.registered_repeats < 0:
            raise ValueError("registered_repeats cannot be negative")
        detect_result_type(self.result_type)
        _figure_mode(self.figure_mode)
        if self.data_semantics is not None:
            _data_semantics(self.data_semantics)
        resolve_language(self.language, contest=self.contest)


def _figure_mode(value: FigureMode | str) -> FigureMode:
    if isinstance(value, FigureMode):
        return value
    return FigureMode(value.strip().upper())


def _data_semantics(value: DataSemantics | str) -> DataSemantics:
    if isinstance(value, DataSemantics):
        return value
    return DataSemantics(value.strip().lower())


def _visualization_for(
    candidate: TemplateCandidate, request: PlanningRequest
) -> VisualizationCandidate | None:
    mapping = {
        "search_space_compression": {"search_space_compression", "pruning"},
        "threshold_phase": {"threshold_phase", "monotonicity"},
        "structure_path_2d3d": {"geometry"},
        "pareto_feasible_region": {"feasible_region"},
        "mechanism_strategy": {"state_transition"},
    }
    candidate_types = mapping.get(candidate.modality, set())
    return next(
        (
            item
            for item in request.visualization_candidates
            if item.candidate_type in candidate_types
        ),
        None,
    )


def _concerns(request: PlanningRequest) -> tuple[ReviewerConcern, ...]:
    task = request.task_type.strip().lower()
    claim = request.claim_type.strip().lower()
    matched = [
        item
        for item in REVIEWER_MEMORY
        if task in item.task_types and (claim in item.claim_types or claim == "general")
    ]
    risk_text = " ".join(request.reviewer_risks).lower()
    for item in REVIEWER_MEMORY:
        if item in matched:
            continue
        if item.concern_id.lower() in risk_text or any(
            token.replace("_", " ") in risk_text for token in item.evidence_roles
        ):
            matched.append(item)
    return tuple(matched)


def _evidence_coverage(candidate: TemplateCandidate, available: frozenset[str]) -> float:
    if not candidate.evidence_keys:
        return 1.0
    return len(set(candidate.evidence_keys).intersection(available)) / len(candidate.evidence_keys)


def _score(
    candidate: TemplateCandidate,
    concern: ReviewerConcern | None,
    request: PlanningRequest,
) -> tuple[float, list[str]]:
    coverage = _evidence_coverage(candidate, request.available_evidence)
    reasons: list[str] = []
    if coverage == 0:
        return -100.0, ["no registered evidence for this modality"]
    score = 4.0 * coverage
    reasons.append(f"evidence coverage {coverage:.0%}")
    if concern is not None:
        score += 4.0
        reasons.append(f"resolves reviewer concern {concern.concern_id}")
    if candidate.modality in request.explicit_modalities:
        score += 2.0
        reasons.append("explicitly requested modality")
    visual_candidate = _visualization_for(candidate, request)
    if visual_candidate is not None:
        score += 7.0
        reasons.append(
            f"makes registered {visual_candidate.candidate_type} structure judge-visible"
        )
    if candidate.primary_role == "conclusion":
        score += 1.5
        reasons.append("carries primary conclusion evidence")
    if coverage < 1.0:
        score -= 2.5
        reasons.append("partial evidence: missing fields must remain visibly absent")
    if request.prefer_table_for_exact_values and candidate.modality == "model_comparison":
        score -= 0.5
        reasons.append("exact values remain in the companion table")
    score -= 0.25 * candidate.page_cost
    return score, reasons


def plan_figures(
    request: PlanningRequest,
    *,
    language: str | None = None,
    contest: str | None = None,
) -> dict[str, Any]:
    """Select a small non-redundant figure set or explicitly select no figure."""

    effective_language = resolve_language(
        language if language is not None else request.language,
        contest=contest if contest is not None else request.contest,
    )
    concerns = _concerns(request)
    value_signals = request.value_signals or FigureValueSignals(
        evidence=bool(request.available_evidence),
        structure_discovery=bool(request.visualization_candidates),
        innovation_visibility=bool(request.visualization_candidates),
    )
    value_decision = assess_figure_value(value_signals)
    result_type = detect_result_type(request.result_type)
    policy = annotation_policy(result_type, registered_repeats=request.registered_repeats)
    if value_decision.decision == "NO_FIGURE_NEEDED":
        return {
            "schema_version": 2,
            "language": effective_language,
            "decision": "NO_FIGURE_NEEDED",
            "core_conclusion": request.core_conclusion,
            "result_type": result_type.value,
            "figure_value": {
                "satisfied_dimensions": [],
                "reason": value_decision.reason,
            },
            "selected": [],
            "rejected": [],
            "unresolved_reviewer_concerns": [
                {
                    "concern_id": item.concern_id,
                    "question": item.question,
                    "risk": item.risk_if_omitted,
                }
                for item in concerns
            ],
            "page_cost_used": 0,
            "no_figure_reason": value_decision.reason,
        }
    concern_by_id = {item.concern_id: item for item in concerns}
    ranked: list[dict[str, Any]] = []
    for candidate in TEMPLATE_LIBRARY:
        concern = concern_by_id.get(candidate.reviewer_focus)
        score, reasons = _score(candidate, concern, request)
        ranked.append(
            {
                "template_id": candidate.template_id,
                "modality": candidate.modality,
                "evidence_role": candidate.primary_role,
                "reviewer_question": concern.question if concern else None,
                "reviewer_risk": concern.risk_if_omitted if concern else None,
                "page_cost": candidate.page_cost,
                "score": round(score, 3),
                "reasons": reasons,
                "missing_evidence": sorted(set(candidate.evidence_keys) - request.available_evidence),
            }
        )
    ranked.sort(key=lambda item: (-item["score"], item["template_id"]))

    selected: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    used_focus: set[str] = set()
    used_modalities: set[str] = set()
    budget = 0
    for item in ranked:
        candidate = next(x for x in TEMPLATE_LIBRARY if x.template_id == item["template_id"])
        reason: str | None = None
        if item["score"] <= 0:
            reason = "insufficient reviewer value or evidence"
        elif len(selected) >= request.max_figures:
            reason = "figure-count budget reached"
        elif budget + int(item["page_cost"]) > request.page_budget:
            reason = "page budget reached"
        elif candidate.reviewer_focus in used_focus:
            reason = "redundant reviewer question"
        elif item["modality"] in used_modalities:
            reason = "duplicate modality"
        if reason is not None:
            rejected.append({**item, "rejection_reason": reason})
            continue
        visual_candidate = _visualization_for(candidate, request)
        question = (
            str(item["reviewer_question"])
            if item["reviewer_question"]
            else visual_candidate.message
            if visual_candidate is not None
            else f"What does {candidate.modality} reveal that prose or a table hides?"
        )
        evidence_source = (
            visual_candidate.source_refs
            if visual_candidate is not None
            else tuple(sorted(request.available_evidence))
        )
        intent = FigureIntent(
            figure_id=f"FIG-PLAN-{len(selected) + 1:02d}",
            question_answered=question,
            reader_takeaway=(request.reader_takeaway or request.core_conclusion).strip(),
            evidence_source=evidence_source,
            figure_role=candidate.figure_role,
            importance=candidate.importance,
        )
        priority = figure_priority(
            intent.figure_role,
            intent.importance,
            innovation_visible=candidate.innovation_visible,
        )
        data_semantics = (
            _data_semantics(request.data_semantics)
            if request.data_semantics is not None
            else DataSemantics.OPTIMIZATION
            if candidate.modality in {"pareto_feasible_region", "search_space_compression"}
            else DataSemantics.TIME
            if candidate.modality in {"trend_uncertainty", "threshold_phase"}
            else DataSemantics.WORKFLOW
            if candidate.modality == "mechanism_strategy"
            else DataSemantics.CATEGORY
        )
        selection = select_figure(
            FigureSelectionRequest(
                mode=_figure_mode(request.figure_mode),
                data_semantics=data_semantics,
                result_type=result_type,
                current_chart_type=(candidate.modality if _figure_mode(request.figure_mode) is FigureMode.BEAUTIFY else None),
                visualization_candidate=visual_candidate,
            )
        )
        selected.append(
            {
                **item,
                "priority": priority.value,
                "result_type": result_type.value,
                "figure_intent": {
                    "figure_id": intent.figure_id,
                    "question_answered": intent.question_answered,
                    "reader_takeaway": intent.reader_takeaway,
                    "evidence_source": list(intent.evidence_source),
                    "figure_role": intent.figure_role.value,
                    "importance": intent.importance.value,
                },
                "chart_selection": {
                    "primary": selection.primary,
                    "alternatives": list(selection.alternatives),
                    "rationale": selection.rationale,
                    "preserves_chart_type": selection.preserves_chart_type,
                },
                "annotation_policy": {
                    "uncertainty_allowed": policy.uncertainty_allowed,
                    "significance_allowed": policy.significance_allowed,
                    "effect_size_allowed": policy.effect_size_allowed,
                    "requirements": list(policy.requirements),
                },
                "user_original_idea": (
                    visual_candidate.user_original_idea
                    if visual_candidate is not None
                    else None
                ),
            }
        )
        used_focus.add(candidate.reviewer_focus)
        used_modalities.add(str(item["modality"]))
        budget += int(item["page_cost"])

    unresolved = [
        {
            "concern_id": concern.concern_id,
            "question": concern.question,
            "risk": concern.risk_if_omitted,
        }
        for concern in concerns
        if concern.concern_id not in used_focus
    ]
    no_figure_reason = None
    if not selected:
        no_figure_reason = (
            "No candidate has sufficient registered evidence and reviewer value; "
            "retain prose/table evidence or collect evidence before plotting."
        )
    return {
        "schema_version": 2,
        "language": effective_language,
        "decision": "FIGURES_SELECTED" if selected else "NO_FIGURE_NEEDED",
        "core_conclusion": request.core_conclusion,
        "result_type": result_type.value,
        "figure_value": {
            "satisfied_dimensions": list(value_decision.satisfied_dimensions),
            "reason": value_decision.reason,
        },
        "selected": selected,
        "rejected": rejected,
        "unresolved_reviewer_concerns": unresolved,
        "page_cost_used": budget,
        "no_figure_reason": no_figure_reason,
    }


def evidence_keys(items: Iterable[str]) -> frozenset[str]:
    return frozenset(str(item).strip().lower() for item in items if str(item).strip())
