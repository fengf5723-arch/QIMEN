"""Permissive exploration records with evidence-based promotion boundaries.

This module does not grant Modeling Authority, write a Claim, mutate a project,
or replace the canonical Modeling Reasoning P0 gate.  It keeps early ideas
reversible and structures only the evidence needed to decide whether a
candidate is worth formal validation and eventual P0 evaluation.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterable, Mapping


class IdeaAttribution(str, Enum):
    """Who supplied a statement or transformation."""

    USER_ORIGINAL = "USER_ORIGINAL"
    AI_FORMALIZATION = "AI_FORMALIZATION"
    AI_HYPOTHESIS = "AI_HYPOTHESIS"
    MIXED = "MIXED"


class EvidenceStatus(str, Enum):
    """Exploration evidence status; none of these grants publication authority."""

    UNTESTED = "UNTESTED"
    TESTED = "TESTED"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    INDETERMINATE = "INDETERMINATE"


class CandidateRole(str, Enum):
    """Distinct reasoning jobs; role coverage is advisory, not a hard gate."""

    CANDIDATE = "CANDIDATE"
    RIVAL = "RIVAL"
    FALSIFIER = "FALSIFIER"


class FailureType(str, Enum):
    MATHEMATICAL_FAILURE = "MATHEMATICAL_FAILURE"
    EMPIRICAL_FAILURE = "EMPIRICAL_FAILURE"
    COMPUTATIONAL_FAILURE = "COMPUTATIONAL_FAILURE"
    ASSUMPTION_FAILURE = "ASSUMPTION_FAILURE"
    VALIDATION_FAILURE = "VALIDATION_FAILURE"
    SCOPE_FAILURE = "SCOPE_FAILURE"
    IMPLEMENTATION_FAILURE = "IMPLEMENTATION_FAILURE"
    RESOURCE_FAILURE = "RESOURCE_FAILURE"


STRUCTURAL_LENSES = (
    "monotonicity",
    "dominance",
    "bounds",
    "conservation",
    "symmetry",
    "cuts_or_bottlenecks",
    "time_expansion",
    "event_ordering",
    "state_compression",
    "path_compression",
    "unit_cost_benefit",
    "marginal_return",
    "convexity_or_concavity",
    "decomposability",
    "stages",
    "first_passage",
    "thresholds",
    "equivalent_transformations",
    "extreme_cases",
    "counterexamples",
)


@dataclass(frozen=True, slots=True)
class IdeaTrace:
    """An immutable original idea plus an explicitly attributed formalization."""

    idea_id: str
    question_id: str
    raw_text: str
    source_attribution: IdeaAttribution
    attribution: IdeaAttribution
    formalization_id: str | None = None
    core_relation: str = ""
    mathematical_form: str = ""
    assumptions: tuple[str, ...] = ()
    user_confirmed_interpretation: bool = False


@dataclass(frozen=True, slots=True)
class Hypothesis:
    """A lightweight, falsifiable proposal rather than a finding."""

    hypothesis_id: str
    source_idea_id: str
    statement: str
    supporting_intuition: str
    rival: str
    observable_prediction: str
    cheap_falsifier: str
    scope: str
    alternatives_unnecessary_reason: str | None = None
    attribution: IdeaAttribution = IdeaAttribution.AI_HYPOTHESIS
    evidence_status: EvidenceStatus = EvidenceStatus.UNTESTED


@dataclass(frozen=True, slots=True)
class Candidate:
    """A computable mathematical delta that is eligible for comparison."""

    candidate_id: str
    hypothesis_id: str
    problem_connection: str
    mathematical_definition: str
    mathematical_delta: str
    computable: bool
    validation_plan: str
    key_assumptions: tuple[str, ...]
    known_weakness: str
    role: CandidateRole = CandidateRole.CANDIDATE
    evidence_status: EvidenceStatus = EvidenceStatus.UNTESTED


@dataclass(frozen=True, slots=True)
class StructuralInsight:
    """A compact record that every cheap structural lens was actually attempted."""

    question_id: str
    status: str
    probes: tuple[tuple[str, str], ...]
    useful_findings: tuple[tuple[str, str], ...]
    no_useful_reason: str | None = None


@dataclass(frozen=True, slots=True)
class SelectionRecord:
    """A reversible selection proposal, not a publication decision."""

    selected_candidate_id: str
    considered_candidate_ids: tuple[str, ...]
    rationale: str
    known_weakness: str
    blind_critique: str = ""
    alternatives_unnecessary_reason: str | None = None


@dataclass(frozen=True, slots=True)
class PromotionAssessment:
    """Non-mutating evidence assessment for a promotion boundary."""

    ready: bool
    missing: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class FailureLearning:
    """Transparent failure semantics and any reusable reasoning residue."""

    failure_type: FailureType
    what_happened: str
    why_failed: str
    evidence_refs: tuple[str, ...]
    what_rules_out: str
    revealed_structure: str
    next_hypothesis: str
    model_implication: str
    retention: str


def _required_text(value: str) -> bool:
    return bool(value.strip())


def build_structural_insight(
    *,
    question_id: str,
    probes: Mapping[str, str],
    no_useful_reason: str | None = None,
) -> StructuralInsight:
    """Normalize the pre-freeze structure probe without manufacturing novelty."""

    if not _required_text(question_id):
        raise ValueError("question_id is required")
    missing = [lens for lens in STRUCTURAL_LENSES if lens not in probes]
    unexpected = sorted(set(probes) - set(STRUCTURAL_LENSES))
    if missing:
        raise ValueError("missing structural probes: " + ", ".join(missing))
    if unexpected:
        raise ValueError("unknown structural probes: " + ", ".join(unexpected))
    normalized: list[tuple[str, str]] = []
    useful: list[tuple[str, str]] = []
    empty_markers = {"NONE", "NOT_APPLICABLE", "NO_USEFUL_STRUCTURE_FOUND"}
    for lens in STRUCTURAL_LENSES:
        finding = probes[lens].strip()
        if not finding:
            raise ValueError(f"structural probe {lens} has no recorded outcome")
        normalized.append((lens, finding))
        if finding.upper() not in empty_markers:
            useful.append((lens, finding))
    if not useful and not _required_text(no_useful_reason or ""):
        raise ValueError("NO_USEFUL_STRUCTURE_FOUND requires a concise reason")
    return StructuralInsight(
        question_id=question_id,
        status="USEFUL_STRUCTURE_FOUND" if useful else "NO_USEFUL_STRUCTURE_FOUND",
        probes=tuple(normalized),
        useful_findings=tuple(useful),
        no_useful_reason=no_useful_reason.strip() if no_useful_reason else None,
    )


def assess_candidate_role_coverage(
    candidates: Iterable[Candidate],
) -> PromotionAssessment:
    """Report missing reasoning roles without forcing them into every simple problem."""

    roles = {candidate.role for candidate in candidates}
    missing = tuple(
        f"candidate_role_{role.value.lower()}"
        for role in CandidateRole
        if role not in roles
    )
    return PromotionAssessment(not missing, missing)


def capture_human_idea(idea_id: str, question_id: str, raw_text: str) -> IdeaTrace:
    """Freeze a user's exact words before exposing AI alternatives."""

    if not _required_text(idea_id) or not _required_text(question_id):
        raise ValueError("idea_id and question_id are required")
    if not _required_text(raw_text):
        raise ValueError("raw human idea is empty")
    return IdeaTrace(
        idea_id=idea_id,
        question_id=question_id,
        raw_text=raw_text,
        source_attribution=IdeaAttribution.USER_ORIGINAL,
        attribution=IdeaAttribution.USER_ORIGINAL,
    )


