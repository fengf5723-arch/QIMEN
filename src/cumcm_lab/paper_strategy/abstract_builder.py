"""Evidence-dense technical, author, and refined abstracts."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..semantics import prose_upgrade_findings
from .claim_ledger import (
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    semantic_binding_readiness,
    validate_claim_ledger,
)
from .config import (
    atomic_write_text,
    load_manifest_question,
    semantic_binding_context,
    semantic_gate_enabled,
)
from .abstract_factsheet import compose_abstract, fact_sheet_from_ledger, check_abstract_against_fact_sheet




def _verified_claim_texts(
    ledger: dict[str, Any], *, allow_legacy_unbound: bool = False,
    managed_bindings_verified: bool = False,
    managed_claims_verified: bool = False,
) -> list[str]:
    return [
        str(item["claim_text"])
        for item in ledger.get("claims", [])
        if isinstance(item, dict)
        and item.get("verification_status") == "verified"
        and (
            managed_bindings_verified and item.get("binding_status") == "CURRENT"
            or managed_claims_verified and "binding_status" not in item
            or allow_legacy_unbound and "binding_status" not in item
        )
        and item.get("claim_type") in {"numerical_result", "comparison"}
    ]


def technical_abstract(
    question_id: str, question: dict[str, Any], ledger: dict[str, Any],
    *, allow_legacy_unbound: bool = False,
    _managed_bindings_verified: bool = False,
    _managed_claims_verified: bool = False,
    contribution_synthesis: dict[str, Any] | None = None,
    fact_sheet: dict[str, Any] | None = None,
) -> str:
    epistemic_managed = _managed_claims_verified
    epistemic = claim_epistemic_readiness(
        ledger,
        semantic_gate_enabled=epistemic_managed,
        question=question if epistemic_managed else None,
    )
    has_epistemic_contract = any(
        isinstance(item, dict) and "epistemic_contract" in item
        for item in ledger.get("claims", [])
    )
    if (
        (epistemic_managed or has_epistemic_contract)
        and validate_claim_ledger(ledger)
    ) or not epistemic["passed"]:
        raise ValueError("Claim epistemic contract is not consumable")
    if _managed_bindings_verified:
        bound_claims = [
            item for item in ledger.get("claims", [])
            if isinstance(item, dict) and item.get("binding_status") == "CURRENT"
        ]
        if not bound_claims:
            raise ValueError("Managed abstract requires CURRENT Claim bindings")
        first = bound_claims[0]
        self_integrity = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=first.get("semantic_contract_hash"),
            current_source_result_hash=first.get("source_result_hash"),
            current_evidence_hashes=first.get("evidence_hashes"),
        )
        if not self_integrity["passed"]:
            raise ValueError("Managed abstract Claim binding integrity failed")
    consumable = allow_legacy_unbound or _managed_bindings_verified or _managed_claims_verified
    current_ledger = ledger if consumable else {"claims": []}
    expected = fact_sheet_from_ledger(
        problem=str(question.get("problem") or ""), ledger=current_ledger, question=question,
        question_id=question_id, contribution_synthesis=contribution_synthesis)
    if fact_sheet is not None and fact_sheet != expected:
        raise ValueError("FACT_SHEET_SOURCE_MISMATCH")
    body = compose_abstract(expected, technical=True)
    if not body:
        body = "当前缺少可写入摘要的已确认主要答案；摘要选材待审。"
    return f"# {question_id} 技术摘要\n\n{body}\n"


def author_abstract(
    technical: str,
    author_conclusion: str | None,
    *,
    ledger: dict[str, Any] | None = None,
    managed: bool = False,
) -> str:
    if not author_conclusion:
        return technical + "\nAUTHOR_INPUT_REQUIRED：H6最终结论尚待作者确认。\n"
    rendered_author = f"作者认为：{author_conclusion}"
    if managed:
        if ledger is None:
            raise ValueError("Managed Author abstract requires a Claim Ledger")
        claims = [item for item in ledger.get("claims", []) if isinstance(item, dict)]
        h6_claims = [
            item
            for item in claims
            if item.get("section") == "H6"
            and item.get("verification_status") == "author_judgment"
            and isinstance(item.get("claim_text"), str)
            and str(item["claim_text"]).startswith("作者认为：")
            and (
                item.get("binding_status") == "CURRENT"
                or "binding_status" not in item
            )
        ]
        expected = " ".join(
            str(item["claim_text"]).removeprefix("作者认为：").strip()
            for item in h6_claims
        )
        if not h6_claims or " ".join(expected.split()) != " ".join(
            author_conclusion.split()
        ):
            raise ValueError(
                "Author conclusion is not the exact registered H6 Claim set"
            )
        rendered_author = " ".join(
            f"[{item['claim_id']}] {item['claim_text']}" for item in h6_claims
        )
        findings = prose_upgrade_findings(rendered_author, claims)
        if findings:
            raise ValueError(
                "Author conclusion exceeds Claim epistemic ceiling: "
                + ", ".join(findings)
            )
    return technical + f"\n作者判断（不升级为模型已验证事实）：{rendered_author}\n"


def _retire_refined(generated: Path, prefix: str, findings: list[str]) -> None:
    """Preserve the previous generation before invalidating its active paths."""
    import shutil
    import uuid
    from .config import atomic_write_object
    paths = [generated / f"{prefix}abstract-refined.md",
             generated / f"{prefix}abstract-refined-review.json"]
    present = [p for p in paths if p.exists()]
    if present:
        history = generated / "abstract-history" / uuid.uuid4().hex
        history.mkdir(parents=True)
        for path in present:
            shutil.copy2(path, history / path.name)
        # Copy all evidence first. A failed copy leaves the old generation intact.
        for path in present:
            path.unlink()
    atomic_write_object(paths[1], {"passed": False, "status": "REJECTED",
        "findings": findings, "issues": [{"code": x, "location": "abstract/refined"} for x in findings],
        "realizations": [], "active_artifact": None})


def _write_abstracts(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    ledger: dict[str, Any],
    author_conclusion: str | None = None,
    refined_text: str | None = None,
    *,
    per_question: bool = False,
    contribution_synthesis: dict[str, Any] | None = None,
) -> tuple[Path, Path | None, Path | None]:
    generated = project / "paper" / "generated"
    prefix = f"{question_id}-" if per_question else ""
    technical_path = generated / f"{prefix}abstract-technical.md"
    semantic_managed = semantic_gate_enabled(project)
    claim_managed = claim_semantics_gate_enabled(project, ledger)
    if semantic_managed or claim_managed:
        current_question = load_manifest_question(project, question_id)
        if current_question != question:
            raise ValueError("Abstract question differs from the current Result manifest")
        readiness = {"passed": True}
        if semantic_managed:
            context = semantic_binding_context(project, question_id, current_question)
            readiness = semantic_binding_readiness(
                ledger,
                semantic_gate_enabled=True,
                current_semantic_contract_hash=context["semantic_contract_hash"],
                current_source_result_hash=context["result_hash"],
                current_evidence_hashes=context["evidence_hashes"],
            )
        epistemic = claim_epistemic_readiness(
            ledger,
            semantic_gate_enabled=claim_managed,
            question=current_question,
        )
        if (
            validate_claim_ledger(ledger)
            or not readiness["passed"]
            or not epistemic["passed"]
        ):
            raise ValueError("Managed Claim Ledger is not currently consumable")
    technical = technical_abstract(
        question_id,
        question,
        ledger,
        allow_legacy_unbound=not claim_managed,
        _managed_bindings_verified=semantic_managed,
        _managed_claims_verified=claim_managed,
        contribution_synthesis=contribution_synthesis,
    )
    from .config import atomic_write_object
    sheet = fact_sheet_from_ledger(problem=str(question.get("problem") or ""), ledger=ledger,
        question=question, question_id=question_id, contribution_synthesis=contribution_synthesis)
    review = check_abstract_against_fact_sheet(technical.split("\n\n", 1)[1].strip(), sheet, ledger=ledger,
        question=question, question_id=question_id, contribution_synthesis=contribution_synthesis)
    atomic_write_object(generated / f"{prefix}abstract-fact-sheet.json", sheet)
    atomic_write_object(generated / f"{prefix}abstract-selection.json", sheet["selection"])
    atomic_write_object(generated / f"{prefix}abstract-review.json", review)
    if not review["passed"]:
        atomic_write_text(technical_path, "摘要未生成：保真检查失败，详见 abstract-review.json。")
        raise ValueError("ABSTRACT_TECHNICAL_REJECTED:" + ",".join(review["findings"]))
    atomic_write_text(technical_path, technical)
    author_path: Path | None = None
    refined_path: Path | None = None
    if author_conclusion:
        author_path = generated / f"{prefix}abstract-author.md"
        author = author_abstract(
            technical,
            author_conclusion,
            ledger=ledger,
            managed=claim_managed,
        )
        atomic_write_text(author_path, author)
        if refined_text is not None:
            if claim_managed:
                claims = [
                    item for item in ledger.get("claims", []) if isinstance(item, dict)
                ]
                findings = prose_upgrade_findings(refined_text, claims)
                if findings:
                    _retire_refined(generated, prefix, findings)
                    raise ValueError(
                        "Refined abstract exceeds Claim epistemic ceiling: "
                        + ", ".join(findings)
                    )
            refined_review = check_abstract_against_fact_sheet(refined_text, sheet, ledger=ledger,
                question=question, question_id=question_id, contribution_synthesis=contribution_synthesis)
            if not refined_review["passed"]:
                _retire_refined(generated, prefix, refined_review["findings"])
                atomic_write_object(generated / f"{prefix}abstract-refined-review.json", {**refined_review, "status": "REJECTED", "active_artifact": None})
                raise ValueError("ABSTRACT_REFINED_REJECTED:" + ",".join(refined_review["findings"]))
            atomic_write_object(generated / f"{prefix}abstract-refined-review.json", refined_review)
            refined_path = generated / f"{prefix}abstract-refined.md"
            atomic_write_text(refined_path, refined_text)
    return technical_path, author_path, refined_path


def write_abstracts(project: Path, question_id: str, question: dict[str, Any],
                    ledger: dict[str, Any], author_conclusion: str | None = None,
                    refined_text: str | None = None, *, per_question: bool = False,
                    contribution_synthesis: dict[str, Any] | None = None):
    try:
        return _write_abstracts(project, question_id, question, ledger,
            author_conclusion, refined_text, per_question=per_question,
            contribution_synthesis=contribution_synthesis)
    except ValueError as exc:
        if refined_text is not None:
            generated = Path(project) / "paper/generated"
            prefix = f"{question_id}-" if per_question else ""
            # Earlier rejection gates must also invalidate a previous success.
            # Later fidelity rejection already persisted its detailed report.
            report = generated / f"{prefix}abstract-refined-review.json"
            import json
            try:
                rejected = report.exists() and json.loads(report.read_text(encoding="utf-8")).get("passed") is False
            except (ValueError, OSError):
                rejected = False
            if (generated / f"{prefix}abstract-refined.md").exists() or not rejected:
                _retire_refined(generated, prefix, [str(exc)])
        raise
