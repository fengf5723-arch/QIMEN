"""Small typed records shared by the Research Agent coordination layer.

These records are adapters over existing manifests, Claim Ledgers, FigureSpecs,
and Artifact Index entries.  They are deliberately not a second authority for
scientific results.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from enum import Enum
from pathlib import PurePosixPath
from typing import Any, Mapping


class ResearchState(str, Enum):
    PROBLEM_INGEST = "PROBLEM_INGEST"
    PROBLEM_ANALYSIS = "PROBLEM_ANALYSIS"
    MATH_ABSTRACTION = "MATH_ABSTRACTION"
    STRUCTURE_DISCOVERY = "STRUCTURE_DISCOVERY"
    USER_INSIGHT_REQUIRED = "USER_INSIGHT_REQUIRED"
    MODEL_FORMALIZATION = "MODEL_FORMALIZATION"
    MODEL_CLOSURE = "MODEL_CLOSURE"
    EXPERIMENT_REQUIRED = "EXPERIMENT_REQUIRED"
    EXPERIMENT_RUNNING = "EXPERIMENT_RUNNING"
    VALIDATION_REQUIRED = "VALIDATION_REQUIRED"
    FIGURE_PLANNING = "FIGURE_PLANNING"
    PAPER_DRAFT = "PAPER_DRAFT"
    PAPER_REVIEW = "PAPER_REVIEW"
    VISUAL_QA = "VISUAL_QA"
    DELIVERY_READY = "DELIVERY_READY"
    BLOCKED = "BLOCKED"
    COMPLETE = "COMPLETE"


class ModelKind(str, Enum):
    PHYSICAL_MECHANISM = "PHYSICAL_MECHANISM"
    GEOMETRIC_RELATIONSHIP = "GEOMETRIC_RELATIONSHIP"
    PROBABILISTIC_EVENT = "PROBABILISTIC_EVENT"
    STATISTICAL_MODEL = "STATISTICAL_MODEL"
    DYNAMIC_SYSTEM = "DYNAMIC_SYSTEM"
    OPTIMIZATION_MODEL = "OPTIMIZATION_MODEL"
    GRAPH_NETWORK_MODEL = "GRAPH_NETWORK_MODEL"
    ANALYTICAL_MODEL = "ANALYTICAL_MODEL"


class ClaimType(str, Enum):
    ANALYTICAL_EQUATION = "ANALYTICAL_EQUATION"
    MONOTONIC_CLAIM = "MONOTONIC_CLAIM"
    FITTING_MODEL = "FITTING_MODEL"
    OPTIMIZATION_MODEL = "OPTIMIZATION_MODEL"
    PROBABILISTIC_MODEL = "PROBABILISTIC_MODEL"
    GEOMETRIC_MODEL = "GEOMETRIC_MODEL"
    DYNAMIC_MODEL = "DYNAMIC_MODEL"
    NETWORK_MODEL = "NETWORK_MODEL"
    MECHANISM = "MECHANISM"
    ALGORITHM = "ALGORITHM"
    FEASIBLE_REGION = "FEASIBLE_REGION"
    MULTIVARIATE_RELATION = "MULTIVARIATE_RELATION"
    RESIDUAL = "RESIDUAL"
    MONTE_CARLO = "MONTE_CARLO"
    SENSITIVITY = "SENSITIVITY"
    CROSS_QUESTION = "CROSS_QUESTION"


class ClaimStatus(str, Enum):
    RAW = "RAW"
    FORMALIZED = "FORMALIZED"
    SUPPORTED = "SUPPORTED"
    HEURISTICALLY_SUPPORTED = "HEURISTICALLY_SUPPORTED"
    PARTIALLY_PROVED = "PARTIALLY_PROVED"
    PROVED = "PROVED"
    UNSUPPORTED = "UNSUPPORTED"
    REJECTED = "REJECTED"
    PAPER_CANDIDATE = "PAPER_CANDIDATE"


class CostLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


def _jsonable(value: Any) -> Any:
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, (set, frozenset)):
        return [_jsonable(item) for item in sorted(value, key=str)]
    if isinstance(value, (tuple, list)):
        return [_jsonable(item) for item in value]
    if isinstance(value, Mapping):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value


class JsonRecord:
    def to_dict(self) -> dict[str, Any]:
        return _jsonable(asdict(self))


@dataclass(frozen=True, slots=True)
class ModelSpec(JsonRecord):
    model_id: str
    question_id: str
    kind: ModelKind
    model_version: str
    created_by: str
    objects: tuple[str, ...]
    equations: tuple[str, ...]
    assumptions: tuple[str, ...]
    state_variables: tuple[str, ...] = ()
    parameters: tuple[str, ...] = ()
    decision_variables: tuple[str, ...] = ()
    domain_constraints: tuple[str, ...] = ()
    physical_constraints: tuple[str, ...] = ()
    definition_domain: tuple[str, ...] = ()
    feasible_region: tuple[str, ...] = ()
    boundary_cases: tuple[str, ...] = ()
    critical_cases: tuple[str, ...] = ()
    analytical_hints: tuple[str, ...] = ()
    source_paths: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class ResultRecord(JsonRecord):
    result_id: str
    question_id: str
    source: str
    artifact_path: str
    sha256: str
    status: str
    created_by: str
    model_version: str
    source_experiment: str | None = None
    payload_pointer: str | None = None

    def __post_init__(self) -> None:
        path = PurePosixPath(self.artifact_path)
        if path.is_absolute() or ".." in path.parts or "\\" in self.artifact_path:
            raise ValueError("ResultRecord artifact_path must be a safe POSIX relative path")
        if len(self.sha256) != 64 or any(c not in "0123456789abcdef" for c in self.sha256.lower()):
            raise ValueError("ResultRecord sha256 must be a 64-character hexadecimal digest")


@dataclass(frozen=True, slots=True)
class ClaimRecord(JsonRecord):
    claim_id: str
    question_id: str
    text: str
    claim_type: ClaimType
    assumptions: tuple[str, ...]
    proof_obligation: str
    numerical_support: tuple[str, ...]
    counterexample: str
    status: ClaimStatus
    source_result_ids: tuple[str, ...]
    created_by: str
    model_version: str

    def __post_init__(self) -> None:
        if self.status is ClaimStatus.PROVED and not self.proof_obligation.strip():
            raise ValueError("PROVED claims require an explicit proof obligation")
        if self.status is ClaimStatus.PAPER_CANDIDATE and not self.source_result_ids:
            raise ValueError("PAPER_CANDIDATE claims require registered result evidence")


@dataclass(frozen=True, slots=True)
class StructureProbe(JsonRecord):
    structure: str
    why_relevant: str
    evidence_required: str
    status: str = "PROPOSED_NOT_ESTABLISHED"


@dataclass(frozen=True, slots=True)
class DegeneracyCheck(JsonRecord):
    current_model: str
    limit_operation: str
    expected_reduced_model: str
    actual_result: str | None
    consistent: bool | None
    interpretation: str


@dataclass(frozen=True, slots=True)
class QuestionInheritance(JsonRecord):
    from_question: str
    to_question: str
    reusable_objects: tuple[str, ...]
    reusable_equations: tuple[str, ...]
    reusable_assumptions: tuple[str, ...]
    reusable_algorithms: tuple[str, ...]
    reusable_results: tuple[str, ...]
    what_is_inherited: tuple[str, ...]
    what_is_new: tuple[str, ...]
    what_changed: tuple[str, ...]
    why_new_model_is_needed: str


@dataclass(frozen=True, slots=True)
class ValidationPlan(JsonRecord):
    claim_id: str
    validation_type: str
    why_this_validation: str
    minimal_test: str
    expected_signal: str
    failure_meaning: str
    cost_level: CostLevel = CostLevel.LOW


@dataclass(frozen=True, slots=True)
class ReliabilitySignals(JsonRecord):
    """Explicit, low-cost signals used to decide which analysis is needed.

    The record carries routing facts only. It neither selects a sensitivity
    method nor certifies a numerical result.
    """

    model_parameters: tuple[str, ...] = ()
    parameter_impacts: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    sensitivity_evidence_present: bool = False
    stochastic_sources: tuple[str, ...] = ()
    stochastic_output_roles: tuple[str, ...] = ()
    convergence_checks: tuple[str, ...] = ()
    probability_threshold: float | None = None
    probability_interval: tuple[float, float] | None = None
    probability_direction: str = "AT_LEAST"
    strong_optimality_claim: bool = False
    proposed_claim_texts: tuple[str, ...] = ()
    optimality_evidence: tuple[str, ...] = ()
    global_optimality_certified: bool = False
    search_scope: str = "UNKNOWN"
    primary_methods: tuple[str, ...] = ()
    low_cost_alternative: str | None = None
    alternative_explanatory_value: bool = False
    robustness_evidence_present: bool = False
    claim_scope: str = ""


@dataclass(frozen=True, slots=True)
class ModelReliabilitySummary(JsonRecord):
    """Advisory summary consumed by routing and Claim governance."""

    key_parameter_present: bool
    key_parameter_status: str
    sensitivity_status: str
    stochastic_result: bool
    stochastic_status: str
    convergence_status: str
    missing_convergence_checks: tuple[str, ...]
    empirical_threshold_certification: str
    optimality_evidence_required: bool
    optimality_claim_status: str
    optimality_evidence_level: str
    recommended_claim: str
    method_comparison_status: str
    uncertainty_status: str
    robustness_status: str
    break_conditions: tuple[str, ...]
    claim_scope: str
    routing_priorities: tuple[str, ...]

    def to_dict(self) -> dict[str, Any]:
        """Expose the compact, stable vocabulary expected by downstream agents."""

        return {
            "MODEL_RELIABILITY_SUMMARY": {
                "KEY_PARAMETER_PRESENT": self.key_parameter_present,
                "KEY_PARAMETER_STATUS": self.key_parameter_status,
                "SENSITIVITY_STATUS": self.sensitivity_status,
                "STOCHASTIC_RESULT": self.stochastic_result,
                "STOCHASTIC_STATUS": self.stochastic_status,
                "CONVERGENCE_STATUS": self.convergence_status,
                "MISSING_CONVERGENCE_CHECKS": list(self.missing_convergence_checks),
                "EMPIRICAL_THRESHOLD_CERTIFICATION": (
                    self.empirical_threshold_certification
                ),
                "OPTIMALITY_EVIDENCE_REQUIRED": self.optimality_evidence_required,
                "OPTIMALITY_CLAIM_STATUS": self.optimality_claim_status,
                "OPTIMALITY_EVIDENCE_LEVEL": self.optimality_evidence_level,
                "RECOMMENDED_CLAIM": self.recommended_claim,
                "METHOD_COMPARISON_STATUS": self.method_comparison_status,
                "UNCERTAINTY_STATUS": self.uncertainty_status,
                "ROBUSTNESS_STATUS": self.robustness_status,
                "BREAK_CONDITIONS": list(self.break_conditions),
                "CLAIM_SCOPE": self.claim_scope,
                "ROUTING_PRIORITIES": list(self.routing_priorities),
            }
        }


@dataclass(frozen=True, slots=True)
class ModelRevisionRequest(JsonRecord):
    """Non-authoritative handoff for reconsidering a failed model class."""

    request_id: str
    decision_kind: str
    reason: str
    experiment_id: str | None
    failed_assumptions: tuple[str, ...]
    constraint_conflicts: tuple[str, ...]
    required_next_action: str
    authoritative_model_written: bool = False
    canonical_claim_written: bool = False


@dataclass(frozen=True, slots=True)
class ValidationRecord(JsonRecord):
    validation_id: str
    claim_id: str
    plan: ValidationPlan
    status: str
    evidence_paths: tuple[str, ...]
    interpretation: str
    created_by: str
    model_version: str


@dataclass(frozen=True, slots=True)
class FigureEvidencePlan(JsonRecord):
    figure_id: str
    claim_id: str
    purpose: str
    figure_type: str
    data_source: str
    data_source_hash: str
    status: str
    created_by: str
    model_version: str
    x_variable: str | None
    y_variable: str | None
    optional_group: str | None
    annotations: tuple[str, ...]
    output_format: tuple[str, ...]
    paper_location: str
    modality: str
    evidence_role: str


@dataclass(frozen=True, slots=True)
class ClosureReport(JsonRecord):
    model_id: str
    complete: bool
    missing_fields: tuple[str, ...]
    equation_domain_boundary: dict[str, tuple[str, ...]]
    structure_probes: tuple[StructureProbe, ...]
    proof_obligations: tuple[dict[str, str], ...]
    degeneracy_checks: tuple[DegeneracyCheck, ...]
    inheritance: QuestionInheritance | None
    blockers: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class StateSnapshot(JsonRecord):
    state: ResearchState
    available_artifacts: frozenset[str]
    completion_flags: frozenset[str]
    history: tuple[dict[str, str], ...] = ()
    stop_user_reasoning_path: bool = False
    insight_origin: str | None = None


@dataclass(frozen=True, slots=True)
class RoutingDecision(JsonRecord):
    state: ResearchState
    skill: str | None
    action: str
    reason: str
    stop: bool
    rollback_state: ResearchState | None = None
    missing_artifacts: tuple[str, ...] = field(default_factory=tuple)