def formalize_human_idea(
    idea: IdeaTrace,
    *,
    formalization_id: str,
    core_relation: str,
    mathematical_form: str,
    assumptions: Iterable[str] = (),
    user_confirmed_interpretation: bool = False,
) -> IdeaTrace:
    """Attach an AI formalization without changing the original text or origin."""

    if idea.source_attribution is not IdeaAttribution.USER_ORIGINAL:
        raise ValueError("formalize_human_idea requires a user-origin idea")
    if not _required_text(formalization_id):
        raise ValueError("formalization_id is required")
    if not _required_text(core_relation) or not _required_text(mathematical_form):
        raise ValueError("core relation and mathematical form are required")
    return replace(
        idea,
        attribution=IdeaAttribution.AI_FORMALIZATION,
        formalization_id=formalization_id,
        core_relation=core_relation,
        mathematical_form=mathematical_form,
        assumptions=tuple(value for value in assumptions if _required_text(value)),
        user_confirmed_interpretation=user_confirmed_interpretation,
    )


def assess_hypothesis_promotion(hypothesis: Hypothesis) -> PromotionAssessment:
    """Check the small packet needed for HYPOTHESIS → CANDIDATE."""

    missing: list[str] = []
    required = {
        "source_idea_id": hypothesis.source_idea_id,
        "statement": hypothesis.statement,
        "supporting_intuition": hypothesis.supporting_intuition,
        "observable_prediction": hypothesis.observable_prediction,
        "cheap_falsifier": hypothesis.cheap_falsifier,
        "scope": hypothesis.scope,
    }
    missing.extend(name for name, value in required.items() if not _required_text(value))
    if not _required_text(hypothesis.rival) and not _required_text(
        hypothesis.alternatives_unnecessary_reason or ""
    ):
        missing.append("rival_or_alternatives_unnecessary_reason")
    return PromotionAssessment(not missing, tuple(missing))


