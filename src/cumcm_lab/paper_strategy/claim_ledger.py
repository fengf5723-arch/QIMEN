"""Claim-evidence ledger generation and validation."""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any, Iterable

from ..semantics import (
    evidence_strength_for_validation,
    epistemic_contract_ceiling_findings,
    epistemic_ledger_readiness,
    ledger_counts,
    semantic_binding_readiness,
)
from .authority import evaluate_claim_candidate
from .claim_ledger_validation import validate_claim_ledger
from .config import atomic_write_object, load_json_object
from .epistemic_contracts import (
    claim_binding_evidence,
    make_epistemic_contract,
    result_epistemic_contract,
)
from .model_choice import baseline_method, selected_method


_HUMAN_GATE_ARTIFACTS = {
    "H1": "problem-understanding",
    "H2": "assumptions",
    "H3": "model-choices",
    "H4": "result-interpretations",
    "H5": "innovations",
    "H6": "final-conclusions",
}
from .claim_gate import (claim_semantics_gate_enabled,
    enable_claim_semantics_gate)


def _human_source_artifact(question_id: str, gate_id: str) -> str | None:
    if gate_id == "H5":
        return "human/innovations/H5-decision.yaml"
    directory = _HUMAN_GATE_ARTIFACTS.get(gate_id)
    if directory is None:
        return None
    return f"human/{directory}/{question_id}.yaml"


def _source_table(question: dict[str, Any]) -> str | None:
    tables = question.get("tables", [])
    if isinstance(tables, list):
        for item in tables:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                return str(item["path"])
    for key in (
        "future_predictions_file",
        "decision_variables_file",
        "coefficient_table_file",
        "ranking_file",
    ):
        if isinstance(question.get(key), str):
            return str(question[key])
    return None


def _source_figure(question: dict[str, Any]) -> str | None:
    figures = question.get("figures", [])
    if isinstance(figures, list):
        for item in figures:
            if isinstance(item, dict) and isinstance(item.get("path"), str):
                return str(item["path"])
    return None


def _finite_numbers(value: Any, prefix: str = "") -> Iterable[tuple[str, float]]:
    if isinstance(value, bool):
        return
    if isinstance(value, (int, float)) and math.isfinite(float(value)):
        yield prefix, float(value)
    elif isinstance(value, dict):
        for key, child in value.items():
            child_prefix = f"{prefix}.{key}" if prefix else str(key)
            yield from _finite_numbers(child, child_prefix)


def _display(value: float) -> str:
    if value.is_integer():
        return str(int(value))
    return f"{value:.5g}"


def _registered_result_ids(question_id: str, question: dict[str, Any]) -> set[str]:
    experiment = str(question.get("source_experiment") or "")
    ids = {item for item in (experiment,) if item}
    if experiment:
        ids.add(f"RESULT-{question_id}-{experiment}")
    extra = question.get("registered_result_ids")
    if isinstance(extra, list):
        ids.update(str(item) for item in extra if str(item).strip())
    return ids


_UNVERIFIED_QUESTION_STATUSES = frozenset({
    "not_run", "pending", "planned", "designed_not_run", "skipped",
    "failed", "infeasible", "unbounded", "error", "rejected", "cancelled", "unverified", "unsupported", "unvalidated",
})
_VERIFIED_CONTRACT_STATUSES = frozenset({"EMPIRICAL", "VALIDATED", "CERTIFIED", "PROVEN", "VERIFIED"})


def _is_unverified_question(question: dict[str, Any]) -> bool:
    return any(
        str(question.get(k) or "").strip().lower() in _UNVERIFIED_QUESTION_STATUSES
        for k in ("status", "validation_status", "verification_status")
    )


