"""Co-develop innovation from a user-originated intuition without losing attribution."""

from __future__ import annotations

from dataclasses import dataclass, replace
from enum import Enum
from typing import Iterable

from .abstraction import MathematicalObject


class InsightTrigger(str, Enum):
    CORE_MATHEMATICAL_STRUCTURE = "CORE_MATHEMATICAL_STRUCTURE"
    MODEL_ROUTE_FORK = "MODEL_ROUTE_FORK"
    ANOMALOUS_EVIDENCE = "ANOMALOUS_EVIDENCE"
    PRE_INNOVATION_PROMOTION = "PRE_INNOVATION_PROMOTION"


class InsightWorkflowState(str, Enum):
    STRUCTURE_DETECTED = "STRUCTURE_DETECTED"
    THINKING_OPPORTUNITY_EXPOSED = "THINKING_OPPORTUNITY_EXPOSED"
    USER_INSIGHT_REQUIRED = "USER_INSIGHT_REQUIRED"
    RAW_USER_INSIGHT_CAPTURED = "RAW_USER_INSIGHT_CAPTURED"
    INSIGHT_FORMALIZED = "INSIGHT_FORMALIZED"
    MATHEMATICAL_CONSEQUENCES_DERIVED = "MATHEMATICAL_CONSEQUENCES_DERIVED"
    COUNTEREXAMPLE_CHECKED = "COUNTEREXAMPLE_CHECKED"
    COUNTEREXAMPLE_FOUND = "COUNTEREXAMPLE_FOUND"
    MINIMAL_VERIFICATION_DESIGNED = "MINIMAL_VERIFICATION_DESIGNED"
    MINIMAL_VERIFICATION_EXECUTED = "MINIMAL_VERIFICATION_EXECUTED"
    MINIMAL_VERIFICATION_FAILED = "MINIMAL_VERIFICATION_FAILED"
    USER_JUDGMENT_REQUIRED = "USER_JUDGMENT_REQUIRED"
    INNOVATION_CANDIDATE = "INNOVATION_CANDIDATE"
    FORMALIZATION_FAILED = "FORMALIZATION_FAILED"
    INSIGHT_REJECTED = "INSIGHT_REJECTED"
    INSIGHT_UNSUPPORTED = "INSIGHT_UNSUPPORTED"


class InsightStatus(str, Enum):
    RAW = "RAW"
    FORMALIZED = "FORMALIZED"
    SUPPORTED = "SUPPORTED"
    HEURISTICALLY_SUPPORTED = "HEURISTICALLY_SUPPORTED"
    PARTIALLY_PROVED = "PARTIALLY_PROVED"
    PROVED = "PROVED"
    UNSUPPORTED = "UNSUPPORTED"
    REJECTED = "REJECTED"
    PAPER_CANDIDATE = "PAPER_CANDIDATE"


class InsightProvenance(str, Enum):
    USER_ORIGINATED = "USER_ORIGINATED"
    AGENT_ORIGINATED = "AGENT_ORIGINATED"
    JOINTLY_DEVELOPED = "JOINTLY_DEVELOPED"
    AGENT_FORMALIZED_USER_INSIGHT = "AGENT_FORMALIZED_USER_INSIGHT"
    USER_SELECTED_AGENT_CANDIDATE = "USER_SELECTED_AGENT_CANDIDATE"
    CODE_EXPERIMENT = "CODE_EXPERIMENT"
    USER_FINAL_JUDGMENT = "USER_FINAL_JUDGMENT"


TEACHING_MODES = frozenset({"learning", "teaching", "coach"})
COMPETITION_MODES = frozenset({"competition", "emergency", "production"})
RELATION_TYPES = frozenset(
    {"EQUIVALENT", "IMPLIES", "APPROXIMATES", "NUMERICALLY_SUPPORTED"}
)
SOLUTION_CONSEQUENCES = frozenset(
    {
        "MODEL_CHANGED",
        "DERIVATION_SIMPLIFIED",
        "SEARCH_SPACE_REDUCED",
        "SOLVER_CHANGED",
        "COMPUTE_REDUCED",
        "VALIDATION_CHANGED",
        "INTERPRETATION_CHANGED",
        "STRUCTURE_VALID_BUT_NOT_USED",
    }
)
DERIVATION_STATUSES = frozenset(
    {"PROVED", "CONDITIONAL", "NUMERICALLY_SUPPORTED", "UNRESOLVED"}
)


