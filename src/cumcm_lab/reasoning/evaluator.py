"""P0 Modeling-Reasoning Authority evaluator.

Deterministic: reads the frozen local JSON Schema and the contract dict, with no
Git access, no LLM judging and no result-metric inspection. It answers exactly
one question — does this contract carry a sufficient, explicit, non-self-granted
modeling reason? — and NOT whether that reason is technically optimal.

Only the ten MR-CORE authority invariants live here. Modeling Quality
Hardening (MR-QUAL-01..12), the binding layer (B1-B4 / G1 / G2), STALE snapshot
propagation and domain validators are deliberately out of P0 scope.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from ..semantics.requirements import (
    REQUIREMENT_CLASSES,
    unclassified_load_bearing_requirements,
)
from .semantic_checks import semantic_quality_findings
from ..runtime.resources import bundle_resource

try:
    from jsonschema import Draft202012Validator
except ImportError:  # pragma: no cover - exercised only by broken installations
    Draft202012Validator = None  # type: ignore[assignment,misc]

# Severity lattice: BLOCK > NEEDS_HUMAN_DECISION > REQUIRE_DISCLOSURE > WARN.
_SEVERITY_ORDER: dict[str, int] = {
    "BLOCK": 4,
    "NEEDS_HUMAN_DECISION": 3,
    "REQUIRE_DISCLOSURE": 2,
    "WARN": 1,
}

_SUPPORTED_SCHEMA_VERSIONS: frozenset[int] = frozenset({1})

_REQUIRED_SECTIONS: tuple[str, ...] = (
    "problem",
    "interpretation",
    "candidate_models",
    "selection",
    "validation",
)

# External capability/model-class consistency registry. A model may only claim
# capabilities its model class actually provides; claiming outside this set is
# self-granted (e.g. an ASSOCIATIONAL model claiming CAUSAL_INFERENCE).
_MODEL_CLASS_CAPABILITIES: dict[str, frozenset[str]] = {
    "PREDICTIVE": frozenset({"PREDICTION", "CLASSIFICATION", "TIME_SERIES_FORECASTING"}),
    "ASSOCIATIONAL": frozenset({"ASSOCIATION"}),
    "PARAMETER_ESTIMATION": frozenset({"PARAMETER_ESTIMATION"}),
    "OPTIMIZATION": frozenset({"OPTIMIZATION"}),
    "EVALUATION": frozenset({"EVALUATION"}),
    "MECHANISTIC": frozenset({"PHYSICAL_MECHANISM"}),
    "SIMULATION": frozenset({"STOCHASTIC_SIMULATION"}),
}

_UNSUPPORTED_PROVENANCE: frozenset[str] = frozenset({"COMPUTATIONAL_CONVENIENCE", "HEURISTIC"})
_HIGH_TRUST_PROVENANCE: frozenset[str] = frozenset({"PROBLEM_SOURCE", "HUMAN_CONFIRMED"})
_LOAD_BEARING_REQUIREMENT_CLASSES: frozenset[str] = frozenset(
    {
        "HARD",
        "MUST",
        "SHALL",
        "AT_LEAST",
        "AT_MOST",
        "PHYSICAL_FEASIBILITY",
        "LEGAL_TRANSITION",
    }
)
def _schema_path() -> Path:
    return bundle_resource("schemas", "modeling-reasoning-contract.schema.json")


def __getattr__(name: str) -> Any:
    if name == "_SCHEMA_PATH":
        return _schema_path()
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def _finding(code: str, severity: str, message: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "message": message}


def _report(findings: list[dict[str, str]]) -> dict[str, Any]:
    if not findings:
        status = "PASS"
    else:
        status = max(
            (item["severity"] for item in findings),
            key=lambda severity: _SEVERITY_ORDER[severity],
        )
    return {
        "status": status,
        "can_approve": status in {"PASS", "WARN"},
        "can_publish": status == "PASS",
        "findings": findings,
    }


@lru_cache(maxsize=1)
def _contract_validator() -> Any:
    if Draft202012Validator is None:
        raise RuntimeError("jsonschema is not installed")
    schema = json.loads(_schema_path().read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema)


def _schema_findings(contract: dict[str, Any]) -> list[dict[str, str]]:
    try:
        errors = sorted(
            _contract_validator().iter_errors(contract),
            key=lambda error: tuple(str(part) for part in error.absolute_path),
        )
    except (OSError, ValueError, RuntimeError) as exc:
        return [
            _finding(
                "MR_SCHEMA_RUNTIME_UNAVAILABLE",
                "BLOCK",
                f"Modeling Reasoning Schema cannot be executed: {exc}",
            )
        ]
    if not errors:
        return []
    preview = "; ".join(
        f"{'/'.join(str(part) for part in error.absolute_path) or '<root>'}: {error.message}"
        for error in errors[:3]
    )
    return [
        _finding(
            "MR_CONTRACT_SCHEMA_INVALID",
            "BLOCK",
            f"contract violates the executable Schema: {preview}",
        )
    ]


def _selected_model(contract: dict[str, Any]) -> dict[str, Any] | None:
    selection = contract.get("selection", {})
    selected_id = selection.get("selected_model_id")
    if not isinstance(selected_id, str):
        return None
    for candidate in contract.get("candidate_models", []):
        if isinstance(candidate, dict) and candidate.get("model_id") == selected_id:
            return candidate
    return None


def _check_selected_identity(
    findings: list[dict[str, str]],
    candidate_models: list[dict[str, Any]],
    selection: dict[str, Any],
) -> None:
    model_ids = [candidate["model_id"] for candidate in candidate_models]
    if len(model_ids) != len(set(model_ids)):
        findings.append(
            _finding(
                "MR_DUPLICATE_CANDIDATE_ID",
                "BLOCK",
                "candidate model identifiers must be unique",
            )
        )
    selected_id = selection.get("selected_model_id")
    selected_status_ids = [
        candidate["model_id"]
        for candidate in candidate_models
        if candidate.get("status") == "SELECTED"
    ]
    if len(selected_status_ids) != 1 or selected_status_ids[0] != selected_id:
        findings.append(
            _finding(
                "MR_SELECTED_IDENTITY_CONTRADICTION",
                "BLOCK",
                "selection.selected_model_id must identify the only SELECTED candidate",
            )
        )


def _check_capability(
    findings: list[dict[str, str]],
    problem: dict[str, Any],
    selected: dict[str, Any],
) -> None:
    required = problem.get("required_capabilities", [])
    if not isinstance(required, list):
        required = []
    capabilities = selected.get("capabilities", [])
    if not isinstance(capabilities, list):
        capabilities = []
    capability_set = set(capabilities)

    for capability in required:
        if capability not in capability_set:
            findings.append(
                _finding(
                    "MR_CAUSAL_CAPABILITY_GAP",
                    "BLOCK",
                    f"required capability {capability!r} is not covered by the selected model",
                )
            )
            break

    model_class = selected.get("model_class")
    supported = _MODEL_CLASS_CAPABILITIES.get(model_class)
    if supported is not None:
        for capability in capabilities:
            if capability not in supported:
                findings.append(
                    _finding(
                        "MR_CAPABILITY_PROVENANCE_UNSUPPORTED",
                        "BLOCK",
                        f"model class {model_class!r} cannot self-grant capability {capability!r}",
                    )
                )
                break


def _check_assumptions(
    findings: list[dict[str, str]],
    assumptions: Any,
    selected: dict[str, Any],
) -> None:
    if not isinstance(assumptions, list):
        assumptions = []
    declared_ids = {
        item.get("assumption_id")
        for item in assumptions
        if isinstance(item, dict) and item.get("assumption_id") is not None
    }
    selected_assumption_ids = selected.get("assumption_ids", [])
    if not isinstance(selected_assumption_ids, list):
        selected_assumption_ids = []
    for assumption_id in selected_assumption_ids:
        if assumption_id not in declared_ids:
            findings.append(
                _finding(
                    "MR_UNDECLARED_MATERIAL_ASSUMPTION",
                    "BLOCK",
                    f"selected model references undeclared assumption {assumption_id!r}",
                )
            )
            break

    for assumption in assumptions:
        if not isinstance(assumption, dict):
            continue
        if assumption.get("material") is not True:
            continue
        if assumption.get("outcome_flip") is True:
            findings.append(
                _finding(
                    "MR_DISTRIBUTION_SENSITIVITY_FLIP",
                    "BLOCK",
                    "material assumption flips the outcome under sensitivity",
                )
            )
            continue
        provenance = assumption.get("provenance")
        if provenance in _UNSUPPORTED_PROVENANCE:
            findings.append(
                _finding(
                    "MR_UNSUPPORTED_MATERIAL_ASSUMPTION",
                    "NEEDS_HUMAN_DECISION",
                    f"material assumption has unsupported provenance {provenance!r}",
                )
            )
            continue
        if provenance in _HIGH_TRUST_PROVENANCE and not assumption.get("evidence_refs"):
            findings.append(
                _finding(
                    "MR_PROVENANCE_EVIDENCE_REQUIRED",
                    "NEEDS_HUMAN_DECISION",
                    f"material assumption claims {provenance!r} provenance without evidence",
                )
            )


def _check_interpretation(
    findings: list[dict[str, str]],
    interpretation: dict[str, Any],
) -> None:
    outcome_invariant = interpretation.get("outcome_invariant_across_interpretations")
    resolution_method = interpretation.get("resolution_method")
    selected_id = interpretation.get("selected_interpretation_id")
    state = interpretation.get("state")
    if outcome_invariant is False and (
        resolution_method in (None, "", "NONE", "UNRESOLVED")
        or selected_id in (None, "", "NONE", "UNRESOLVED")
        or state == "AMBIGUOUS"
    ):
        findings.append(
            _finding(
                "MR_UNRESOLVED_INTERPRETATION_FLIP",
                "BLOCK",
                "interpretations flip the outcome but none is resolved",
            )
        )
    if resolution_method == "HUMAN" and not interpretation.get("resolution_evidence_refs"):
        findings.append(
            _finding(
                "MR_INVALID_HUMAN_RESOLUTION",
                "BLOCK",
                "human interpretation resolution lacks evidence",
            )
        )


def _check_competition(
    findings: list[dict[str, str]],
    candidate_models: list[Any],
    selection: dict[str, Any],
) -> None:
    non_selected = [
        candidate
        for candidate in candidate_models
        if isinstance(candidate, dict) and candidate.get("status") != "SELECTED"
    ]
    if not non_selected and not selection.get("alternatives_unnecessary_reason"):
        findings.append(
            _finding(
                "MR_CANDIDATE_COMPETITION_MISSING",
                "NEEDS_HUMAN_DECISION",
                "non-trivial selection has no competing alternative or explicit justification",
            )
        )


def _check_validation(
    findings: list[dict[str, str]],
    validation: dict[str, Any],
) -> None:
    if validation.get("fit_only") is True:
        findings.append(
            _finding("MR_TRAINING_FIT_ONLY", "BLOCK", "training fit is presented as validation")
        )
    if validation.get("validated") is True and not validation.get("evidence_refs"):
        findings.append(
            _finding("MR_VALIDATION_SELF_ATTESTED", "BLOCK", "validation is self-attested without evidence")
        )


def _check_optimization(
    findings: list[dict[str, str]],
    optimization: dict[str, Any],
    problem: dict[str, Any],
) -> None:
    if optimization.get("objective_alignment") == "MISMATCH":
        findings.append(
            _finding(
                "MR_OBJECTIVE_ALIGNMENT_GAP",
                "BLOCK",
                "optimization objective does not align with the question target",
            )
        )

    hard_constraints = problem.get("hard_constraints", [])
    if not isinstance(hard_constraints, list):
        hard_constraints = []
    records = problem.get("requirement_records", [])
    if not isinstance(records, list):
        records = []
    if unclassified_load_bearing_requirements(records):
        findings.append(
            _finding(
                "MR_UNCLASSIFIED_LOAD_BEARING_REQUIREMENT",
                "BLOCK",
                "a load-bearing requirement remains unclassified prose",
            )
        )
    for record in records:
        if not isinstance(record, dict):
            continue
        if record.get("classification") not in REQUIREMENT_CLASSES:
            continue
        if record.get("classification") != "HARD_CONSTRAINT":
            continue
        constraint_id = record.get("constraint_id")
        match = next(
            (
                item
                for item in hard_constraints
                if isinstance(item, dict) and item.get("constraint_id") == constraint_id
            ),
            None,
        )
        if match is None or match.get("requirement_class") not in _LOAD_BEARING_REQUIREMENT_CLASSES:
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_NOT_TRACED",
                    "BLOCK",
                    "classified hard constraint is not linked to a traced load-bearing constraint",
                )
            )
            break
    for constraint in hard_constraints:
        if isinstance(constraint, dict) and constraint.get("status") == "MISSING":
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_OMITTED",
                    "BLOCK",
                    "a question hard constraint is missing from the formulation",
                )
            )
            break

    trace_fields = (
        "statement",
        "source_ref",
        "mathematical_expression",
        "constrained_variables",
        "enforcement_refs",
        "validation_refs",
        "validation_information_class",
        "negative_case",
        "dependent_claim_ids",
        "dependent_figure_ids",
        "dependent_paper_refs",
    )
    for constraint in hard_constraints:
        if not isinstance(constraint, dict):
            continue
        classified = constraint.get("requirement_class") in _LOAD_BEARING_REQUIREMENT_CLASSES
        linked = any(
            isinstance(record, dict)
            and record.get("classification") == "HARD_CONSTRAINT"
            and record.get("constraint_id") == constraint.get("constraint_id")
            for record in records
        )
        if not classified and not linked:
            continue
        missing_trace = [field for field in trace_fields if field not in constraint]
        if missing_trace:
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_TRACE_INCOMPLETE",
                    "BLOCK",
                    "load-bearing hard constraint lacks trace fields: "
                    + ", ".join(missing_trace),
                )
            )
            continue
        if not constraint.get("mathematical_expression") or not constraint.get(
            "constrained_variables"
        ):
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_FORMALIZATION_MISSING",
                    "BLOCK",
                    "load-bearing hard constraint has no mathematical expression or constrained state",
                )
            )
        if not constraint.get("enforcement_refs"):
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_ENFORCEMENT_MISSING",
                    "BLOCK",
                    "load-bearing hard constraint has no solver or candidate-filter enforcement path",
                )
            )
        if not constraint.get("validation_refs"):
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_VALIDATOR_MISSING",
                    "BLOCK",
                    "load-bearing hard constraint has no independent validator path",
                )
            )
        negative = constraint.get("negative_case")
        if not isinstance(negative, dict) or not negative.get("description") or not negative.get(
            "test_ref"
        ):
            findings.append(
                _finding(
                    "MR_HARD_CONSTRAINT_NEGATIVE_CASE_MISSING",
                    "BLOCK",
                    "load-bearing hard constraint has no executable falsification case",
                )
            )

    declared_ids = {
        constraint.get("constraint_id")
        for constraint in hard_constraints
        if isinstance(constraint, dict) and constraint.get("constraint_id") is not None
    }
    implemented = optimization.get("implemented_constraint_ids", [])
    if not isinstance(implemented, list):
        implemented = []
    for constraint_id in implemented:
        if constraint_id not in declared_ids:
            findings.append(
                _finding(
                    "MR_PHANTOM_CONSTRAINT",
                    "BLOCK",
                    f"implemented constraint {constraint_id!r} is not declared in the problem",
                )
            )
            break


def _check_units(findings: list[dict[str, str]], units: dict[str, Any]) -> None:
    if units.get("status") == "INCONSISTENT":
        findings.append(
            _finding("MR_MATERIAL_UNIT_ERROR", "BLOCK", "material unit/dimension inconsistency")
        )


def _check_proxy(findings: list[dict[str, str]], problem: dict[str, Any]) -> None:
    if (
        problem.get("target_status") == "PROXY"
        and problem.get("target_alignment") == "MISMATCH"
    ):
        findings.append(
            _finding(
                "MR_PROXY_TARGET_LAUNDERING",
                "BLOCK",
                "a proxy is promoted to the question target",
            )
        )


def evaluate_reasoning_contract(contract: dict[str, Any]) -> dict[str, Any]:
    """Evaluate one Modeling Reasoning contract against the P0 authority rules.

    Returns ``{"status", "can_approve", "can_publish", "findings"}`` where
    ``status`` is the highest-severity finding (or PASS) and each finding is
    ``{"code", "severity", "message"}``.
    """
    if not isinstance(contract, dict):
        return _report(
            [_finding("MR_MISSING_REQUIRED_SECTION", "BLOCK", "contract must be an object")]
        )

    findings: list[dict[str, str]] = []

    if contract.get("schema_version") not in _SUPPORTED_SCHEMA_VERSIONS:
        findings.append(
            _finding(
                "MR_UNKNOWN_SCHEMA_VERSION",
                "BLOCK",
                f"unsupported schema_version {contract.get('schema_version')!r}",
            )
        )
        return _report(findings)

    for section in _REQUIRED_SECTIONS:
        value = contract.get(section)
        valid = isinstance(value, list) if section == "candidate_models" else isinstance(value, dict)
        if not valid:
            findings.append(
                _finding(
                    "MR_MISSING_REQUIRED_SECTION",
                    "BLOCK",
                    f"missing or malformed required section: {section}",
                )
            )
    if findings:
        return _report(findings)

    findings.extend(_schema_findings(contract))
    if findings:
        return _report(findings)

    _check_selected_identity(
        findings,
        contract["candidate_models"],
        contract["selection"],
    )

    selected = _selected_model(contract)
    if selected is None:
        findings.append(
            _finding(
                "MR_SELECTION_NOT_GROUNDED",
                "BLOCK",
                "selected_model_id is absent from candidate_models",
            )
        )
        return _report(findings)
    if any(finding["severity"] == "BLOCK" for finding in findings):
        return _report(findings)

    problem = contract["problem"]
    _check_capability(findings, problem, selected)
    _check_assumptions(findings, contract.get("assumptions", []), selected)
    _check_interpretation(findings, contract["interpretation"])
    _check_competition(findings, contract["candidate_models"], contract["selection"])
    _check_validation(findings, contract["validation"])
    _check_optimization(findings, contract.get("optimization", {}), problem)
    _check_units(findings, contract.get("units", {}))
    _check_proxy(findings, problem)
    findings.extend(semantic_quality_findings(contract, selected))

    return _report(findings)