def _insight_ledger_claim(
    question_id: str, question: dict[str, Any], candidate: Any, *, artifact_path: str
) -> dict[str, Any] | None:
    from ..reasoning.gate import result_evidence_covers_claim

    review = evaluate_claim_candidate(
        candidate,
        registered_result_ids=_registered_result_ids(question_id, question),
        evidence_identity_aligned=result_evidence_covers_claim(candidate, question),
    )
    if review["status"] != "ELIGIBLE_FOR_LEDGER_REVIEW":
        return None
    text = str(getattr(getattr(candidate, "claim", None), "text", "") or "").strip()
    if not text:
        return None
    experiment = str(question["source_experiment"])
    source_contract, _ = result_epistemic_contract(question)
    raw_v_status = str(source_contract.get("validation_status") or "").strip().upper()
    is_verified = (not _is_unverified_question(question)) and (raw_v_status in _VERIFIED_CONTRACT_STATUSES)
    effective_validation = source_contract["validation_status"] if is_verified else "UNVALIDATED"
    scoped_text = (
        f"在当前登记结果与已验证结构候选下，{text}" if is_verified else f"待验证候选命题（尚未完成验证）：{text}"
    )
    return {
        "claim_id": f"{question_id}-INSIGHT-{getattr(candidate, 'source_insight_id', 'UNKNOWN')}",
        "question_id": question_id, "section": "innovation", "claim_text": scoped_text,
        "claim_type": "innovation", "claim_strength": "registered" if is_verified else "candidate",
        "source_experiment": experiment, "source_table": _source_table(question),
        "source_figure": _source_figure(question), "source_data": "outputs/results-manifest.json",
        "source_artifact": artifact_path, "human_reasoning_entry": None, "citation_ids": [],
        "verification_status": "verified" if is_verified else "unsupported",
        "allowed_wording": "由已登记验证结果支持的建模结构" if is_verified else "待验证结构假设，不得作为已验证结论",
        "forbidden_wording": "用户直觉本身即证明", "number_evidence": [],
        "epistemic_contract": make_epistemic_contract(
            evidence_mode="EMPIRICAL" if is_verified else "ASSUMED",
            claim_kind="MODEL_PROPERTY",
            validation_status=effective_validation,
            required_qualifiers=["当前登记结果", "已验证结构候选"] if is_verified else ["待验证候选命题"],
        ),
    }


def _candidate_from_insight_artifact(payload: dict[str, Any]) -> Any | None:
    from types import SimpleNamespace

    if payload.get("status") not in {"PAPER_CANDIDATE"}:
        return None
    provenance = payload.get("provenance")
    origin = provenance.get("origin") if isinstance(provenance, dict) else None
    if origin != "USER_ORIGINATED":
        return None
    result_ids = payload.get("source_result_ids") or ()
    if not isinstance(result_ids, (list, tuple)) or not result_ids:
        return None
    text = str(payload.get("structural_claim") or "").strip()
    if not text:
        return None
    claim = SimpleNamespace(
        text=text,
        status="PAPER_CANDIDATE",
        source_result_ids=tuple(str(item) for item in result_ids),
    )
    return SimpleNamespace(
        claim=claim,
        source_insight_id=str(payload.get("insight_id") or ""),
        raw_user_insight=str(payload.get("raw_user_insight") or ""),
        mathematical_translation=str(payload.get("mathematical_translation") or ""),
        delta_from_baseline=str(payload.get("delta_from_baseline") or ""),
        structural_claim=text,
        model_id=payload.get("model_id") or payload.get("selected_model_id"),
        equations=payload.get("equations") or (),
        insight_payload=payload,
        attribution=("USER_ORIGINATED", "AI_TRANSLATED"),
        provenance=provenance if isinstance(provenance, dict) else {},
        canonical_ledger_written=bool(payload.get("canonical_ledger_written", False)),
    )


def load_insight_claim_candidates(project: Path, question_id: str) -> list[tuple[Any, str]]:
    directory = project / "analysis" / "math-intuition" / question_id
    if not directory.is_dir():
        return []
    loaded: list[tuple[Any, str]] = []
    for path in sorted(directory.glob("*.json")):
        try:
            payload = load_json_object(path)
        except (OSError, ValueError):
            continue
        candidate = _candidate_from_insight_artifact(payload)
        if candidate is None:
            continue
        relative = path.relative_to(project).as_posix()
        loaded.append((candidate, relative))
    return loaded