@dataclass(frozen=True, slots=True)
class StageProvenance:
    origin: InsightProvenance
    formalization: InsightProvenance | None = None
    derivation: InsightProvenance | None = None
    validation: InsightProvenance | None = None
    final_selection: InsightProvenance | None = None


@dataclass(frozen=True, slots=True)
class ThinkingOpportunity:
    structure_probe_id: str
    trigger: InsightTrigger
    observed_structure: str
    why_unusual: str
    standard_method: str
    redundant_constrained_or_unexplained: str
    question_for_user: str
    user_insight_required: bool
    workflow_state: InsightWorkflowState
    state_history: tuple[InsightWorkflowState, ...]


@dataclass(frozen=True, slots=True)
class QuestionRiskAssessment:
    status: str
    disclosed_terms: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class BearingStep:
    input_relation: str
    used_assumptions: tuple[str, ...]
    valid_domain: str
    operation: str
    output_relation: str
    relation_type: str

    def to_dict(self) -> dict[str, object]:
        return {
            "input_relation": self.input_relation,
            "used_assumptions": list(self.used_assumptions),
            "valid_domain": self.valid_domain,
            "operation": self.operation,
            "output_relation": self.output_relation,
            "relation_type": self.relation_type,
        }


@dataclass(frozen=True, slots=True)
class InsightRecord:
    insight_id: str
    structure_probe_id: str
    trigger: InsightTrigger
    raw_user_insight: str
    provenance: StageProvenance
    mathematical_objects: tuple[MathematicalObject, ...] = ()
    mathematical_translation: str = ""
    structural_claim: str = ""
    delta_from_baseline: str = ""
    assumptions: tuple[str, ...] = ()
    mathematical_consequences: tuple[str, ...] = ()
    proof_obligations: tuple[str, ...] = ()
    counterexample: str = ""
    falsifier: str = ""
    minimal_test: str = ""
    test_result: str = ""
    user_judgment: str = ""
    reconstruction_directions: tuple[str, ...] = ()
    conventional_view: str = ""
    conventional_view_source: InsightProvenance | None = None
    tension: str = ""
    key_leap: str = ""
    key_leap_source: InsightProvenance | None = None
    bearing_derivation: tuple[BearingStep, ...] = ()
    derivation_status: str = ""
    mathematical_payoff: str = ""
    structure_solution_consequence: str = ""
    structure_solution_reason: str = ""
    status: InsightStatus = InsightStatus.RAW
    workflow_state: InsightWorkflowState = InsightWorkflowState.RAW_USER_INSIGHT_CAPTURED
    state_history: tuple[InsightWorkflowState, ...] = ()


def should_request_user_insight(
    *,
    trigger: InsightTrigger,
    high_value: bool,
    autonomous_innovation_authorized: bool = False,
    mode: str = "learning",
    user_insight_present: bool = False,
) -> bool:
    """Pause only for teaching-style high-value quizzes, not competition exploration."""

    _ = trigger
    if autonomous_innovation_authorized or user_insight_present:
        return False
    if mode in COMPETITION_MODES:
        return False
    return high_value


def assess_thinking_question(
    question_for_user: str, *, withheld_answer_terms: Iterable[str] = ()
) -> QuestionRiskAssessment:
    """Detect known answer terms supplied by the caller; semantics remain a human judgment."""

    normalized_question = " ".join(question_for_user.casefold().split())
    disclosed = tuple(
        term
        for term in withheld_answer_terms
        if term.strip() and " ".join(term.casefold().split()) in normalized_question
    )
    return QuestionRiskAssessment(
        status="LEADING_QUESTION_RISK" if disclosed else "NON_LEADING_CHECK_PASSED",
        disclosed_terms=disclosed,
    )