def assess_candidate_readiness(candidate: Candidate) -> PromotionAssessment:
    """Check the mathematical packet needed before candidate comparison."""

    missing: list[str] = []
    required = {
        "problem_connection": candidate.problem_connection,
        "mathematical_definition": candidate.mathematical_definition,
        "mathematical_delta": candidate.mathematical_delta,
        "validation_plan": candidate.validation_plan,
        "known_weakness": candidate.known_weakness,
    }
    missing.extend(name for name, value in required.items() if not _required_text(value))
    if not candidate.computable:
        missing.append("computable")
    if not candidate.key_assumptions:
        missing.append("key_assumptions")
    return PromotionAssessment(not missing, tuple(missing))


def assess_candidate_selection(
    candidates: Iterable[Candidate],
    selection: SelectionRecord,
) -> PromotionAssessment:
    """Check CANDIDATE → SELECTED_FOR_VALIDATION without granting authority."""

    values = tuple(candidates)
    ids = tuple(item.candidate_id for item in values)
    missing: list[str] = []
    if len(ids) != len(set(ids)):
        missing.append("unique_candidate_ids")
    if selection.selected_candidate_id not in ids:
        missing.append("selected_candidate_exists")
    considered = tuple(dict.fromkeys(selection.considered_candidate_ids))
    if not considered or selection.selected_candidate_id not in considered:
        missing.append("considered_candidate_ids")
    if any(identifier not in ids for identifier in considered):
        missing.append("considered_candidates_exist")
    selected = next(
        (item for item in values if item.candidate_id == selection.selected_candidate_id),
        None,
    )
    if selected is not None:
        readiness = assess_candidate_readiness(selected)
        missing.extend(f"selected_candidate_{name}" for name in readiness.missing)
    if not _required_text(selection.rationale):
        missing.append("selection_rationale")
    if not _required_text(selection.known_weakness):
        missing.append("known_weakness")
    if len(considered) <= 1:
        if not _required_text(selection.alternatives_unnecessary_reason or ""):
            missing.append("alternatives_unnecessary_reason")
    elif not _required_text(selection.blind_critique):
        missing.append("blind_critique")
    return PromotionAssessment(not missing, tuple(dict.fromkeys(missing)))


