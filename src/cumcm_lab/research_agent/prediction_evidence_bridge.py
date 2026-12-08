"""Bind one rival discriminator to the registered prediction pipeline.

This module reads and translates existing prediction evidence.  It never
computes the domain result, writes a second registry, or changes a manifest.
"""

from __future__ import annotations

import csv
import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from ..schemas.versioning import DocumentKind, assert_supported_version
from ..workflows.artifacts import verify_artifact_index
from .agency import RivalLoopTrace, advance_rival_research
from .dispatcher import ResearchDispatcher
from .experiment_bridge import (
    ExperimentBridgeResult,
    ExperimentDomain,
    RegisteredExperimentRequest,
    execute_registered_experiment,
)
from .insight_bridge import ExperimentProposal, ModelingProposal
from .orchestrator import ResearchContext
from .rival import CandidateExperiment, DiscriminationProposal, ObservedEvidence
from .types import JsonRecord


_SAME_UNIT_ERROR_METRICS = frozenset({"mae", "rmse"})


@dataclass(frozen=True, slots=True)
class RegisteredPredictionRivalBinding(JsonRecord):
    """Non-authoritative binding from a selected rival candidate to one run request."""

    candidate: CandidateExperiment
    experiment_proposal: ExperimentProposal
    modeling_proposal: ModelingProposal
    request: RegisteredExperimentRequest
    config_sha256: str

    def __post_init__(self) -> None:
        identities = {
            self.candidate.experiment_id,
            self.experiment_proposal.proposal_id,
            self.request.proposal_id,
        }
        if len(identities) != 1:
            raise ValueError("RIVAL_DOMAIN_EXPERIMENT_IDENTITY_MISMATCH")
        if self.request.domain is not ExperimentDomain.PREDICTION:
            raise ValueError("REAL_DOMAIN_BRIDGE_V1_SUPPORTS_PREDICTION_ONLY")
        if self.experiment_proposal not in self.modeling_proposal.experiment_proposals:
            raise ValueError("EXPERIMENT_NOT_ACCEPTED_BY_MODELING_PROPOSAL")
        semantic_values = (
            self.candidate.observed_quantity,
            self.candidate.metric,
            self.candidate.unit,
            self.candidate.condition_id,
        )
        if any(not value.strip() for value in semantic_values):
            raise ValueError("REGISTERED_PREDICTION_BINDING_REQUIRES_FULL_SEMANTICS")
        if self.candidate.metric not in _SAME_UNIT_ERROR_METRICS:
            raise ValueError("PREDICTION_BRIDGE_V1_REQUIRES_MAE_OR_RMSE")
        digest = self.config_sha256.lower()
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("config_sha256 must be a 64-character hexadecimal digest")
        if self.candidate.condition_id != f"config-sha256:{digest}":
            raise ValueError("PREDICTION_CONDITION_MUST_BIND_THE_CONFIG_HASH")


@dataclass(frozen=True, slots=True)
class RegisteredPredictionRivalTrace(JsonRecord):
    """Auditable transient trace; existing domain artifacts remain authoritative."""

    selection: RivalLoopTrace
    execution: ExperimentBridgeResult
    observation: ObservedEvidence
    outcome: RivalLoopTrace


def _project_file(project: Path, relative: str) -> Path:
    path = PurePosixPath(relative)
    if path.is_absolute() or ".." in path.parts or "\\" in relative:
        raise ValueError("REGISTERED_RESULT_PATH_IS_NOT_PROJECT_RELATIVE")
    candidate = project.joinpath(*path.parts).resolve()
    try:
        candidate.relative_to(project)
    except ValueError as exc:
        raise ValueError("REGISTERED_RESULT_PATH_ESCAPES_PROJECT") from exc
    return candidate


def _load_object(path: Path, label: str) -> dict[str, Any]:
    if not path.is_file():
        raise ValueError(f"{label}_MISSING")
    payload = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError(f"{label}_INVALID")
    return payload


def _finite_number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError("REGISTERED_OBSERVATION_IS_NOT_NUMERIC")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("REGISTERED_OBSERVATION_IS_NOT_FINITE")
    return number