def expose_thinking_opportunity(
    *,
    structure_probe_id: str,
    trigger: InsightTrigger,
    observed_structure: str,
    why_unusual: str,
    standard_method: str,
    redundant_constrained_or_unexplained: str,
    question_for_user: str,
    high_value: bool = True,
    autonomous_innovation_authorized: bool = False,
    withheld_answer_terms: Iterable[str] = (),
    mode: str = "learning",
    user_insight_present: bool = False,
) -> ThinkingOpportunity:
    """Expose a structural tension; only teaching mode hides the solution and pauses."""

    required = (
        structure_probe_id,
        observed_structure,
        why_unusual,
        standard_method,
        redundant_constrained_or_unexplained,
        question_for_user,
    )
    if any(not value.strip() for value in required):
        raise ValueError("a thinking opportunity requires all explanatory fields")
    required_pause = should_request_user_insight(
        trigger=trigger,
        high_value=high_value,
        autonomous_innovation_authorized=autonomous_innovation_authorized,
        mode=mode,
        user_insight_present=user_insight_present,
    )
    if mode in TEACHING_MODES and not required_pause:
        raise ValueError("this node does not require a Human Insight Loop pause")
    question_check = assess_thinking_question(
        question_for_user,
        withheld_answer_terms=withheld_answer_terms,
    )
    if required_pause and question_check.disclosed_terms:
        raise ValueError(
            "Question For User exposes withheld answer terms: "
            + ", ".join(question_check.disclosed_terms)
        )
    if required_pause:
        history = (
            InsightWorkflowState.STRUCTURE_DETECTED,
            InsightWorkflowState.THINKING_OPPORTUNITY_EXPOSED,
            InsightWorkflowState.USER_INSIGHT_REQUIRED,
        )
        state = InsightWorkflowState.USER_INSIGHT_REQUIRED
    else:
        history = (
            InsightWorkflowState.STRUCTURE_DETECTED,
            InsightWorkflowState.THINKING_OPPORTUNITY_EXPOSED,
        )
        state = InsightWorkflowState.THINKING_OPPORTUNITY_EXPOSED
    return ThinkingOpportunity(
        structure_probe_id=structure_probe_id.strip(),
        trigger=trigger,
        observed_structure=observed_structure.strip(),
        why_unusual=why_unusual.strip(),
        standard_method=standard_method.strip(),
        redundant_constrained_or_unexplained=redundant_constrained_or_unexplained.strip(),
        question_for_user=question_for_user,
        user_insight_required=required_pause,
        workflow_state=state,
        state_history=history,
    )


def capture_raw_user_insight(
    opportunity: ThinkingOpportunity, *, insight_id: str, raw_user_insight: str
) -> InsightRecord:
    """Freeze the user's exact text before any mathematical rewriting."""

    if opportunity.workflow_state not in {
        InsightWorkflowState.USER_INSIGHT_REQUIRED,
        InsightWorkflowState.THINKING_OPPORTUNITY_EXPOSED,
    }:
        raise ValueError("raw insight can only follow an exposed thinking opportunity")
    if not insight_id.strip() or not raw_user_insight.strip():
        raise ValueError("insight_id and raw_user_insight are required")
    state = InsightWorkflowState.RAW_USER_INSIGHT_CAPTURED
    return InsightRecord(
        insight_id=insight_id.strip(),
        structure_probe_id=opportunity.structure_probe_id,
        trigger=opportunity.trigger,
        raw_user_insight=raw_user_insight,
        provenance=StageProvenance(origin=InsightProvenance.USER_ORIGINATED),
        conventional_view=opportunity.standard_method,
        conventional_view_source=InsightProvenance.AGENT_ORIGINATED,
        tension=opportunity.why_unusual,
        status=InsightStatus.RAW,
        workflow_state=state,
        state_history=opportunity.state_history + (state,),
    )


