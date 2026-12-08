"""Shared, domain-neutral workflow contracts with dependency-safe lazy exports.

The package deliberately excludes prediction, optimization, evaluation, and
statistics rules. Domain packages consume these helpers; this package never
imports a domain package. Lazy exports also keep the base CLI help available
without installing numerical extras.
"""

from __future__ import annotations

from importlib import import_module
from typing import Any


_EXPORTS = {
    "ArtifactError": ("failures", "ArtifactError"),
    "ArtifactRecord": ("artifacts", "ArtifactRecord"),
    "BaselineError": ("failures", "BaselineError"),
    "CompositeEvidenceGate": ("gates", "CompositeEvidenceGate"),
    "ConfigurationError": ("failures", "ConfigurationError"),
    "DataAuditError": ("failures", "DataAuditError"),
    "EvidenceGate": ("gates", "EvidenceGate"),
    "EvidenceRegistry": ("evidence", "EvidenceRegistry"),
    "ExpectedDomainFailure": ("failures", "ExpectedDomainFailure"),
    "GateResult": ("gates", "GateResult"),
    "ManifestError": ("failures", "ManifestError"),
    "ModelExecutionError": ("failures", "ModelExecutionError"),
    "StateTransitionError": ("failures", "StateTransitionError"),
    "ValidationGateError": ("failures", "ValidationGateError"),
    "WorkflowContext": ("context", "WorkflowContext"),
    "WorkflowError": ("failures", "WorkflowError"),
    "WorkflowExitCode": ("failures", "WorkflowExitCode"),
    "build_artifact_index": ("artifacts", "build_artifact_index"),
    "artifact_index_version": ("artifacts", "artifact_index_version"),
    "canonical_json_hash": ("evidence", "canonical_json_hash"),
    "exit_code_for_exception": ("failures", "exit_code_for_exception"),
    "output_record": ("artifacts", "output_record"),
    "register_input_files": ("evidence", "register_input_files"),
    "relative_path": ("artifacts", "relative_path"),
    "verify_artifact_index": ("artifacts", "verify_artifact_index"),
}

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    """Load one public helper only when requested."""
    if name not in _EXPORTS:
        raise AttributeError(name)
    module_name, attribute = _EXPORTS[name]
    value = getattr(import_module(f"{__name__}.{module_name}"), attribute)
    globals()[name] = value
    return value
from .evidence_budget import (
    DeadlineRelevance,
    DecisionRelevance,
    EvidenceAction,
    EvidenceBudgetState,
    EvidenceDecision,
    EvidenceProposal,
    InformationGain,
    decide_evidence_action,
)
from .failures import (
    ExecutionProfile,
    FailureContext,
    FailureDisposition,
    FailureImpact,
    FailureOrigin,
    classify_failure,
)
