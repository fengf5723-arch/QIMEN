"""Five-layer result interpretation and critical reflection."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from ..semantics import (
    epistemic_contract_ceiling_findings,
    epistemic_realization_findings,
)
from .claim_ledger import (
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    result_epistemic_contract,
    semantic_binding_readiness,
    validate_claim_ledger,
)
from .config import (
    atomic_write_text,
    load_manifest_question,
    semantic_binding_context,
    semantic_gate_enabled,
)
from .model_choice import validation_items


def write_interpretation(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    author_interpretations: list[str],
    ledger: dict[str, Any] | None = None,
) -> tuple[Path, Path]:
    semantic_managed = semantic_gate_enabled(project)
    claim_managed = claim_semantics_gate_enabled(project, ledger)
    managed_conclusion_claims: list[dict[str, Any]] = []
    managed_comparison_claims: list[dict[str, Any]] = []
    managed_author_claims: list[dict[str, Any]] = []
    if semantic_managed or claim_managed:
        if ledger is None:
            raise ValueError("Managed Result interpretation requires a Claim Ledger")
        current_question = load_manifest_question(project, question_id)
        if current_question != question:
            raise ValueError("Result interpretation differs from the current Result")
        freshness = {"passed": True}
        if semantic_managed:
            context = semantic_binding_context(project, question_id, current_question)
            freshness = semantic_binding_readiness(
                ledger,
                semantic_gate_enabled=True,
                current_semantic_contract_hash=context["semantic_contract_hash"],
                current_source_result_hash=context["result_hash"],
                current_evidence_hashes=context["evidence_hashes"],
            )
        epistemic = claim_epistemic_readiness(
            ledger,
            semantic_gate_enabled=claim_managed,
            question=current_question if claim_managed else None,
        )
        if (
            validate_claim_ledger(ledger)
            or not freshness["passed"]
            or not epistemic["passed"]
        ):
            raise ValueError("Managed Result interpretation is not consumable")
        claims = [item for item in ledger.get("claims", []) if isinstance(item, dict)]
        if claim_managed:
            managed_conclusion_claims = [
                item for item in claims if item.get("section") == "conclusions"
            ]
            managed_comparison_claims = [
                item
                for item in claims
                if item.get("claim_type") == "comparison"
                and item.get("verification_status") == "verified"
            ]
            if not managed_comparison_claims:
                raise ValueError("Managed Result interpretation lacks a comparison Claim")
            managed_author_claims = [
                item
                for item in claims
                if item.get("section") == "H4"
                and item.get("verification_status") == "author_judgment"
                and isinstance(item.get("claim_text"), str)
                and str(item["claim_text"]).startswith("作者认为：")
            ]
            expected_author = [
                str(item["claim_text"])
                .removeprefix("作者认为：")
                .strip()
                for item in managed_author_claims
            ]
            if expected_author != [text.strip() for text in author_interpretations]:
                raise ValueError(
                    "Author interpretation is not the exact registered H4 Claim set"
                )
    conclusions: list[str] = []
    for conclusion_index, item in enumerate(question.get("conclusions", [])):
        if not isinstance(item, dict) or not isinstance(item.get("text"), str):
            continue
        if claim_managed:
            claim = managed_conclusion_claims[conclusion_index]
            conclusions.append(f"[{claim['claim_id']}] {claim['claim_text']}")
            continue
        text = str(item["text"])
        supplied = item.get("epistemic_contract")
        if supplied is not None:
            if not isinstance(supplied, Mapping):
                raise ValueError("Result conclusion epistemic_contract must be an object")
            contract = supplied
            rendered = text
            source_contract, _ = result_epistemic_contract(question)
            ceiling_findings = epistemic_contract_ceiling_findings(
                contract, source_contract
            )
            if ceiling_findings:
                raise ValueError(
                    "Result conclusion contract exceeds source evidence: "
                    + ", ".join(ceiling_findings)
                )
        else:
            contract, prefix = result_epistemic_contract(question)
            estimate = (
                "，该结论是模型估计"
                if contract["uncertainty"]["kind"] != "NONE"
                else ""
            )
            rendered = f"{prefix}{estimate}：{text}"
        findings = epistemic_realization_findings(contract, rendered)
        if findings:
            raise ValueError(
                "Result conclusion exceeds its epistemic contract: "
                + ", ".join(findings)
            )
        conclusions.append(rendered)
    limitations = [str(item) for item in question.get("limitations", []) if str(item).strip()]
    validation = validation_items(question)
    author_lines = (
        [
            f"- [{claim['claim_id']}] {claim['claim_text']}"
            for claim in managed_author_claims
        ]
        if claim_managed
        else [f"- 作者解释：{text}" for text in author_interpretations]
    )
    comparison_lines = (
        [
            f"- [{claim['claim_id']}] {claim['claim_text']}"
            for claim in managed_comparison_claims
        ]
        if claim_managed
        else ["- 主方法与结果清单登记的基线或候选在同一源实验口径下比较。"]
    )
    interpretation_path = (
        project / "paper" / "strategy" / f"{question_id}-result-interpretation.md"
    )
    lines = [
        f"# {question_id} 结果解释",
        "",
        "## 事实（evidence_supported）",
        "",
        *(f"- {text}" for text in conclusions),
        "",
        "## 比较（evidence_supported）",
        "",
        *comparison_lines,
        "",
        "## 机制（author_interpretation / domain_inference）",
        "",
        *author_lines,
        *([] if author_interpretations else ["- AUTHOR_INPUT_REQUIRED：机制解释尚待作者确认。"]),
        "",
        "## 稳定性（evidence_supported）",
        "",
        *(f"- 验证证据：`{path}`" for path in validation[:4]),
        "",
        "## 边界（evidence_supported）",
        "",
        *(f"- {text}" for text in limitations),
    ]
    atomic_write_text(interpretation_path, "\n".join(lines) + "\n")
    critical_path = project / "paper" / "strategy" / f"{question_id}-critical-reflection.md"
    critical = [
        f"# {question_id} 模型批判",
        "",
        "- 模型最可能错在哪里：见结果清单的限制与作者H4/H5回应。",
        "- 是否存在更简单解释：以登记基线作为最低对照。",
        "- 最强假设：必须回到题目、数据和H2记录核验。",
        "- 最敏感参数：只引用已登记的敏感性或稳定性证据。",
        "- 反例与未建模因素：不得在无材料时自动补写，由作者在拒绝日志中回应。",
        "- 换一批数据是否保持：当前验证范围之外不作保证。",
    ]
    atomic_write_text(critical_path, "\n".join(critical) + "\n")
    return interpretation_path, critical_path