def formalize_user_insight(
    record: InsightRecord,
    *,
    mathematical_objects: Iterable[MathematicalObject],
    mathematical_translation: str,
    structural_claim: str,
    delta_from_baseline: str,
    assumptions: Iterable[str] = (),
) -> InsightRecord:
    """Attach an agent formalization while preserving the user-origin record."""

    if record.workflow_state is not InsightWorkflowState.RAW_USER_INSIGHT_CAPTURED:
        raise ValueError("formalization must follow RAW_USER_INSIGHT_CAPTURED")
    if any(
        not value.strip()
        for value in (mathematical_translation, structural_claim, delta_from_baseline)
    ):
        raise ValueError("translation, structural claim, and baseline delta are required")
    state = InsightWorkflowState.INSIGHT_FORMALIZED
    return replace(
        record,
        mathematical_objects=tuple(mathematical_objects),
        mathematical_translation=mathematical_translation.strip(),
        structural_claim=structural_claim.strip(),
        delta_from_baseline=delta_from_baseline.strip(),
        assumptions=tuple(value.strip() for value in assumptions if value.strip()),
        provenance=replace(
            record.provenance,
            formalization=InsightProvenance.AGENT_FORMALIZED_USER_INSIGHT,
        ),
        status=InsightStatus.FORMALIZED,
        workflow_state=state,
        state_history=record.state_history + (state,),
    )


def record_formalization_failure(record: InsightRecord, *, reason: str) -> InsightRecord:
    if record.workflow_state is not InsightWorkflowState.RAW_USER_INSIGHT_CAPTURED:
        raise ValueError("formalization failure must follow RAW_USER_INSIGHT_CAPTURED")
    if not reason.strip():
        raise ValueError("formalization failure reason is required")
    state = InsightWorkflowState.FORMALIZATION_FAILED
    return replace(
        record,
        test_result=reason.strip(),
        status=InsightStatus.UNSUPPORTED,
        workflow_state=state,
        state_history=record.state_history + (state,),
    )


def derive_insight_consequences(
    record: InsightRecord,
    *,
    mathematical_consequences: Iterable[str],
    proof_obligations: Iterable[str],
    derivation_provenance: InsightProvenance = InsightProvenance.AGENT_ORIGINATED,
) -> InsightRecord:
    if record.workflow_state is not InsightWorkflowState.INSIGHT_FORMALIZED:
        raise ValueError("consequences must follow INSIGHT_FORMALIZED")
    consequences = tuple(value.strip() for value in mathematical_consequences if value.strip())
    obligations = tuple(value.strip() for value in proof_obligations if value.strip())
    if not consequences or not obligations:
        raise ValueError("mathematical consequences and proof obligations are required")
    state = InsightWorkflowState.MATHEMATICAL_CONSEQUENCES_DERIVED
    return replace(
        record,
        mathematical_consequences=consequences,
        proof_obligations=obligations,
        provenance=replace(record.provenance, derivation=derivation_provenance),
        workflow_state=state,
        state_history=record.state_history + (state,),
    )


def record_counterexample_check(
    record: InsightRecord,
    *,
    counterexample: str,
    falsifier: str,
    counterexample_found: bool,
) -> InsightRecord:
    if record.workflow_state is not InsightWorkflowState.MATHEMATICAL_CONSEQUENCES_DERIVED:
        raise ValueError("counterexample check must follow consequence derivation")
    if not counterexample.strip() or not falsifier.strip():
        raise ValueError("counterexample analysis and falsifier are required")
    checked_state = (
        InsightWorkflowState.COUNTEREXAMPLE_FOUND
        if counterexample_found
        else InsightWorkflowState.COUNTEREXAMPLE_CHECKED
    )
    history = record.state_history + (checked_state,)
    if counterexample_found:
        history += (InsightWorkflowState.INSIGHT_REJECTED,)
        return replace(
            record,
            counterexample=counterexample.strip(),
            falsifier=falsifier.strip(),
            status=InsightStatus.REJECTED,
            workflow_state=InsightWorkflowState.INSIGHT_REJECTED,
            state_history=history,
        )
    return replace(
        record,
        counterexample=counterexample.strip(),
        falsifier=falsifier.strip(),
        workflow_state=checked_state,
        state_history=history,
    )