#: Highest validation status each evidence mode can honestly support.
#:
#: A claim generated from a Result may inherit a *weaker* validation status than
#: the Result carries, never a stronger one.  Copying a Result's PROVEN status
#: onto a claim whose own evidence mode is DERIVED or EMPIRICAL is precisely the
#: contradiction the semantic validator reports as
#: ``PROOF_WITHOUT_EXACT_OR_THEORETICAL_EVIDENCE``; the Result's own status stays
#: intact on the claims that actually carry it (numeric observations and
#: conclusions, which use the source contract verbatim).
_MODE_VALIDATION_CEILING = {
    "THEORETICAL": "PROVEN",
    "EXACT": "PROVEN",
    "EXPERIMENTAL": "CERTIFIED",
    "NUMERICAL": "VALIDATED",
    "SIMULATION": "VALIDATED",
    "OBSERVATIONAL": "VALIDATED",
    "EMPIRICAL": "VALIDATED",
    "DERIVED": "VALIDATED",
    "HEURISTIC": "HEURISTIC_ONLY",
    "ASSUMED": "UNVALIDATED",
}
_VALIDATION_ORDER = (
    "UNVALIDATED",
    "HEURISTIC_ONLY",
    "EMPIRICAL",
    "VALIDATED",
    "CERTIFIED",
    "PROVEN",
)


def bounded_validation_status(evidence_mode: str, requested: str | None) -> str:
    """Clamp ``requested`` to the ceiling this evidence mode can support.

    Clamping only ever lowers the status, so it cannot promote a DERIVED claim
    to PROVEN; an unknown request falls back to the mode's ceiling.
    """

    ceiling = _MODE_VALIDATION_CEILING.get(str(evidence_mode), "VALIDATED")
    if requested not in _VALIDATION_ORDER:
        return ceiling
    if _VALIDATION_ORDER.index(requested) <= _VALIDATION_ORDER.index(ceiling):
        return str(requested)
    return ceiling