def _config_hash(detail: Mapping[str, Any]) -> str:
    direct = detail.get("configuration_hash")
    if isinstance(direct, str) and direct:
        return direct.lower()
    context = detail.get("workflow_context")
    if isinstance(context, Mapping):
        nested = context.get("config_hash")
        if isinstance(nested, str) and nested:
            return nested.lower()
    raise ValueError("REGISTERED_RUN_CONFIG_HASH_MISSING")


def _require_registry_success(project: Path, experiment_id: str) -> None:
    registry_path = project / "experiments" / "experiment-registry.csv"
    if not registry_path.is_file():
        raise ValueError("EXPERIMENT_REGISTRY_MISSING")
    with registry_path.open(encoding="utf-8-sig", newline="") as handle:
        matches = [
            row
            for row in csv.DictReader(handle)
            if row.get("experiment_id") == experiment_id
        ]
    if len(matches) != 1 or matches[0].get("status") != "succeeded":
        raise ValueError("REGISTERED_RUN_IS_NOT_SUCCEEDED")


def observed_evidence_from_prediction_result(
    *,
    binding: RegisteredPredictionRivalBinding,
    proposal: DiscriminationProposal,
    executed: ExperimentBridgeResult,
) -> ObservedEvidence:
    """Read a verified registered result and translate its raw selected error."""

    candidate = binding.candidate
    if proposal.experiment_id != candidate.experiment_id:
        raise ValueError("SELECTED_EXPERIMENT_DOES_NOT_MATCH_DOMAIN_BINDING")
    if proposal.unresolved or proposal.constraint_conflicts:
        raise ValueError("SELECTED_EXPERIMENT_IS_NOT_EXECUTABLE_AS_DOMAIN_EVIDENCE")
    if executed.domain is not ExperimentDomain.PREDICTION:
        raise ValueError("DOMAIN_RESULT_IS_NOT_PREDICTION")
    if executed.result.status != "validated" or executed.validation.status != "PASSED":
        raise ValueError("DOMAIN_RESULT_IS_NOT_VALIDATED")
    if executed.experiment_id != executed.result.source_experiment:
        raise ValueError("DOMAIN_RESULT_RUN_ID_MISMATCH")

    project = Path(binding.request.project_path).resolve()
    manifest_path = _project_file(project, executed.result.artifact_path)
    manifest_bytes = manifest_path.read_bytes()
    if hashlib.sha256(manifest_bytes).hexdigest() != executed.result.sha256.lower():
        raise ValueError("REGISTERED_RESULT_ARTIFACT_HASH_MISMATCH")
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("RESULTS_MANIFEST_INVALID")
    assert_supported_version(manifest, DocumentKind.RESULTS_MANIFEST)

    question = manifest.get("questions", {}).get(binding.request.question_id)
    if not isinstance(question, Mapping):
        raise ValueError("REGISTERED_PREDICTION_RESULT_MISSING")
    if question.get("result_type") != "prediction":
        raise ValueError("REGISTERED_RESULT_TYPE_MISMATCH")
    if question.get("status") != "validated":
        raise ValueError("REGISTERED_PREDICTION_RESULT_NOT_VALIDATED")
    if question.get("source_experiment") != executed.experiment_id:
        raise ValueError("REGISTERED_RESULT_SOURCE_EXPERIMENT_MISMATCH")

    baseline = question.get("baseline_comparison")
    if not isinstance(baseline, Mapping):
        raise ValueError("PREDICTION_BASELINE_COMPARISON_MISSING")
    metric = baseline.get("primary_metric")
    if metric != candidate.metric:
        raise ValueError("PREDICTION_METRIC_MISMATCH")
    raw_value = _finite_number(baseline.get("selected_metric"))

    run_relative = f"experiments/runs/{executed.experiment_id}"
    detail = _load_object(project / run_relative / "experiment.json", "EXPERIMENT_DETAIL")
    assert_supported_version(detail, DocumentKind.EXPERIMENT)
    if detail.get("status") != "succeeded":
        raise ValueError("DOMAIN_RUN_DID_NOT_SUCCEED")
    if detail.get("experiment_id") != executed.experiment_id:
        raise ValueError("EXPERIMENT_DETAIL_RUN_ID_MISMATCH")
    if detail.get("question_id") != binding.request.question_id:
        raise ValueError("EXPERIMENT_DETAIL_QUESTION_ID_MISMATCH")
    actual_config_hash = _config_hash(detail)
    if actual_config_hash != binding.config_sha256.lower():
        raise ValueError("STALE_OR_WRONG_INPUT_CONFIGURATION")

    parameters = detail.get("parameters")
    task = parameters.get("task") if isinstance(parameters, Mapping) else None
    data = parameters.get("data") if isinstance(parameters, Mapping) else None
    selection = parameters.get("selection") if isinstance(parameters, Mapping) else None
    if not isinstance(task, Mapping) or not isinstance(data, Mapping) or not isinstance(
        selection, Mapping
    ):
        raise ValueError("REGISTERED_PREDICTION_SEMANTICS_MISSING")
    unit = task.get("unit")
    if unit != candidate.unit:
        raise ValueError("PREDICTION_UNIT_MISMATCH")
    if selection.get("primary_metric") != candidate.metric:
        raise ValueError("PREDICTION_CONFIG_METRIC_MISMATCH")
    quantity = f"{data.get('target_column')}:time_ordered_backtest_error"
    if quantity != candidate.observed_quantity:
        raise ValueError("PREDICTION_QUANTITY_MISMATCH")
    condition_id = f"config-sha256:{actual_config_hash}"
    if condition_id != candidate.condition_id:
        raise ValueError("PREDICTION_CONDITION_MISMATCH")

    index_path = _project_file(project, executed.artifact_index_path)
    index = _load_object(index_path, "ARTIFACT_INDEX")
    integrity_errors = verify_artifact_index(project, index)
    if integrity_errors:
        raise ValueError("ARTIFACT_INDEX_INVALID: " + integrity_errors[0])
    _require_registry_success(project, executed.experiment_id)

    pointer = (
        "/questions/"
        + binding.request.question_id.replace("~", "~0").replace("/", "~1")
        + "/baseline_comparison/selected_metric"
    )
    return ObservedEvidence(
        experiment_id=candidate.experiment_id,
        observed=raw_value,
        source="registered prediction results manifest",
        notes="RAW_VALUE used without scaling, normalization, clipping, or smoothing.",
        observed_quantity=quantity,
        metric=str(metric),
        unit=str(unit),
        condition_id=condition_id,
        producer="cumcm_lab.prediction.pipeline.run_prediction_pipeline",
        source_experiment=executed.experiment_id,
        artifact_path=executed.result.artifact_path,
        artifact_sha256=executed.result.sha256,
        payload_pointer=pointer,
        validation_status="validated",
        transformation="NONE",
    )