def design_minimal_verification(record: InsightRecord, *, minimal_test: str) -> InsightRecord:
    if record.workflow_state is not InsightWorkflowState.COUNTEREXAMPLE_CHECKED:
        raise ValueError("minimal verification must follow a passed counterexample check")
    if not minimal_test.strip():
        raise ValueError("minimal_test is required")
    state = InsightWorkflowState.MINIMAL_VERIFICATION_DESIGNED
    return replace(
        record,
        minimal_test=minimal_test.strip(),
        workflow_state=state,
        state_history=record.state_history + (state,),
    )


def start_competition_insight_exploration(
    *,
    insight_id: str,
    raw_user_insight: str,
    structure_probe_id: str,
    trigger: InsightTrigger,
) -> InsightRecord:
    """Competition path: discuss a user idea immediately, without a teaching quiz."""

    if not insight_id.strip() or not raw_user_insight.strip() or not structure_probe_id.strip():
        raise ValueError("insight_id, raw_user_insight, and structure_probe_id are required")
    state = InsightWorkflowState.RAW_USER_INSIGHT_CAPTURED
    return InsightRecord(
        insight_id=insight_id.strip(),
        structure_probe_id=structure_probe_id.strip(),
        trigger=trigger,
        raw_user_insight=raw_user_insight,
        provenance=StageProvenance(origin=InsightProvenance.USER_ORIGINATED),
        status=InsightStatus.RAW,
        workflow_state=state,
        state_history=(InsightWorkflowState.STRUCTURE_DETECTED, state),
    )


def propose_reconstruction_directions(
    *, failure_reason: str, directions: Iterable[str]
) -> tuple[str, ...]:
    """Keep a failed exploration as a fork of distinct next models, not a limitation dump."""

    if not failure_reason.strip():
        raise ValueError("failure_reason is required")
    cleaned = tuple(dict.fromkeys(item.strip() for item in directions if item.strip()))
    if not cleaned:
        raise ValueError("failed exploration needs at least one reconstruction direction")
    return cleaned[:3]


def record_minimal_verification(
    record: InsightRecord,
    *,
    test_result: str,
    supported: bool,
    support_status: InsightStatus = InsightStatus.HEURISTICALLY_SUPPORTED,
    validation_provenance: InsightProvenance = InsightProvenance.CODE_EXPERIMENT,
    reconstruction_directions: Iterable[str] = (),
) -> InsightRecord:
    if record.workflow_state is not InsightWorkflowState.MINIMAL_VERIFICATION_DESIGNED:
        raise ValueError("verification result must follow MINIMAL_VERIFICATION_DESIGNED")
    if not test_result.strip():
        raise ValueError("test_result is required")
    if supported and support_status not in {
        InsightStatus.SUPPORTED,
        InsightStatus.HEURISTICALLY_SUPPORTED,
    }:
        raise ValueError("a numerical check cannot by itself claim a proof status")
    history = record.state_history + (InsightWorkflowState.MINIMAL_VERIFICATION_EXECUTED,)
    provenance = replace(record.provenance, validation=validation_provenance)
    if not supported:
        history += (
            InsightWorkflowState.MINIMAL_VERIFICATION_FAILED,
            InsightWorkflowState.INSIGHT_UNSUPPORTED,
        )
        directions = tuple(
            dict.fromkeys(item.strip() for item in reconstruction_directions if item.strip())
        )[:3]
        return replace(
            record,
            test_result=test_result.strip(),
            reconstruction_directions=directions,
            provenance=provenance,
            status=InsightStatus.UNSUPPORTED,
            workflow_state=InsightWorkflowState.INSIGHT_UNSUPPORTED,
            state_history=history,
        )
    history += (InsightWorkflowState.USER_JUDGMENT_REQUIRED,)
    return replace(
        record,
        test_result=test_result.strip(),
        provenance=provenance,
        status=support_status,
        workflow_state=InsightWorkflowState.USER_JUDGMENT_REQUIRED,
        state_history=history,
    )