def build_claim_ledger(
    question_id: str,
    question: dict[str, Any],
    author_entries: list[dict[str, Any]] | None = None,
    insight_claim_candidates: list[tuple[Any, str]] | None = None,
) -> dict[str, Any]:
    experiment = str(question["source_experiment"])
    is_not_run = _is_unverified_question(question)
    default_v_status = "unsupported" if is_not_run else "verified"
    source_contract, _ = result_epistemic_contract(question)
    if is_not_run:
        source_contract = {**source_contract, "validation_status": "UNVALIDATED"}
    table = _source_table(question)
    figure = _source_figure(question)
    claims: list[dict[str, Any]] = []
    claims.append({
        "claim_id": f"{question_id}-C001", "question_id": question_id, "section": "method",
        "claim_text": f"在当前登记结果中，主方法为 {selected_method(question)}。",
        "claim_type": "model_property", "claim_strength": "registered",
        "source_experiment": experiment, "source_table": table, "source_figure": None,
        "source_data": "outputs/results-manifest.json", "human_reasoning_entry": None,
        "citation_ids": [], "verification_status": default_v_status,
        "allowed_wording": "由当前验证实验选定", "forbidden_wording": "天然优于所有其他方法",
        "number_evidence": [],
        "epistemic_contract": make_epistemic_contract(
            evidence_mode="DERIVED", claim_kind="MODEL_PROPERTY",
            validation_status=bounded_validation_status("DERIVED", source_contract["validation_status"]),
            required_qualifiers=["当前登记结果"],
        ),
    })
    claims.append({
        "claim_id": f"{question_id}-C002", "question_id": question_id, "section": "comparison",
        "claim_text": f"在当前实验口径下，主方法与 {baseline_method(question)} 基线进行了登记比较。",
        "claim_type": "comparison", "claim_strength": "registered",
        "source_experiment": experiment, "source_table": table, "source_figure": figure,
        "source_data": "outputs/results-manifest.json", "human_reasoning_entry": None,
        "citation_ids": [], "verification_status": default_v_status,
        "allowed_wording": "在当前实验口径下比较",
        "forbidden_wording": "在所有数据上必然更优", "number_evidence": [],
        "epistemic_contract": make_epistemic_contract(
            evidence_mode="EMPIRICAL", claim_kind="COMPARISON",
            validation_status=bounded_validation_status("EMPIRICAL", source_contract["validation_status"]),
            required_qualifiers=["当前实验口径"],
        ),
    })
    numeric_roots = {} if is_not_run else {
        key: question[key]
        for key in (
            "metrics",
            "key_results",
            "baseline_comparison",
            "objective_value",
            "relative_gap",
            "rank_stability",
            "effect_sizes",
            "model_metrics",
            "primary_results",
        )
        if key in question
    }
    for path, value in list(_finite_numbers(numeric_roots))[:12]:
        display = _display(value)
        numeric_qualifier = "当前数据、模型和验证口径"
        numeric_qualifiers = list(
            dict.fromkeys([numeric_qualifier, *source_contract["required_qualifiers"]])
        )
        numeric_scope_text = "，".join(numeric_qualifiers)
        numeric_kind = (
            "PREDICTION"
            if source_contract["claim_kind"] == "PREDICTION"
            else "OBSERVATION"
        )
        claims.append(
            {
                "claim_id": f"{question_id}-C{len(claims) + 1:03d}",
                "question_id": question_id,
                "section": "results",
                "claim_text": (
                    f"{numeric_scope_text}，登记结果 {path} 为 {display}。"
                ),
                "claim_type": "numerical_result",
                "claim_strength": "measured",
                "source_experiment": experiment,
                "source_table": table,
                "source_figure": figure,
                "source_data": "outputs/results-manifest.json",
                "human_reasoning_entry": None,
                "citation_ids": [],
                "verification_status": "verified",
                "allowed_wording": "在当前数据、模型和验证口径下",
                "forbidden_wording": "现实中必然保持该数值",
                "number_evidence": [
                    {
                        "source_path": path,
                        "source_value": value,
                        "display_value": display,
                        "rounding_rule": "five_significant_digits",
                    }
                ],
                "epistemic_contract": make_epistemic_contract(
                    evidence_mode=source_contract["evidence_mode"],
                    claim_kind=numeric_kind,
                    validation_status=source_contract["validation_status"],
                    required_qualifiers=numeric_qualifiers,
                    assumptions=copy.deepcopy(source_contract["assumptions"]),
                    uncertainty_kind=source_contract["uncertainty"]["kind"],
                    uncertainty_phrases=copy.deepcopy(
                        source_contract["uncertainty"]["required_phrases"]
                    ),
                    sample_size=source_contract["uncertainty"]["sample_size"],
                    interval=copy.deepcopy(source_contract["uncertainty"]["interval"]),
                    optimality_status="UNKNOWN",
                    causal_status="NOT_APPLICABLE",
                    extrapolation_status=source_contract["extrapolation_status"],
                    target_status=source_contract["target_status"],
                ),
            }
        )
    source_prefix = str(source_contract["required_qualifiers"][0])
    source_estimate = (
        "，该结论是模型估计"
        if source_contract["uncertainty"]["kind"] != "NONE"
        else ""
    )
    conclusions = question.get("conclusions", [])
    if isinstance(conclusions, list):
        for item in conclusions:
            if not isinstance(item, dict) or not isinstance(item.get("text"), str):
                continue
            rendered = f"{source_prefix}{source_estimate}：{item['text']}"
            claims.append(
                {
                    "claim_id": f"{question_id}-C{len(claims) + 1:03d}",
                    "question_id": question_id,
                    "section": "conclusions",
                    "claim_text": rendered,
                    "claim_type": "fact",
                    "claim_strength": "registered",
                    "source_experiment": experiment,
                    "source_table": table,
                    "source_figure": figure,
                    "source_data": "outputs/results-manifest.json",
                    "human_reasoning_entry": None,
                    "citation_ids": [],
                    "verification_status": default_v_status,
                    "allowed_wording": "不得超过登记 Result 的认知上限",
                    "forbidden_wording": "不得删除范围或增强因果、最优性与证明强度",
                    "number_evidence": [],
                    "epistemic_contract": copy.deepcopy(source_contract),
                }
            )
    limitations = question.get("limitations", [])
    if isinstance(limitations, list):
        for text in limitations[:4]:
            if not isinstance(text, str) or not text.strip():
                continue
            claims.append(
                {
                    "claim_id": f"{question_id}-C{len(claims) + 1:03d}",
                    "question_id": question_id,
                    "section": "limitations",
                    "claim_text": text.strip(),
                    "claim_type": "limitation",
                    "claim_strength": "boundary",
                    "source_experiment": experiment,
                    "source_table": None,
                    "source_figure": None,
                    "source_data": "outputs/results-manifest.json",
                    "human_reasoning_entry": None,
                    "citation_ids": [],
                    "verification_status": "verified",
                    "allowed_wording": "明确限制当前结论的适用范围",
                    "forbidden_wording": "删除或弱化该限制",
                    "number_evidence": [],
                    "epistemic_contract": make_epistemic_contract(
                        evidence_mode="DERIVED",
                        claim_kind="LIMITATION",
                        validation_status="VALIDATED",
                        universal=False,
                    ),
                }
            )
    for candidate, artifact_path in insight_claim_candidates or []:
        insight_claim = _insight_ledger_claim(
            question_id,
            question,
            candidate,
            artifact_path=str(artifact_path),
        )
        if insight_claim is not None:
            claims.append(insight_claim)
    for entry in author_entries or []:
        response = str(entry.get("author_response", "")).strip()
        if not response:
            continue
        claims.append(
            {
                "claim_id": f"{question_id}-C{len(claims) + 1:03d}",
                "question_id": question_id,
                "section": str(entry.get("section", "author")),
                "claim_text": f"作者认为：{response}",
                "claim_type": "interpretation",
                "claim_strength": "author_judgment",
                "source_experiment": experiment,
                "source_table": None,
                "source_figure": None,
                "source_data": None,
                "human_reasoning_entry": str(entry.get("entry_id", "")),
                "citation_ids": [],
                "verification_status": "author_judgment",
                "allowed_wording": "作者认为/在作者解释下",
                "forbidden_wording": "实验已经证明",
                "number_evidence": [],
                "epistemic_contract": make_epistemic_contract(
                    evidence_mode="ASSUMED",
                    claim_kind="AUTHOR_JUDGMENT",
                    validation_status="UNVALIDATED",
                    required_qualifiers=["作者认为"],
                ),
            }
        )
    for claim in claims:
        if (
            is_not_run
            and claim.get("claim_type") != "limitation"
            and claim.get("verification_status") != "author_judgment"
        ):
            claim["verification_status"] = "unsupported"
            ec = claim.get("epistemic_contract")
            if isinstance(ec, dict):
                ec["validation_status"] = "UNVALIDATED"
        section = str(claim.get("section", ""))
        gate_id = section if section in _HUMAN_GATE_ARTIFACTS else None
        claim["source_human_gate"] = gate_id
        if not claim.get("source_artifact"):
            claim["source_artifact"] = (
                _human_source_artifact(question_id, gate_id)
                if claim.get("human_reasoning_entry") and gate_id
                else claim.get("source_data") or claim.get("source_table") or claim.get("source_figure")
            )
        claim["numeric_values"] = list(claim.get("number_evidence", []))
        claim["limitation"] = (
            claim["claim_text"] if claim.get("claim_type") == "limitation" else None
        )
        epistemic_contract = claim.get("epistemic_contract")
        if (
            isinstance(epistemic_contract, dict)
            and epistemic_contract.get("claim_kind") == "FEASIBILITY"
        ):
            registered_ids = question.get("hard_constraint_ids")
            claim["hard_constraint_ids"] = (
                list(registered_ids) if isinstance(registered_ids, list) else []
            )
    return {"schema_version": 1, "question_id": question_id, "claims": claims}