def _normalized_delta(value: str) -> str:
    return " ".join(value.casefold().split())


def distinct_candidates_by_delta(
    candidates: Iterable[Candidate],
) -> tuple[tuple[Candidate, ...], dict[str, str]]:
    """Collapse only candidates that declare the same mathematical delta.

    This is deliberately lexical and auditable.  It does not pretend to solve
    semantic equivalence; a blind reviewer must still challenge suspiciously
    similar deltas.
    """

    distinct: list[Candidate] = []
    first_by_delta: dict[str, str] = {}
    collapsed: dict[str, str] = {}
    for candidate in candidates:
        signature = _normalized_delta(candidate.mathematical_delta)
        if not signature:
            signature = f"candidate:{candidate.candidate_id}"
        existing = first_by_delta.get(signature)
        if existing is None:
            first_by_delta[signature] = candidate.candidate_id
            distinct.append(candidate)
        else:
            collapsed[candidate.candidate_id] = existing
    return tuple(distinct), collapsed


def record_failure_learning(
    *,
    failure_type: FailureType,
    what_happened: str,
    why_failed: str,
    evidence_refs: Iterable[str] = (),
    what_rules_out: str = "",
    revealed_structure: str = "",
    next_hypothesis: str = "",
) -> FailureLearning:
    """Classify what a failure can and cannot say about the model."""

    if not _required_text(what_happened) or not _required_text(why_failed):
        raise ValueError("failure observation and diagnosis are required")
    if failure_type in {
        FailureType.IMPLEMENTATION_FAILURE,
        FailureType.RESOURCE_FAILURE,
    }:
        implication = "DOES_NOT_REFUTE_MODEL"
    elif failure_type is FailureType.COMPUTATIONAL_FAILURE:
        implication = "LIMITS_METHOD_OR_BUDGET"
    elif failure_type is FailureType.VALIDATION_FAILURE:
        implication = "TEST_IS_INDETERMINATE"
    else:
        implication = "MAY_REFUTE_CANDIDATE"
    reusable = any(
        _required_text(value) for value in (what_rules_out, revealed_structure, next_hypothesis)
    )
    return FailureLearning(
        failure_type=failure_type,
        what_happened=what_happened,
        why_failed=why_failed,
        evidence_refs=tuple(value for value in evidence_refs if _required_text(value)),
        what_rules_out=what_rules_out,
        revealed_structure=revealed_structure,
        next_hypothesis=next_hypothesis,
        model_implication=implication,
        retention="REASONING_ASSET" if reusable else "RUN_LOG_ONLY",
    )


def choose_adaptive_rigor(
    *,
    epistemic_risk: str,
    reversible: bool,
    approaching_authority: bool,
    validation_cost: str,
) -> str:
    """Choose rigor from risk, reversibility and boundary proximity."""

    risk = epistemic_risk.upper()
    cost = validation_cost.upper()
    if risk not in {"LOW", "MEDIUM", "HIGH"}:
        raise ValueError("epistemic_risk must be LOW, MEDIUM, or HIGH")
    if cost not in {"LOW", "MEDIUM", "HIGH"}:
        raise ValueError("validation_cost must be LOW, MEDIUM, or HIGH")
    if approaching_authority:
        return "FORMAL_VALIDATION"
    if risk == "HIGH" or not reversible or (risk == "MEDIUM" and cost == "LOW"):
        return "STRUCTURED_PROMOTION"
    return "PERMISSIVE_EXPLORATION"