def reconstruct_insight_story(
    record: InsightRecord,
    *,
    key_leap: str,
    conventional_view: str = "",
    tension: str = "",
    key_leap_source: InsightProvenance = InsightProvenance.AGENT_ORIGINATED,
) -> InsightRecord:
    """Attach reconstructed story fields without rewriting the raw user sentence."""

    leap = key_leap.strip()
    if not leap:
        raise ValueError("key_leap is required")
    view_source = record.conventional_view_source
    view = conventional_view.strip() or record.conventional_view
    if conventional_view.strip() and conventional_view.strip() != record.conventional_view:
        view_source = InsightProvenance.AGENT_ORIGINATED
    return replace(
        record,
        conventional_view=view,
        conventional_view_source=view_source or InsightProvenance.AGENT_ORIGINATED,
        tension=tension.strip() or record.tension,
        key_leap=leap,
        key_leap_source=key_leap_source,
    )


def record_bearing_derivation(
    record: InsightRecord,
    *,
    steps: Iterable[BearingStep],
    derivation_status: str,
) -> InsightRecord:
    """Record completed bearing steps. Missing fields do not block exploration."""

    if derivation_status not in DERIVATION_STATUSES:
        raise ValueError("unsupported derivation_status")
    completed = tuple(steps)
    if not completed:
        raise ValueError("bearing derivation requires at least one step")
    for step in completed:
        if step.relation_type not in RELATION_TYPES:
            raise ValueError(f"unsupported relation_type: {step.relation_type}")
        required = (
            step.input_relation,
            step.valid_domain,
            step.operation,
            step.output_relation,
        )
        if any(not value.strip() for value in required):
            raise ValueError("each bearing step needs input, domain, operation, and output")
    return replace(
        record,
        bearing_derivation=completed,
        derivation_status=derivation_status,
        provenance=replace(
            record.provenance,
            derivation=record.provenance.derivation
            or InsightProvenance.AGENT_FORMALIZED_USER_INSIGHT,
        ),
    )


def record_mathematical_payoff(
    record: InsightRecord,
    *,
    payoff: str,
    structure_solution_consequence: str = "",
    structure_solution_reason: str = "",
) -> InsightRecord:
    """Attach a real mathematical payoff; labels are not a substitute."""

    if not payoff.strip():
        raise ValueError("mathematical payoff is required")
    consequence = structure_solution_consequence.strip()
    if consequence and consequence not in SOLUTION_CONSEQUENCES:
        raise ValueError("unsupported structure_solution_consequence")
    if consequence == "STRUCTURE_VALID_BUT_NOT_USED" and not structure_solution_reason.strip():
        raise ValueError("STRUCTURE_VALID_BUT_NOT_USED requires a reason")
    return replace(
        record,
        mathematical_payoff=payoff.strip(),
        structure_solution_consequence=consequence,
        structure_solution_reason=structure_solution_reason.strip(),
    )


def record_user_judgment(
    record: InsightRecord, *, user_judgment: str, accept_as_candidate: bool
) -> InsightRecord:
    if record.workflow_state is not InsightWorkflowState.USER_JUDGMENT_REQUIRED:
        raise ValueError("user judgment can only follow USER_JUDGMENT_REQUIRED")
    if not user_judgment.strip():
        raise ValueError("user_judgment is required")
    next_state = (
        InsightWorkflowState.INNOVATION_CANDIDATE
        if accept_as_candidate
        else InsightWorkflowState.INSIGHT_REJECTED
    )
    return replace(
        record,
        user_judgment=user_judgment,
        provenance=replace(
            record.provenance,
            final_selection=InsightProvenance.USER_FINAL_JUDGMENT,
        ),
        status=(InsightStatus.PAPER_CANDIDATE if accept_as_candidate else InsightStatus.REJECTED),
        workflow_state=next_state,
        state_history=record.state_history + (next_state,),
    )
