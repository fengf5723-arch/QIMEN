"""Pure epistemic-contract construction from registered result evidence."""

from __future__ import annotations

from typing import Any

from .model_choice import result_type


def make_epistemic_contract(
    *,
    evidence_mode: str,
    claim_kind: str,
    validation_status: str,
    required_qualifiers: list[str] | None = None,
    assumptions: list[str] | None = None,
    uncertainty_kind: str = "NONE",
    uncertainty_phrases: list[str] | None = None,
    sample_size: int | None = None,
    interval: list[float] | None = None,
    optimality_status: str = "UNKNOWN",
    causal_status: str = "NOT_APPLICABLE",
    universal: bool = False,
    extrapolation_status: str = "NOT_APPLICABLE",
    target_status: str = "DIRECT",
) -> dict[str, Any]:
    """Create the small, explicit epistemic ceiling used by paper consumers."""

    qualifiers = list(dict.fromkeys(required_qualifiers or []))
    assumptions = list(dict.fromkeys(assumptions or []))
    uncertainty_phrases = list(dict.fromkeys(uncertainty_phrases or []))
    scope_phrases = [
        phrase
        for phrase in qualifiers
        if phrase not in assumptions and phrase not in uncertainty_phrases
    ]
    return {
        "contract_version": 1,
        "evidence_mode": evidence_mode,
        "claim_kind": claim_kind,
        "validation_status": validation_status,
        "optimality_status": optimality_status,
        "causal_status": causal_status,
        "scope": {"universal": universal, "required_phrases": scope_phrases},
        "assumptions": assumptions,
        "uncertainty": {
            "kind": uncertainty_kind,
            "required_phrases": uncertainty_phrases,
            "sample_size": sample_size,
            "interval": interval,
        },
        "required_qualifiers": qualifiers,
        "extrapolation_status": extrapolation_status,
        "target_status": target_status,
    }


def _reliability_summary(question: dict[str, Any]) -> dict[str, Any] | None:
    value = question.get(
        "MODEL_RELIABILITY_SUMMARY",
        question.get("model_reliability_summary"),
    )
    if not isinstance(value, dict):
        return None
    nested = value.get("MODEL_RELIABILITY_SUMMARY")
    return nested if isinstance(nested, dict) else value


def result_epistemic_contract(question: dict[str, Any]) -> tuple[dict[str, Any], str]:
    """Return a conservative contract and prefix for a Result conclusion."""

    kind = result_type(question)
    prefix = "在当前登记结果范围内"
    registered_validation = question.get("validation")
    validation_status = (
        "VALIDATED"
        if isinstance(registered_validation, (list, dict)) and bool(registered_validation)
        else "EMPIRICAL"
    )
    if kind == "optimization":
        if (
            question.get("proven_optimal") is True
            and question.get("solution_status") not in {None, "optimal"}
        ):
            raise ValueError(
                "Optimization Result has inconsistent proven_optimal and solution_status"
            )
        reliability = _reliability_summary(question)
        if (
            reliability is not None
            and reliability.get("OPTIMALITY_EVIDENCE_REQUIRED") is True
            and reliability.get("OPTIMALITY_CLAIM_STATUS") != "SUPPORTED"
        ):
            recommended = reliability.get("RECOMMENDED_CLAIM")
            scoped_prefix = str(reliability.get("CLAIM_SCOPE") or "").strip()
            if not scoped_prefix or scoped_prefix == "UNSPECIFIED":
                scoped_prefix = (
                    "在已搜索区域内"
                    if recommended == "BEST_WITHIN_SEARCHED_REGION"
                    else "在当前已评估候选中"
                )
            return (
                make_epistemic_contract(
                    evidence_mode="NUMERICAL",
                    claim_kind="EMPIRICAL_BEST",
                    validation_status=validation_status,
                    required_qualifiers=[scoped_prefix],
                    optimality_status="BEST_OBSERVED",
                ),
                scoped_prefix,
            )
        if question.get("proven_optimal") is True:
            return (
                make_epistemic_contract(
                    evidence_mode="EXACT",
                    claim_kind="GLOBAL_OPTIMUM",
                    validation_status="PROVEN",
                    required_qualifiers=[prefix],
                    optimality_status="GLOBALLY_OPTIMAL_PROVEN",
                ),
                prefix,
            )
        return (
            make_epistemic_contract(
                evidence_mode="NUMERICAL",
                claim_kind="FEASIBILITY",
                validation_status=validation_status,
                required_qualifiers=[prefix],
                optimality_status="FEASIBLE",
            ),
            prefix,
        )
    if kind == "statistics":
        return (
            make_epistemic_contract(
                evidence_mode="OBSERVATIONAL",
                claim_kind="ASSOCIATION",
                validation_status=validation_status,
                required_qualifiers=[prefix],
                causal_status="ASSOCIATION_ONLY",
            ),
            prefix,
        )
    if kind == "prediction":
        return (
            make_epistemic_contract(
                evidence_mode="EMPIRICAL",
                claim_kind="PREDICTION",
                validation_status=validation_status,
                required_qualifiers=[prefix, "模型估计"],
                uncertainty_kind="ESTIMATE",
                uncertainty_phrases=["模型估计"],
                extrapolation_status="INTERPOLATION_ONLY",
            ),
            prefix,
        )
    return (
        make_epistemic_contract(
            evidence_mode="DERIVED",
            claim_kind="COMPARISON",
            validation_status=validation_status,
            required_qualifiers=[prefix],
        ),
        prefix,
    )


def claim_binding_evidence(
    question: dict[str, Any], *, semantic_context_verified: bool
) -> dict[str, bool]:
    """Derive binding strength from registered Result evidence, never constants."""

    validation = question.get("validation")
    validation_registered = isinstance(validation, (list, dict)) and bool(validation)
    records = question.get("warning_records", [])
    unresolved_high = bool(
        isinstance(records, list)
        and any(
            isinstance(item, dict)
            and item.get("severity") == "high"
            and item.get("resolved") is not True
            for item in records
        )
    )
    return {
        "experiment_completed": question.get("status") == "validated",
        "independent_validation": validation_registered,
        "critical_ambiguities_resolved": semantic_context_verified and not unresolved_high,
    }