def execute_registered_prediction_rival_step(
    context: ResearchContext,
    *,
    binding: RegisteredPredictionRivalBinding,
    dispatcher: ResearchDispatcher | None = None,
    post_evidence_payload: Mapping[str, Any] | None = None,
) -> RegisteredPredictionRivalTrace:
    """Select, run, derive, and consume one registered prediction observation."""

    live_dispatcher = dispatcher or ResearchDispatcher()
    selection = advance_rival_research(context, dispatcher=live_dispatcher)
    proposal = selection.context.discrimination_proposal
    if not selection.waiting_for_evidence or proposal is None:
        raise ValueError("RIVAL_LOOP_DID_NOT_SELECT_AN_EXECUTABLE_EXPERIMENT")
    selected = next(
        (
            item
            for item in selection.context.candidate_experiments
            if item.experiment_id == proposal.experiment_id
        ),
        None,
    )
    if selected is None or selected != binding.candidate:
        raise ValueError("SELECTED_EXPERIMENT_DOES_NOT_MATCH_DOMAIN_BINDING")

    executed = execute_registered_experiment(
        proposal=binding.experiment_proposal,
        modeling_proposal=binding.modeling_proposal,
        request=binding.request,
    )
    observed = observed_evidence_from_prediction_result(
        binding=binding,
        proposal=proposal,
        executed=executed,
    )
    outcome = advance_rival_research(
        selection.context,
        observed=observed,
        dispatcher=live_dispatcher,
        post_evidence_payload=post_evidence_payload,
    )
    return RegisteredPredictionRivalTrace(
        selection=selection,
        execution=executed,
        observation=observed,
        outcome=outcome,
    )
