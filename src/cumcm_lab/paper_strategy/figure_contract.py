"""Traceable Figure Contract generation and validation."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path
from typing import Any

from ..figures.spec import load_figure_spec, sha256_file, write_figure_spec
from ..semantics import claim_epistemic_findings, epistemic_contract_hash
from ..visual_evidence.adapter import FigureSpecBinding, figure_plan_item_to_spec
from ..visual_evidence.plan import FigurePlanRequestItem, build_figure_plan
from ..workflows.evidence import canonical_json_hash
from .claim_ledger import (
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    semantic_binding_readiness,
    validate_claim_ledger,
)
from .claim_ledger_validation import audit_claim_promotion
from .config import (
    atomic_write_object,
    load_json_object,
    load_manifest_question,
    semantic_binding_context,
    semantic_gate_enabled,
)
from .contribution_synthesis import CONFIRMATION_PATH
from .insight_story import (
    build_primary_insight_story,
    discriminating_claim_ids,
    is_idea_specific_story,
)


REQUIRED_FIGURE_FIELDS = (
    "figure_id",
    "question_id",
    "core_message",
    "source_experiment",
    "source_table",
    "variables",
    "units",
    "statistics",
    "uncertainty",
    "comparison",
    "intended_section",
    "required_annotations",
    "forbidden_distortions",
)


def _figure_type_for_claim(claim: dict[str, Any]) -> tuple[str, str]:
    """Map a verified Claim to an existing taxonomy type; do not default to comparison."""

    claim_type = str(claim.get("claim_type") or "")
    text = str(claim.get("claim_text") or "")
    if any(token in text for token in ("历史", "SOC", "记忆", "充分状态")):
        return "comparison", "comparison"
    if any(token in text for token in ("阈值", "临界", "首次越界")):
        return "temporal_evolution", "trend"
    if any(token in text for token in ("敏感",)):
        return "sensitivity", "sensitivity"
    if any(token in text for token in ("稳定", "稳健")):
        return "robustness", "stability"
    if any(token in text for token in ("机制", "路径", "结构")):
        return "mechanism", "mechanism"
    if claim_type == "comparison":
        return "comparison", "comparison"
    if claim_type == "numerical_result":
        return "temporal_evolution", "trend"
    if claim_type == "model_property":
        return "mechanism", "mechanism"
    return "temporal_evolution", "trend"


def _primary_contribution_claim_ids(
    project: Path, question_id: str, ledger: dict[str, Any]
) -> list[str]:
    """Author-confirmed primary contributions outrank ledger file order."""

    synthesis_path = project / "paper" / "strategy" / "contribution-synthesis.json"
    confirmation_path = project / CONFIRMATION_PATH
    if not synthesis_path.is_file() or not confirmation_path.is_file():
        return []
    synthesis = load_json_object(synthesis_path)
    if synthesis.get("contribution_confirmation", {}).get("status") != "CONFIRMED":
        return []
    ordered: list[str] = []
    for item in synthesis.get("formal_contributions", []):
        if item.get("rank") != "primary" or item.get("question_id") != question_id:
            continue
        for link in item.get("evidence_links", []):
            if not isinstance(link, dict):
                continue
            claim = link.get("claim") if isinstance(link.get("claim"), dict) else {}
            claim_id = str(claim.get("claim_id") or link.get("claim_id") or "")
            if claim_id:
                ordered.append(claim_id)
    for item in synthesis.get("headline_quantitative_results", []):
        claim_id = str(item.get("claim_id") or "")
        if claim_id:
            ordered.append(claim_id)
    known = {
        str(item.get("claim_id"))
        for item in ledger.get("claims", [])
        if isinstance(item, dict)
    }
    return [claim_id for claim_id in dict.fromkeys(ordered) if claim_id in known]


def visual_finding_candidates(
    figure_plan: Any,
    *,
    validated_figure_ids: set[str] | frozenset[str] = frozenset(),
) -> list[dict[str, str]]:
    """Consume TOP_VISUAL_FINDINGS as advisory evidence, never as paper text."""

    findings = getattr(figure_plan, "top_visual_findings", ())
    candidates: list[dict[str, str]] = []
    for item in findings:
        figure_id = str(item.get("figure_id", ""))
        if not figure_id or figure_id not in validated_figure_ids:
            continue
        candidates.append(
            {
                "figure_id": figure_id,
                "finding": str(item.get("finding", "")),
                "paper_strategy_status": "ADVISORY_CANDIDATE",
                "consumer": "Paper Strategy",
            }
        )
    return candidates


def validate_figure_contract(contract: dict[str, Any], project: Path | None = None) -> list[str]:
    errors = [field for field in REQUIRED_FIGURE_FIELDS if field not in contract]
    if not str(contract.get("core_message", "")).strip():
        errors.append("core_message")
    if not str(contract.get("source_experiment", "")).strip():
        errors.append("source_experiment")
    source_table = contract.get("source_table")
    if not isinstance(source_table, str) or not source_table:
        errors.append("source_table")
    elif project is not None and not (project / source_table).is_file():
        errors.append("source_table_not_found")
    for field in ("variables", "required_annotations", "forbidden_distortions"):
        if not isinstance(contract.get(field), list) or not contract[field]:
            errors.append(field)
    if "claim_ledger_hash" in contract:
        digest = contract.get("claim_ledger_hash")
        if not isinstance(digest, str) or len(digest) != 64:
            errors.append("claim_ledger_hash")
        if not isinstance(contract.get("claim_ids"), list) or not contract["claim_ids"]:
            errors.append("claim_ids")
        epistemic = contract.get("epistemic_requirements")
        if not isinstance(epistemic, list) or not epistemic:
            errors.append("epistemic_requirements")
    intent = contract.get("figure_intent")
    if intent is not None:
        if not isinstance(intent, dict):
            errors.append("figure_intent")
        else:
            for field in (
                "question_answered",
                "reader_takeaway",
                "evidence_source",
                "figure_role",
                "importance",
            ):
                if not intent.get(field):
                    errors.append(f"figure_intent.{field}")
    return sorted(set(errors))


def build_figure_contract(
    question_id: str,
    question: dict[str, Any],
    ledger: dict[str, Any] | None = None,
    *,
    preferred_claim_ids: list[str] | None = None,
) -> dict[str, Any] | None:
    tables = [
        item.get("path")
        for item in question.get("tables", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    ]
    if not tables:
        for key in (
            "future_predictions_file",
            "decision_variables_file",
            "coefficient_table_file",
        ):
            if isinstance(question.get(key), str):
                tables.append(question[key])
                break
    if not tables:
        return None
    preferred = [str(item) for item in preferred_claim_ids or [] if str(item)]
    selected_claim: dict[str, Any] | None = None
    if ledger is not None and preferred:
        by_id = {
            str(item.get("claim_id")): item
            for item in ledger.get("claims", [])
            if isinstance(item, dict)
        }
        selected_claim = next((by_id[item] for item in preferred if item in by_id), None)
    figure_type, figure_role = (
        _figure_type_for_claim(selected_claim) if selected_claim else ("temporal_evolution", "trend")
    )
    contract = {
        "figure_id": f"FIG-{question_id}-EVIDENCE-01",
        "question_id": question_id,
        "core_message": "用源实验表格呈现已确认主贡献及其必要边界，不替代不确定性和限制说明。",
        "source_experiment": question["source_experiment"],
        "source_table": tables[0],
        "variables": ["registered_result", "registered_comparator"],
        "units": ["以源表登记为准"],
        "statistics": ["仅使用结果清单和源表登记统计量"],
        "uncertainty": "没有登记区间时不得生成误差带",
        "comparison": "仅在主贡献本身是对照结果时比较同口径对象",
        "intended_section": "results",
        "required_annotations": ["源实验编号", "单位", "数据范围"],
        "forbidden_distortions": ["截断坐标轴误导", "新增未登记数字", "隐藏不稳定性"],
        "figure_intent": {
            "question_answered": "已确认主贡献最需要读者看见的证据是什么？",
            "reader_takeaway": "只呈现结果清单支持的主贡献及其必要边界。",
            "evidence_source": [tables[0]],
            "figure_role": figure_role,
            "importance": "high",
        },
        "figure_value_status": "CANDIDATE_REQUIRES_CUMCM_FIGURE_PLANNER",
        "figure_type": figure_type,
    }
    if ledger is not None:
        claims = [
            item
            for item in ledger.get("claims", [])
            if isinstance(item, dict)
            and item.get("verification_status") == "verified"
            and (
                str(item.get("claim_id")) in set(preferred)
                or item.get("claim_type") in {"numerical_result", "comparison"}
            )
        ]
        if preferred:
            rank = {claim_id: index for index, claim_id in enumerate(preferred)}
            claims.sort(key=lambda item: rank.get(str(item.get("claim_id")), len(rank)))
        invalid = [item.get("claim_id") for item in claims if claim_epistemic_findings(item)]
        if invalid:
            raise ValueError(
                "Figure Contract received invalid epistemic Claim(s): "
                + ", ".join(str(item) for item in invalid)
            )
        if claims:
            contract.update(
                {
                    "claim_ids": [str(item["claim_id"]) for item in claims],
                    "claim_ledger_hash": canonical_json_hash(ledger),
                    "epistemic_requirements": [
                        {
                            "claim_id": str(item["claim_id"]),
                            "contract_hash": epistemic_contract_hash(
                                item["epistemic_contract"]
                            ),
                            "required_qualifiers": list(
                                item["epistemic_contract"]["required_qualifiers"]
                            ),
                        }
                        for item in claims
                        if isinstance(item.get("epistemic_contract"), dict)
                    ],
                }
            )
    return contract


def write_figure_contract(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    ledger: dict[str, Any] | None = None,
) -> Path | None:
    semantic_managed = semantic_gate_enabled(project)
    claim_managed = claim_semantics_gate_enabled(project, ledger)
    if claim_managed and ledger is None:
        raise ValueError("Managed Figure Contract requires a Claim Ledger")
    if semantic_managed or claim_managed:
        current_question = load_manifest_question(project, question_id)
        if current_question != question:
            raise ValueError("Figure Contract differs from the current Result")
        question = current_question
    if claim_managed:
        assert ledger is not None
        epistemic = claim_epistemic_readiness(
            ledger,
            semantic_gate_enabled=True,
            question=question,
        )
        if validate_claim_ledger(ledger) or not epistemic["passed"]:
            raise ValueError("Figure Contract Claim epistemics are not consumable")
        if not audit_claim_promotion(project, ledger)["passed"]:
            raise ValueError("Figure Contract Claim/Figure promotion is fail-closed")
    if ledger is not None and semantic_managed:
        current_question = question
        context = semantic_binding_context(project, question_id, current_question)
        freshness = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=context["semantic_contract_hash"],
            current_source_result_hash=context["result_hash"],
            current_evidence_hashes=context["evidence_hashes"],
        )
        if not freshness["passed"]:
            raise ValueError("Figure Contract Claim evidence is STALE")
    preferred = (
        _primary_contribution_claim_ids(project, question_id, ledger)
        if ledger is not None
        else []
    )
    contract = build_figure_contract(
        question_id, question, ledger, preferred_claim_ids=preferred
    )
    if contract is None:
        return None
    errors = validate_figure_contract(contract, project)
    if errors:
        raise ValueError("Invalid Figure Contract: " + ", ".join(errors))
    path = project / "paper" / "figures" / "contracts" / f"{contract['figure_id']}.yaml"
    atomic_write_object(path, contract)
    return path


def write_verified_claim_figure_spec(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    ledger: dict[str, Any],
    contract_path: Path | None,
) -> tuple[Path, Path | None, str]:
    """Plan at most one useful figure from canonical verified Claims.

    The decision artifact records table/text fallback without turning every
    verified Claim into a figure.  FigureSpec remains the executable authority.
    """

    decision_path = (
        project / "paper" / "figures" / "plans" / f"{question_id}-figure-decision.json"
    )
    preferred = _primary_contribution_claim_ids(project, question_id, ledger)
    synthesis_path = project / "paper" / "strategy" / "contribution-synthesis.json"
    synthesis = load_json_object(synthesis_path) if synthesis_path.is_file() else {}
    story = (
        build_primary_insight_story(project, synthesis, ledger)
        if synthesis
        else None
    )
    discriminating = discriminating_claim_ids(story)
    if is_idea_specific_story(story) and not discriminating:
        atomic_write_object(
            decision_path,
            {
                "question_id": question_id,
                "status": "NO_FIGURE",
                "reason": (
                    "The primary insight has no matching discriminating evidence; "
                    "an ordinary fitting or comparison Claim is not the key figure."
                ),
                "selected_claim_ids": [],
                "figure_spec": None,
            },
        )
        return decision_path, None, "NO_FIGURE"
    if discriminating:
        preferred = discriminating + [item for item in preferred if item not in discriminating]
    contract = build_figure_contract(
        question_id, question, ledger, preferred_claim_ids=preferred
    )
    if contract is None or contract_path is None:
        atomic_write_object(
            decision_path,
            {
                "question_id": question_id,
                "status": "TEXT_FALLBACK",
                "reason": "No registered source table is available for a FigureSpec.",
                "selected_claim_ids": [],
                "figure_spec": None,
            },
        )
        return decision_path, None, "TEXT_FALLBACK"

    claims_by_id = {
        str(item.get("claim_id")): item
        for item in ledger.get("claims", [])
        if isinstance(item, dict)
    }
    candidates = [
        claims_by_id[claim_id]
        for claim_id in contract.get("claim_ids", [])
        if claim_id in claims_by_id
        and claims_by_id[claim_id].get("verification_status") == "verified"
    ]
    if preferred:
        preferred_set = set(preferred)
        preferred_candidates = [item for item in candidates if str(item.get("claim_id")) in preferred_set]
        other_candidates = [item for item in candidates if str(item.get("claim_id")) not in preferred_set]
        candidates = preferred_candidates or other_candidates
        search_pool = preferred_candidates
    else:
        search_pool = candidates

    def _plan_for(claim: dict[str, Any]):
        figure_type, mathematical_object = _figure_type_for_claim(claim)
        draft = FigurePlanRequestItem(
            section=str(claim.get("section") or "results"),
            purpose=str(contract["figure_intent"]["question_answered"]),
            figure_type=figure_type,
            claim=str(claim["claim_text"]),
            mathematical_object=mathematical_object,
            required_data=(str(contract["source_table"]),),
            evidence_source=(str(contract["source_table"]),),
            importance="high",
            target_claim=str(claim["claim_id"]),
        )
        return build_figure_plan(problem_type="general", drafts=(draft,)).items[0]

    plan_items = []
    for claim in search_pool:
        item = _plan_for(claim)
        if not item.claim.weak:
            plan_items.append((claim, item))

    if preferred and not plan_items:
        atomic_write_object(
            decision_path,
            {
                "question_id": question_id,
                "status": "TABLE_FALLBACK",
                "reason": "Primary contribution is clearer as text or table than as a key figure.",
                "selected_claim_ids": list(preferred),
                "figure_spec": None,
            },
        )
        return decision_path, None, "TABLE_FALLBACK"

    if not plan_items:
        atomic_write_object(
            decision_path,
            {
                "question_id": question_id,
                "status": "TABLE_FALLBACK",
                "reason": "Verified Claims exist, but none passes the existing figure-value proxy.",
                "selected_claim_ids": [],
                "figure_spec": None,
            },
        )
        return decision_path, None, "TABLE_FALLBACK"

    claim, item = plan_items[0]
    item = replace(item, figure_id=str(contract["figure_id"]))
    source_path = project / str(contract["source_table"])
    source = {
        "source_id": "registered-source-table",
        "path": source_path.relative_to(project).as_posix(),
        "sha256": sha256_file(source_path),
        "evidence_type": "registered_result_table",
        "source_experiment": str(contract["source_experiment"]),
    }
    epistemic = claim.get("epistemic_contract")
    qualifiers = (
        tuple(str(value) for value in epistemic.get("required_qualifiers", []) if str(value))
        if isinstance(epistemic, dict)
        else ()
    )
    binding = FigureSpecBinding(
        question_id=question_id,
        source_evidence=(source,),
        claim_ids=(str(claim["claim_id"]),),
        claim_ledger=ledger,
        allowed_claims=(str(claim["claim_text"]),),
        required_qualifiers=qualifiers or ("保持 Claim Ledger 登记范围。",),
        forbidden_claims=(str(claim.get("forbidden_wording") or "不得升级证据强度。"),),
        x_axis="registered comparator",
        y_axis="registered result",
        uncertainty=str(contract["uncertainty"]),
        annotations=tuple(str(value) for value in contract["required_annotations"]),
        caption_methods="数据来自哈希锁定的登记源表与 Claim Ledger。",
        caption_limitations=str(claim.get("limitation") or contract["uncertainty"]),
    )
    spec = figure_plan_item_to_spec(item, binding, project=project)
    spec_path = project / "paper" / "figures" / "specs" / f"{item.figure_id}.json"
    frozen = False
    if spec_path.is_file():
        existing = load_figure_spec(spec_path)
        if existing != spec:
            spec = existing
            frozen = True
    else:
        write_figure_spec(spec_path, spec)
    if isinstance(spec, dict) and spec.get("claim_ids"):
        selected_ids = [str(item) for item in spec["claim_ids"]]
    else:
        selected_ids = [str(claim["claim_id"])]
    atomic_write_object(
        decision_path,
        {
            "question_id": question_id,
            "status": "FIGURE_SPEC_PLANNED",
            "reason": (
                "Frozen FigureSpec preserved; contribution priority does not overwrite it."
                if frozen
                else item.selection_rationale or item.purpose
            ),
            "selected_claim_ids": selected_ids,
            "omitted_candidate_claim_ids": [
                str(value["claim_id"])
                for value in candidates
                if str(value["claim_id"]) not in selected_ids
            ],
            "figure_spec": spec_path.relative_to(project).as_posix(),
            "frozen": frozen,
        },
    )
    return decision_path, spec_path, "FIGURE_SPEC_PLANNED"