def assess_exploration_stop(
    *,
    candidate_ready: bool,
    simple_problem: bool,
    alternatives_unnecessary_reason: str | None,
    material_ambiguity: bool,
    cheap_informative_test_available: bool,
    expected_information_gain: str,
    budget_remaining: bool,
    time_mode: str,
) -> str:
    """Stop on marginal exploration value, not a fixed candidate count."""

    gain = expected_information_gain.upper()
    mode = time_mode.upper()
    if gain not in {"LOW", "MEDIUM", "HIGH"}:
        raise ValueError("expected_information_gain must be LOW, MEDIUM, or HIGH")
    if mode not in {"NORMAL", "TIME_PRESSURE", "EMERGENCY"}:
        raise ValueError("time_mode must be NORMAL, TIME_PRESSURE, or EMERGENCY")
    if mode == "EMERGENCY":
        return (
            "STOP_AND_VALIDATE_BEST_SUPPORTED" if candidate_ready else "RETURN_TO_SIMPLE_BASELINE"
        )
    if simple_problem and candidate_ready and _required_text(alternatives_unnecessary_reason or ""):
        return "FAST_PATH_TO_VALIDATION"
    if not budget_remaining:
        return "STOP_AND_VALIDATE_BEST_SUPPORTED" if candidate_ready else "PARK_EXPLORATION"
    if material_ambiguity and cheap_informative_test_available:
        return "CONTINUE_EXPLORATION"
    if mode == "TIME_PRESSURE":
        return "STOP_AND_VALIDATE_BEST_SUPPORTED" if candidate_ready else "RUN_ONE_CHEAP_TEST"
    if gain in {"MEDIUM", "HIGH"}:
        return "CONTINUE_EXPLORATION"
    return "STOP_AND_VALIDATE_BEST_SUPPORTED" if candidate_ready else "CONTINUE_EXPLORATION"


def assess_p0_promotion(
    candidates: Iterable[Candidate],
    selection: SelectionRecord,
    validation_evidence_refs: Iterable[str],
) -> PromotionAssessment:
    """Assess the handoff packet immediately before the existing P0 boundary."""

    values = tuple(candidates)
    missing = list(assess_candidate_selection(values, selection).missing)
    selected = next(
        (
            candidate
            for candidate in values
            if candidate.candidate_id == selection.selected_candidate_id
        ),
        None,
    )
    if selected is not None:
        if selected.evidence_status is EvidenceStatus.REJECTED:
            missing.append("selected_candidate_not_rejected")
        if selected.evidence_status not in {
            EvidenceStatus.TESTED,
            EvidenceStatus.VERIFIED,
        }:
            missing.append("selected_candidate_tested")
    if not tuple(value for value in validation_evidence_refs if _required_text(value)):
        missing.append("validation_evidence_refs")
    return PromotionAssessment(not missing, tuple(dict.fromkeys(missing)))


def build_p0_promotion_package(
    *,
    question_id: str,
    candidates: Iterable[Candidate],
    selection: SelectionRecord,
    validation_evidence_refs: Iterable[str],
    idea_ids: Iterable[str] = (),
) -> dict[str, object]:
    """Build a non-authoritative handoff for the unchanged P0=39 system."""

    values = tuple(candidates)
    evidence = tuple(value for value in validation_evidence_refs if _required_text(value))
    assessment = assess_p0_promotion(values, selection, evidence)
    return {
        "question_id": question_id,
        "idea_ids": list(dict.fromkeys(value for value in idea_ids if _required_text(value))),
        "candidate_ids": [candidate.candidate_id for candidate in values],
        "selected_candidate_id": selection.selected_candidate_id,
        "selection_rationale": selection.rationale,
        "known_weakness": selection.known_weakness,
        "blind_critique": selection.blind_critique,
        "validation_evidence_refs": list(evidence),
        "promotion_ready": assessment.ready,
        "missing_promotion_evidence": list(assessment.missing),
        "authority_granted": False,
        "claim_eligible": False,
        "next_authority": "EXISTING_MODELING_REASONING_P0_39",
    }
