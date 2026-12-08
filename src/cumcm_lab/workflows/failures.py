"""Shared error taxonomy and stable command-line exit codes."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from enum import IntEnum


class WorkflowExitCode(IntEnum):
    SUCCESS = 0
    DOMAIN_FAILURE = 1
    CONFIGURATION_ERROR = 2
    DATA_AUDIT_FAILURE = 3
    VALIDATION_GATE_FAILURE = 4
    INTERNAL_ERROR = 5


class WorkflowError(RuntimeError):
    """Base error with a stable user-facing exit code."""

    exit_code = WorkflowExitCode.DOMAIN_FAILURE


class ConfigurationError(WorkflowError):
    exit_code = WorkflowExitCode.CONFIGURATION_ERROR


class DataAuditError(WorkflowError):
    exit_code = WorkflowExitCode.DATA_AUDIT_FAILURE


class BaselineError(WorkflowError):
    pass


class ModelExecutionError(WorkflowError):
    pass


class ValidationGateError(WorkflowError):
    exit_code = WorkflowExitCode.VALIDATION_GATE_FAILURE


class ArtifactError(WorkflowError):
    exit_code = WorkflowExitCode.INTERNAL_ERROR


class ManifestError(WorkflowError):
    exit_code = WorkflowExitCode.INTERNAL_ERROR


class StateTransitionError(WorkflowError):
    exit_code = WorkflowExitCode.INTERNAL_ERROR


class ExpectedDomainFailure(WorkflowError):
    """A modeled failure that should not print an unhelpful traceback."""


class ExecutionProfile(str, Enum):
    """Trust policy for research, live competition, or release work."""

    RESEARCH = "RESEARCH_MODE"
    COMPETITION = "COMPETITION_MODE"
    RELEASE = "RELEASE_MODE"


class FailureOrigin(str, Enum):
    CURRENT_CHANGE = "CURRENT_CHANGE"
    REPOSITORY_EXISTING = "REPOSITORY_EXISTING"
    ENVIRONMENT = "ENVIRONMENT"
    HISTORICAL_ARTIFACT = "HISTORICAL_ARTIFACT"


class FailureImpact(str, Enum):
    ANSWER = "ANSWER"
    SUBMISSION = "SUBMISSION"
    IRREVERSIBLE_DAMAGE = "IRREVERSIBLE_DAMAGE"
    TARGET_EVIDENCE = "TARGET_EVIDENCE"
    RELEASE_INTEGRITY = "RELEASE_INTEGRITY"
    UNRELATED = "UNRELATED"


class FailureDisposition(str, Enum):
    BLOCKING = "BLOCKING"
    NON_BLOCKING_REPO_EXISTING = "NON_BLOCKING_REPO_EXISTING"
    ENVIRONMENT = "ENVIRONMENT"
    POST_COMPETITION_DEBT = "POST_COMPETITION_DEBT"


@dataclass(frozen=True, slots=True)
class FailureContext:
    """Evidence needed to classify a failure without deadline-driven relabeling."""

    origin: FailureOrigin
    impact: FailureImpact
    required_for_current_decision: bool
    targets_current_scope: bool
    preexisting_baseline_evidence: str | None = None
    environment_required_by_supported_profile: bool = False


def classify_failure(
    profile: ExecutionProfile,
    context: FailureContext,
) -> FailureDisposition:
    """Classify blocking relevance independently from pass/fail mechanics."""

    if context.required_for_current_decision:
        return FailureDisposition.BLOCKING
    if context.impact in {
        FailureImpact.ANSWER,
        FailureImpact.SUBMISSION,
        FailureImpact.IRREVERSIBLE_DAMAGE,
    } and context.targets_current_scope:
        return FailureDisposition.BLOCKING
    if context.origin is FailureOrigin.REPOSITORY_EXISTING:
        if not context.preexisting_baseline_evidence:
            return FailureDisposition.BLOCKING
        if profile is ExecutionProfile.RELEASE:
            return FailureDisposition.BLOCKING
        return FailureDisposition.NON_BLOCKING_REPO_EXISTING
    if context.origin is FailureOrigin.ENVIRONMENT:
        if context.environment_required_by_supported_profile:
            return FailureDisposition.BLOCKING
        return FailureDisposition.ENVIRONMENT
    if profile is ExecutionProfile.RELEASE:
        return FailureDisposition.BLOCKING
    if context.origin is FailureOrigin.CURRENT_CHANGE and context.targets_current_scope:
        return FailureDisposition.BLOCKING
    if context.impact is FailureImpact.TARGET_EVIDENCE and context.targets_current_scope:
        return FailureDisposition.BLOCKING
    return FailureDisposition.POST_COMPETITION_DEBT


def exit_code_for_exception(error: BaseException) -> WorkflowExitCode:
    """Classify an exception chain while preserving existing domain semantics."""
    current: BaseException | None = error
    seen: set[int] = set()
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        if isinstance(current, WorkflowError):
            return current.exit_code
        current = current.__cause__ or current.__context__
    return WorkflowExitCode.INTERNAL_ERROR
