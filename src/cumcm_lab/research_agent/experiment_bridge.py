"""Execute accepted ExperimentProposals through existing domain pipelines.

The bridge selects from four statically registered runners.  It does not
accept callables, commands, module names, or natural-language execution.
Domain pipelines retain ownership of pending/failure records, warnings,
Results Manifest updates, project state, and Artifact Index v2.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from enum import Enum
from pathlib import Path, PurePosixPath
from typing import Any, Mapping

from ..schemas.versioning import DocumentKind, assert_supported_version
from ..workflows.artifacts import verify_artifact_index
from .insight_bridge import ExperimentProposal, ModelingProposal
from .rival import CandidateExperiment, DiscriminationProposal, ObservedEvidence
from .types import (
    CostLevel,
    JsonRecord,
    ResultRecord,
    ValidationPlan,
    ValidationRecord,
)


class ExperimentDomain(str, Enum):
    PREDICTION = "prediction"
    OPTIMIZATION = "optimization"
    EVALUATION = "evaluation"
    STATISTICS = "statistics"


class EvidenceOperator(str, Enum):
    EQUALS = "EQUALS"
    NONEMPTY = "NONEMPTY"
    GREATER_EQUAL = "GREATER_EQUAL"
    LESS_EQUAL = "LESS_EQUAL"
    BETWEEN = "BETWEEN"
    MATCHES_EXPERIMENT_ID = "MATCHES_EXPERIMENT_ID"


@dataclass(frozen=True, slots=True)
class RegisteredEvidenceCheck(JsonRecord):
    pointer: str
    operator: EvidenceOperator
    expected: Any = None

    def __post_init__(self) -> None:
        if not self.pointer.startswith("/"):
            raise ValueError("Evidence check pointer must be a JSON Pointer")
        if self.operator is EvidenceOperator.BETWEEN:
            if (
                not isinstance(self.expected, (tuple, list))
                or len(self.expected) != 2
            ):
                raise ValueError("BETWEEN requires [lower, upper]")


@dataclass(frozen=True, slots=True)
class RegisteredExperimentRequest(JsonRecord):
    proposal_id: str
    domain: ExperimentDomain
    project_path: str
    config_path: str
    question_id: str
    claim_id: str
    modeling_accepted_by: str
    evidence_checks: tuple[RegisteredEvidenceCheck, ...]

    def __post_init__(self) -> None:
        required = (
            self.proposal_id,
            self.project_path,
            self.config_path,
            self.question_id,
            self.claim_id,
            self.modeling_accepted_by,
        )
        if any(not value.strip() for value in required):
            raise ValueError("RegisteredExperimentRequest requires all identity fields")
        path = PurePosixPath(self.config_path)
        if path.is_absolute() or ".." in path.parts or "\\" in self.config_path:
            raise ValueError("config_path must be a safe project-relative POSIX path")
        if not self.evidence_checks:
            raise ValueError("At least one explicit result-manifest evidence check is required")


@dataclass(frozen=True, slots=True)
class ExperimentBridgeResult(JsonRecord):
    domain: ExperimentDomain
    experiment_id: str
    project_state: str
    config_validator: str
    result: ResultRecord
    validation: ValidationRecord
    artifact_index_path: str


def _json_pointer(document: Any, pointer: str) -> Any:
    current = document
    for raw in pointer[1:].split("/"):
        token = raw.replace("~1", "/").replace("~0", "~")
        if isinstance(current, list):
            current = current[int(token)]
        elif isinstance(current, Mapping):
            current = current[token]
        else:
            raise KeyError(pointer)
    return current


def _finite_number(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise TypeError(f"Evidence value is not numeric: {value!r}")
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"Evidence value is not finite: {value!r}")
    return number


def _check_evidence(
    document: Mapping[str, Any],
    check: RegisteredEvidenceCheck,
    *,
    experiment_id: str,
) -> dict[str, Any]:
    try:
        actual = _json_pointer(document, check.pointer)
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise ValueError(f"REGISTERED_EVIDENCE_CHECK_FAILED: {check.pointer} missing") from exc
    if check.operator is EvidenceOperator.EQUALS:
        passed = actual == check.expected
    elif check.operator is EvidenceOperator.NONEMPTY:
        passed = actual not in (None, "", [], {})
    elif check.operator is EvidenceOperator.GREATER_EQUAL:
        passed = _finite_number(actual) >= _finite_number(check.expected)
    elif check.operator is EvidenceOperator.LESS_EQUAL:
        passed = _finite_number(actual) <= _finite_number(check.expected)
    elif check.operator is EvidenceOperator.BETWEEN:
        value = _finite_number(actual)
        lower, upper = (_finite_number(item) for item in check.expected)
        passed = lower <= value <= upper
    elif check.operator is EvidenceOperator.MATCHES_EXPERIMENT_ID:
        passed = actual == experiment_id
    else:  # pragma: no cover - Enum construction prevents this branch.
        raise ValueError(f"Unsupported evidence operator: {check.operator}")
    if not passed:
        raise ValueError(
            "REGISTERED_EVIDENCE_CHECK_FAILED: "
            f"{check.pointer} {check.operator.value}; actual={actual!r}"
        )
    return {
        "pointer": check.pointer,
        "operator": check.operator.value,
        "expected": check.expected,
        "actual": actual,
        "passed": True,
    }


def _schema_path(domain: ExperimentDomain) -> Path | None:
    from ..runtime.resources import locate_bundle_root

    root = locate_bundle_root()
    names = {
        ExperimentDomain.PREDICTION: "prediction-config.schema.json",
        ExperimentDomain.OPTIMIZATION: "optimization-config.schema.json",
        ExperimentDomain.EVALUATION: "evaluation-config.schema.json",
        ExperimentDomain.STATISTICS: "statistics-config.schema.json",
    }
    path = root / "schemas" / names[domain]
    return path if path.is_file() else None


def _load_and_run(
    domain: ExperimentDomain,
    *,
    project: Path,
    config_path: Path,
) -> tuple[Any, str]:
    schema = _schema_path(domain)
    if domain is ExperimentDomain.PREDICTION:
        from ..prediction.config import load_prediction_config
        from ..prediction.pipeline import run_prediction_pipeline

        config, validator = load_prediction_config(config_path, schema)
        return run_prediction_pipeline(
            project=project, config=config, config_path=config_path
        ), validator
    if domain is ExperimentDomain.OPTIMIZATION:
        from ..optimization.config import load_optimization_config
        from ..optimization.pipeline import run_optimization_pipeline

        config, validator = load_optimization_config(config_path, schema)
        return run_optimization_pipeline(
            project=project, config=config, config_path=config_path
        ), validator
    if domain is ExperimentDomain.EVALUATION:
        from ..evaluation.config import load_evaluation_config
        from ..evaluation.pipeline import run_evaluation_pipeline

        config, validator = load_evaluation_config(config_path, schema)
        return run_evaluation_pipeline(
            project=project, config=config, config_path=config_path
        ), validator
    if domain is ExperimentDomain.STATISTICS:
        from ..statistics.config import load_statistics_config
        from ..statistics.pipeline import run_statistics_pipeline

        config, validator = load_statistics_config(config_path, schema)
        return run_statistics_pipeline(
            project=project, config=config, config_path=config_path
        ), validator
    raise ValueError(f"Unsupported experiment domain: {domain}")


def _model_version(summary: Any, domain: ExperimentDomain) -> str:
    parts = [
        getattr(summary, "selected_model", None),
        getattr(summary, "selected_weight_method", None),
        getattr(summary, "selected_evaluation_method", None),
    ]
    selected = "+".join(str(item) for item in parts if item)
    return selected or domain.value


def execute_registered_experiment(
    *,
    proposal: ExperimentProposal,
    modeling_proposal: ModelingProposal,
    request: RegisteredExperimentRequest,
) -> ExperimentBridgeResult:
    """Run one approved proposal through an existing closed-loop pipeline."""

    if request.proposal_id != proposal.proposal_id:
        raise ValueError("EXPERIMENT_PROPOSAL_ID_MISMATCH")
    if proposal not in modeling_proposal.experiment_proposals:
        raise ValueError("EXPERIMENT_NOT_ACCEPTED_BY_MODELING_PROPOSAL")
    if not request.modeling_accepted_by.strip():
        raise ValueError("MODELING_ACCEPTANCE_REQUIRED")
    project = Path(request.project_path).resolve()
    if not project.is_dir():
        raise FileNotFoundError(f"Project workspace does not exist: {project}")
    config_relative = PurePosixPath(request.config_path)
    config_path = project.joinpath(*config_relative.parts).resolve()
    try:
        config_path.relative_to(project)
    except ValueError as exc:
        raise ValueError("Experiment config escapes the project workspace") from exc
    if not config_path.is_file():
        raise FileNotFoundError(f"Experiment config does not exist: {request.config_path}")

    summary, validator = _load_and_run(
        request.domain,
        project=project,
        config_path=config_path,
    )
    experiment_id = str(summary.experiment_id)
    if str(summary.question_id) != request.question_id:
        raise ValueError("EXPERIMENT_QUESTION_ID_MISMATCH")
    manifest_path = Path(summary.manifest_path).resolve()
    try:
        manifest_relative = manifest_path.relative_to(project).as_posix()
    except ValueError as exc:
        raise ValueError("Result manifest escapes the project workspace") from exc
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    question = manifest.get("questions", {}).get(request.question_id)
    if not isinstance(question, Mapping):
        raise ValueError("REGISTERED_RESULT_MISSING_FROM_MANIFEST")
    if question.get("status") != "validated":
        raise ValueError("REGISTERED_RESULT_IS_NOT_VALIDATED")
    if question.get("source_experiment") != experiment_id:
        raise ValueError("REGISTERED_RESULT_SOURCE_EXPERIMENT_MISMATCH")

    checks = tuple(
        _check_evidence(manifest, item, experiment_id=experiment_id)
        for item in request.evidence_checks
    )
    run_relative = f"experiments/runs/{experiment_id}"
    index_path = project / run_relative / "artifact-index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))
    integrity_errors = verify_artifact_index(project, index)
    if integrity_errors:
        raise ValueError("ARTIFACT_INDEX_INVALID: " + integrity_errors[0])
    warnings_path = project / run_relative / "warnings-snapshot.json"
    warnings = json.loads(warnings_path.read_text(encoding="utf-8"))
    unresolved_high = [
        item
        for item in warnings.get("warnings", [])
        if isinstance(item, Mapping)
        and item.get("severity") == "high"
        and item.get("resolved") is not True
    ]
    if unresolved_high:
        raise ValueError("UNRESOLVED_HIGH_WARNING_BLOCKS_VALIDATION")

    model_version = _model_version(summary, request.domain)
    result = ResultRecord(
        result_id=f"RESULT-{request.question_id}-{experiment_id}",
        question_id=request.question_id,
        source=f"registered {request.domain.value} results manifest",
        artifact_path=manifest_relative,
        sha256=hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        status="validated",
        created_by="RESEARCH_AGENT_REGISTERED_EXPERIMENT_BRIDGE",
        model_version=model_version,
        source_experiment=experiment_id,
        payload_pointer=(
            "/questions/"
            + request.question_id.replace("~", "~0").replace("/", "~1")
        ),
    )
    plan = ValidationPlan(
        claim_id=request.claim_id,
        validation_type=proposal.kind.value,
        why_this_validation=proposal.rationale,
        minimal_test=(
            f"Run registered {request.domain.value} config {request.config_path} "
            "and apply explicit Results Manifest checks."
        ),
        expected_signal=proposal.expected_signal,
        failure_meaning=proposal.failure_meaning,
        cost_level=CostLevel(proposal.cost_level),
    )
    validation = ValidationRecord(
        validation_id=f"VALIDATION-{request.question_id}-{experiment_id}",
        claim_id=request.claim_id,
        plan=plan,
        status="PASSED",
        evidence_paths=(
            manifest_relative,
            f"{run_relative}/experiment.json",
            f"{run_relative}/warnings-snapshot.json",
            f"{run_relative}/artifact-index.json",
        ),
        interpretation=(
            "The existing domain pipeline completed with a validated manifest, "
            "a verified Artifact Index v2, no unresolved high warning, and all "
            f"{len(checks)} declared evidence check(s) passed."
        ),
        created_by="RESEARCH_AGENT_REGISTERED_EXPERIMENT_BRIDGE",
        model_version=model_version,
    )
    return ExperimentBridgeResult(
        domain=request.domain,
        experiment_id=experiment_id,
        project_state=str(summary.project_state),
        config_validator=validator,
        result=result,
        validation=validation,
        artifact_index_path=f"{run_relative}/artifact-index.json",
    )


@dataclass(frozen=True, slots=True)
class RegisteredResultBinding(JsonRecord):
    """Non-authoritative binding from a rival candidate to one registered run."""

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
        if self.experiment_proposal not in self.modeling_proposal.experiment_proposals:
            raise ValueError("EXPERIMENT_NOT_ACCEPTED_BY_MODELING_PROPOSAL")
        semantic_values = (
            self.candidate.observed_quantity,
            self.candidate.metric,
            self.candidate.unit,
            self.candidate.condition_id,
        )
        if any(not value.strip() for value in semantic_values):
            raise ValueError("REGISTERED_BINDING_REQUIRES_FULL_SEMANTICS")
        digest = self.config_sha256.lower()
        if len(digest) != 64 or any(char not in "0123456789abcdef" for char in digest):
            raise ValueError("config_sha256 must be a 64-character hexadecimal digest")
        if self.candidate.condition_id != f"config-sha256:{digest}":
            raise ValueError("CONDITION_MUST_BIND_THE_CONFIG_HASH")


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
    import csv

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


def _verified_question(
    *,
    binding: RegisteredResultBinding,
    proposal: DiscriminationProposal,
    executed: ExperimentBridgeResult,
) -> tuple[Path, dict[str, Any], Mapping[str, Any], dict[str, Any]]:
    candidate = binding.candidate
    if proposal.experiment_id != candidate.experiment_id:
        raise ValueError("SELECTED_EXPERIMENT_DOES_NOT_MATCH_DOMAIN_BINDING")
    if proposal.unresolved or proposal.constraint_conflicts:
        raise ValueError("SELECTED_EXPERIMENT_IS_NOT_EXECUTABLE_AS_DOMAIN_EVIDENCE")
    if executed.domain is not binding.request.domain:
        raise ValueError("DOMAIN_RESULT_DOES_NOT_MATCH_BINDING")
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
        raise ValueError("REGISTERED_RESULT_MISSING")
    if question.get("result_type") != binding.request.domain.value:
        raise ValueError("REGISTERED_RESULT_TYPE_MISMATCH")
    if question.get("status") != "validated":
        raise ValueError("REGISTERED_RESULT_NOT_VALIDATED")
    if question.get("source_experiment") != executed.experiment_id:
        raise ValueError("REGISTERED_RESULT_SOURCE_EXPERIMENT_MISMATCH")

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
    condition_id = f"config-sha256:{actual_config_hash}"
    if condition_id != candidate.condition_id:
        raise ValueError("REGISTERED_CONDITION_MISMATCH")
    index_path = _project_file(project, executed.artifact_index_path)
    index = _load_object(index_path, "ARTIFACT_INDEX")
    integrity_errors = verify_artifact_index(project, index)
    if integrity_errors:
        raise ValueError("ARTIFACT_INDEX_INVALID: " + integrity_errors[0])
    _require_registry_success(project, executed.experiment_id)
    return project, manifest, question, detail


def _pointer_for(question_id: str, suffix: str) -> str:
    escaped = question_id.replace("~", "~0").replace("/", "~1")
    return "/questions/" + escaped + suffix


def _observation(
    *,
    binding: RegisteredResultBinding,
    executed: ExperimentBridgeResult,
    raw_value: float,
    quantity: str,
    metric: str,
    unit: str,
    pointer: str,
    source: str,
    producer: str,
) -> ObservedEvidence:
    candidate = binding.candidate
    if quantity != candidate.observed_quantity:
        raise ValueError("REGISTERED_QUANTITY_MISMATCH")
    if metric != candidate.metric:
        raise ValueError("REGISTERED_METRIC_MISMATCH")
    if unit != candidate.unit:
        raise ValueError("REGISTERED_UNIT_MISMATCH")
    return ObservedEvidence(
        experiment_id=candidate.experiment_id,
        observed=raw_value,
        source=source,
        notes="RAW_VALUE used without scaling, normalization, clipping, or smoothing.",
        observed_quantity=quantity,
        metric=metric,
        unit=unit,
        condition_id=candidate.condition_id,
        producer=producer,
        source_experiment=executed.experiment_id,
        artifact_path=executed.result.artifact_path,
        artifact_sha256=executed.result.sha256,
        payload_pointer=pointer,
        validation_status="validated",
        transformation="NONE",
    )


def _from_prediction(
    binding: RegisteredResultBinding,
    proposal: DiscriminationProposal,
    executed: ExperimentBridgeResult,
) -> ObservedEvidence:
    _project, _manifest, question, detail = _verified_question(
        binding=binding, proposal=proposal, executed=executed
    )
    if executed.domain is not ExperimentDomain.PREDICTION:
        raise ValueError("DOMAIN_RESULT_IS_NOT_PREDICTION")
    baseline = question.get("baseline_comparison")
    if not isinstance(baseline, Mapping):
        raise ValueError("PREDICTION_BASELINE_COMPARISON_MISSING")
    metric = baseline.get("primary_metric")
    raw_value = _finite_number(baseline.get("selected_metric"))
    parameters = detail.get("parameters")
    task = parameters.get("task") if isinstance(parameters, Mapping) else None
    data = parameters.get("data") if isinstance(parameters, Mapping) else None
    selection = parameters.get("selection") if isinstance(parameters, Mapping) else None
    if not isinstance(task, Mapping) or not isinstance(data, Mapping) or not isinstance(
        selection, Mapping
    ):
        raise ValueError("REGISTERED_PREDICTION_SEMANTICS_MISSING")
    unit = str(task.get("unit") or "")
    if selection.get("primary_metric") != metric:
        raise ValueError("PREDICTION_CONFIG_METRIC_MISMATCH")
    quantity = f"{data.get('target_column')}:time_ordered_backtest_error"
    return _observation(
        binding=binding,
        executed=executed,
        raw_value=raw_value,
        quantity=quantity,
        metric=str(metric),
        unit=unit,
        pointer=_pointer_for(binding.request.question_id, "/baseline_comparison/selected_metric"),
        source="registered prediction results manifest",
        producer="cumcm_lab.prediction.pipeline.run_prediction_pipeline",
    )


def _from_optimization(
    binding: RegisteredResultBinding,
    proposal: DiscriminationProposal,
    executed: ExperimentBridgeResult,
) -> ObservedEvidence:
    _project, _manifest, question, _detail = _verified_question(
        binding=binding, proposal=proposal, executed=executed
    )
    metric = binding.candidate.metric
    if metric == "objective_value":
        raw_value = _finite_number(question.get("objective_value"))
        pointer = _pointer_for(binding.request.question_id, "/objective_value")
    elif metric == "relative_gap":
        raw_value = _finite_number(question.get("relative_gap"))
        pointer = _pointer_for(binding.request.question_id, "/relative_gap")
    elif metric == "maximum_constraint_violation":
        feasibility = question.get("feasibility")
        if not isinstance(feasibility, Mapping):
            raise ValueError("OPTIMIZATION_FEASIBILITY_MISSING")
        raw_value = _finite_number(feasibility.get("maximum_constraint_violation"))
        pointer = _pointer_for(
            binding.request.question_id, "/feasibility/maximum_constraint_violation"
        )
    else:
        raise ValueError("OPTIMIZATION_METRIC_NOT_IN_MANIFEST")
    quantity = binding.candidate.observed_quantity
    if metric == "maximum_constraint_violation" and "residual" not in quantity:
        raise ValueError("OPTIMIZATION_QUANTITY_MUST_NAME_CONSTRAINT_RESIDUAL")
    if metric == "objective_value" and not any(
        token in quantity for token in ("objective", "declared_objective", str(question.get("selected_model") or ""))
    ):
        raise ValueError("OPTIMIZATION_QUANTITY_MUST_NAME_DECLARED_OBJECTIVE")
    return _observation(
        binding=binding,
        executed=executed,
        raw_value=raw_value,
        quantity=quantity,
        metric=metric,
        unit=binding.candidate.unit,
        pointer=pointer,
        source="registered optimization results manifest",
        producer="cumcm_lab.optimization.pipeline.run_optimization_pipeline",
    )


def _from_evaluation(
    binding: RegisteredResultBinding,
    proposal: DiscriminationProposal,
    executed: ExperimentBridgeResult,
) -> ObservedEvidence:
    _project, _manifest, question, _detail = _verified_question(
        binding=binding, proposal=proposal, executed=executed
    )
    metric = binding.candidate.metric
    stability = question.get("rank_stability")
    if not isinstance(stability, Mapping):
        raise ValueError("EVALUATION_RANK_STABILITY_MISSING")
    if metric in {"spearman", "kendall", "top_k_consistency", "first_place_retention"}:
        raw_value = _finite_number(stability.get(metric))
        pointer = _pointer_for(binding.request.question_id, f"/rank_stability/{metric}")
    else:
        raise ValueError("EVALUATION_METRIC_NOT_IN_MANIFEST")
    method = str(question.get("selected_evaluation_method") or question.get("selected_model") or "")
    quantity = binding.candidate.observed_quantity
    if method and method not in quantity and "ranking" not in quantity:
        raise ValueError("EVALUATION_QUANTITY_MUST_NAME_RANKING_OBJECT")
    return _observation(
        binding=binding,
        executed=executed,
        raw_value=raw_value,
        quantity=quantity,
        metric=metric,
        unit=binding.candidate.unit,
        pointer=pointer,
        source="registered evaluation results manifest",
        producer="cumcm_lab.evaluation.pipeline.run_evaluation_pipeline",
    )


def _from_statistics(
    binding: RegisteredResultBinding,
    proposal: DiscriminationProposal,
    executed: ExperimentBridgeResult,
) -> ObservedEvidence:
    _project, _manifest, question, _detail = _verified_question(
        binding=binding, proposal=proposal, executed=executed
    )
    metric = binding.candidate.metric
    primary = question.get("primary_results")
    if not isinstance(primary, Mapping):
        raise ValueError("STATISTICS_PRIMARY_RESULTS_MISSING")
    if metric not in primary:
        raise ValueError("STATISTICS_METRIC_NOT_IN_PRIMARY_RESULTS")
    raw_value = _finite_number(primary.get(metric))
    quantity = binding.candidate.observed_quantity
    outcome = str(question.get("outcome") or "")
    if outcome and outcome not in quantity and "estimand" not in quantity:
        raise ValueError("STATISTICS_QUANTITY_MUST_NAME_ESTIMAND")
    return _observation(
        binding=binding,
        executed=executed,
        raw_value=raw_value,
        quantity=quantity,
        metric=metric,
        unit=binding.candidate.unit,
        pointer=_pointer_for(binding.request.question_id, f"/primary_results/{metric}"),
        source="registered statistics results manifest",
        producer="cumcm_lab.statistics.pipeline.run_statistics_pipeline",
    )


def observed_evidence_from_registered_result(
    *,
    binding: RegisteredResultBinding,
    proposal: DiscriminationProposal,
    executed: ExperimentBridgeResult,
) -> ObservedEvidence:
    """Read a verified registered result and translate one declared scalar."""

    domain = binding.request.domain
    if domain is ExperimentDomain.PREDICTION:
        return _from_prediction(binding, proposal, executed)
    if domain is ExperimentDomain.OPTIMIZATION:
        return _from_optimization(binding, proposal, executed)
    if domain is ExperimentDomain.EVALUATION:
        return _from_evaluation(binding, proposal, executed)
    if domain is ExperimentDomain.STATISTICS:
        return _from_statistics(binding, proposal, executed)
    raise ValueError(f"Unsupported experiment domain: {domain}")