def claim_epistemic_readiness(
    ledger: dict[str, Any], *, semantic_gate_enabled: bool,
    question: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Require the new Claim contract only for managed paper consumption."""

    readiness = epistemic_ledger_readiness(
        ledger,
        require_contract=semantic_gate_enabled,
    )
    if not semantic_gate_enabled:
        return readiness
    if question is None:
        source_claims = [
            claim for claim in ledger.get("claims", [])
            if isinstance(claim, dict)
            and isinstance(claim.get("epistemic_contract"), dict)
            and claim["epistemic_contract"].get("claim_kind")
            not in {"AUTHOR_JUDGMENT", "LIMITATION"}
        ]
        if not source_claims:
            return readiness
        finding = {
            "claim_id": None,
            "codes": ["SOURCE_RESULT_CONTEXT_REQUIRED"],
        }
        combined = [*readiness["findings"], finding]
        return {
            **readiness,
            "passed": False,
            "blocking_count": sum(len(item["codes"]) for item in combined),
            "findings": combined,
        }
    source_ceiling, _ = result_epistemic_contract(question)
    source_findings: list[dict[str, Any]] = []
    source_experiment = question.get("source_experiment")
    expected_evidence_strength = evidence_strength_for_validation(
        str(source_ceiling["validation_status"])
    )

    def source_value(path: str) -> Any:
        current: Any = question
        for part in path.split("."):
            if not isinstance(current, dict) or part not in current:
                return None
            current = current[part]
        return current

    for claim in ledger.get("claims", []):
        if not isinstance(claim, dict):
            continue
        contract = claim.get("epistemic_contract")
        if not isinstance(contract, dict):
            continue
        if contract.get("claim_kind") in {"AUTHOR_JUDGMENT", "LIMITATION"}:
            continue
        codes: list[str] = []
        if (
            not isinstance(source_experiment, str)
            or not source_experiment
            or claim.get("source_experiment") != source_experiment
        ):
            codes.append("SOURCE_EXPERIMENT_MISMATCH")
        if (
            claim.get("evidence_strength") is not None
            and claim.get("evidence_strength") != expected_evidence_strength
        ):
            codes.append("BOUND_EVIDENCE_STRENGTH_DIFFERS_FROM_SOURCE")
        if claim.get("section") in {"results", "conclusions"}:
            codes.extend(epistemic_contract_ceiling_findings(contract, source_ceiling))
        else:
            authority_codes = {
                "CAUSAL_AUTHORITY_EXCEEDS_SOURCE",
                "OPTIMALITY_AUTHORITY_EXCEEDS_SOURCE",
                "VALIDATION_AUTHORITY_EXCEEDS_SOURCE",
                "UNIVERSAL_SCOPE_EXCEEDS_SOURCE",
            }
            codes.extend(
                code
                for code in epistemic_contract_ceiling_findings(
                    contract, source_ceiling
                )
                if code in authority_codes
            )
        for number in claim.get("number_evidence", []):
            if not isinstance(number, dict):
                continue
            live = source_value(str(number.get("source_path", "")))
            stored = number.get("source_value")
            if (
                isinstance(live, bool)
                or not isinstance(live, (int, float))
                or isinstance(stored, bool)
                or not isinstance(stored, (int, float))
                or not math.isclose(float(live), float(stored), rel_tol=0.0, abs_tol=1e-12)
            ):
                codes.append("SOURCE_NUMERIC_EVIDENCE_MISMATCH")
        if codes:
            source_findings.append(
                {"claim_id": claim.get("claim_id"), "codes": list(dict.fromkeys(codes))}
            )
    source_prefix = str(source_ceiling["required_qualifiers"][0])
    estimate = (
        "，该结论是模型估计"
        if source_ceiling["uncertainty"]["kind"] != "NONE"
        else ""
    )
    expected_conclusions = [
        f"{source_prefix}{estimate}：{item['text']}"
        for item in question.get("conclusions", [])
        if isinstance(item, dict) and isinstance(item.get("text"), str)
    ]
    actual_conclusions = [
        str(claim.get("claim_text"))
        for claim in ledger.get("claims", [])
        if isinstance(claim, dict) and claim.get("section") == "conclusions"
    ]
    if expected_conclusions != actual_conclusions:
        source_findings.append(
            {"claim_id": None, "codes": ["SOURCE_CONCLUSION_BINDING_MISMATCH"]}
        )
    if not source_findings:
        return readiness
    combined = [*readiness["findings"], *source_findings]
    return {
        **readiness,
        "passed": False,
        "blocking_count": sum(len(item["codes"]) for item in combined),
        "findings": combined,
    }


def write_claim_ledger(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    author_entries: list[dict[str, Any]] | None = None,
    insight_claim_candidates: list[tuple[Any, str]] | None = None,
) -> tuple[Path, dict[str, Any]]:
    discovered = load_insight_claim_candidates(project, question_id)
    combined: list[tuple[Any, str]] = []
    seen: set[tuple[str, str]] = set()
    for candidate, artifact in list(insight_claim_candidates or []) + discovered:
        key = (str(getattr(candidate, "source_insight_id", "")), str(artifact))
        if key in seen:
            continue
        seen.add(key)
        combined.append((candidate, artifact))
    ledger = build_claim_ledger(
        question_id,
        question,
        author_entries,
        insight_claim_candidates=combined,
    )
    errors = validate_claim_ledger(ledger)
    if errors:
        raise ValueError("Invalid claim ledger: " + errors[0])
    path = project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
    atomic_write_object(path, ledger)
    # This writer always emits the new structured contract.  Persist the
    # opt-in independently of the ledger so deleting contract fields cannot
    # silently turn a newly generated project into legacy mode.
    enable_claim_semantics_gate(project)
    return path, ledger


def read_claim_ledger(project: Path, question_id: str) -> dict[str, Any]:
    return load_json_object(project / "paper" / "strategy" / f"{question_id}-claim-ledger.json")
