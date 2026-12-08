"""End-to-end evidence-gated paper-quality pipeline."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any, Iterable

from ..semantics import bind_claim_ledger
from .abstract_builder import write_abstracts
from .ai_use_compliance import generate_ai_use_delivery
from .claim_ledger import (
    claim_binding_evidence,
    claim_epistemic_readiness,
    claim_semantics_gate_enabled,
    ledger_counts,
    semantic_binding_readiness,
    validate_claim_ledger,
    write_claim_ledger,
)
from .claim_ledger_validation import audit_claim_promotion
from .config import (
    PAPER_MODES,
    atomic_write_object,
    atomic_write_text,
    ensure_project_scaffold,
    load_json_object,
    load_manifest_question,
    paper_mode,
    project_state,
    record_ai_assistance,
    semantic_binding_context,
    semantic_gate_enabled,
    strategy_config_path,
    synthetic_test_allowed,
)
from .contribution_synthesis import (
    paper_contribution_sections,
    write_contribution_synthesis,
)
from .figure_contract import write_figure_contract, write_verified_claim_figure_spec
from .generation_reuse import (
    paper_input_fingerprint,
    store_input_fingerprint,
    try_reuse_enhance,
    try_reuse_prepare,
    write_author_evidence_index,
)
from .human_reasoning import (
    assess_all_gates,
    confirmed_h4_responses,
    confirmed_responses,
    prepare_human_prompts,
)
from .innovation import write_innovation_evidence
from .interpretation import write_interpretation
from .language_lint import lint_language_files
from .model_choice import (
    baseline_method,
    result_type,
    validation_items,
    write_model_choice,
)
from .nature_revision import import_nature_revision
from .nature_adapter import create_handoff, write_discovery
from .number_lint import lint_files
from .types import PaperStrategySummary
from .validation import paper_gate_report


def _responses(project: Path, question_id: str, gate_id: str) -> list[str]:
    allow_synthetic = synthetic_test_allowed(project)
    if gate_id == "H4":
        entries = confirmed_h4_responses(
            project, question_id, allow_synthetic=allow_synthetic
        )
        return [entry.author_response.strip() for entry in entries]
    return [
        entry.author_response.strip()
        for entry in confirmed_responses(
            project, question_id, allow_synthetic=allow_synthetic
        )
        if entry.section == gate_id
    ]


def _problem_analysis(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    h1: list[str],
) -> Path:
    path = project / "paper" / "strategy" / f"{question_id}-problem-analysis.md"
    lines = [
        f"# {question_id} 问题分析增强",
        "",
        f"- 核心矛盾：{h1[0] if h1 else 'AUTHOR_INPUT_REQUIRED'}",
        f"- 直接任务：完成已登记的 {result_type(question)} 任务并交付可复核结果。",
        "- 隐含任务：保证基线、验证、现实解释和结论边界彼此一致。",
        f"- 小问输出：由源实验 `{question['source_experiment']}` 的结果清单定义。",
        "- 小问依赖：只消费已验证结果，不反向修改模型或数据。",
        f"- 现实约束：{h1[2] if len(h1) > 2 else 'AUTHOR_INPUT_REQUIRED'}",
        "- 数据限制：以结果清单的 limitations 和源实验审计为准。",
        "- 识别难点：区分题目直接要求、隐含决策与作者判断。",
        "- 建模难点：让模型结构、现实约束和可验证证据匹配。",
        "- 验证难点：避免把局部实验或样本内结果外推为普遍事实。",
        f"- 最简单基线：`{baseline_method(question)}`。",
        "- 主要失败风险：数字失溯、模型堆砌、创新无对照、解释越界或删除限制。",
    ]
    atomic_write_text(path, "\n".join(lines) + "\n")
    rejection = project / "human" / "rejection-log" / f"{question_id}.yaml"
    if not rejection.exists():
        atomic_write_object(
            rejection,
            {
                "question_id": question_id,
                "allowed_responses": ["accept", "partially_accept", "reject_with_reason"],
                "entries": [],
            },
        )
    return path


def _technical_draft(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    ledger: dict[str, Any],
    strategy_paths: Iterable[Path],
    contribution_synthesis: dict[str, Any] | None = None,
) -> Path:
    managed_semantic = semantic_gate_enabled(project)
    managed_claims = claim_semantics_gate_enabled(project, ledger)
    epistemic = claim_epistemic_readiness(
        ledger,
        semantic_gate_enabled=managed_claims,
        question=question if managed_claims else None,
    )
    if validate_claim_ledger(ledger) or not epistemic["passed"]:
        raise ValueError("Technical paper contains a non-consumable epistemic Claim")
    if not audit_claim_promotion(project, ledger)["passed"]:
        raise ValueError("Technical paper Claim/Figure promotion is fail-closed")
    if managed_semantic:
        current_question = load_manifest_question(project, question_id)
        if current_question != question:
            raise ValueError("Technical paper question differs from current Result")
        context = semantic_binding_context(project, question_id, current_question)
        freshness = semantic_binding_readiness(
            ledger,
            semantic_gate_enabled=True,
            current_semantic_contract_hash=context["semantic_contract_hash"],
            current_source_result_hash=context["result_hash"],
            current_evidence_hashes=context["evidence_hashes"],
        )
        if not freshness["passed"]:
            raise ValueError("Technical paper Claim evidence is STALE")
    path = project / "paper" / "drafts" / f"{question_id}-technical.md"
    verified = [
        item
        for item in ledger.get("claims", [])
        if isinstance(item, dict) and item.get("verification_status") == "verified"
    ]
    result_claims = [
        item for item in verified if item.get("claim_type") == "numerical_result"
    ]
    method_claims = [
        item for item in verified if item.get("claim_type") == "model_property"
    ]
    comparison_claims = [
        item for item in verified if item.get("claim_type") == "comparison"
    ]
    limitations = [item for item in verified if item.get("claim_type") == "limitation"]
    contribution_sections = (
        paper_contribution_sections(contribution_synthesis, question_id)
        if contribution_synthesis
        else {"introduction": [], "body": [], "conclusion": []}
    )
    lines = [
        f"# {question_id} Technical 技术稿",
        "",
        "## 引言：核心思想与问题递进",
        "",
        *contribution_sections["introduction"],
        "",
        "## 任务与方法",
        "",
        f"<!-- source_experiment: {question['source_experiment']} -->",
        *(f"[{item['claim_id']}] {item['claim_text']}\n" for item in method_claims),
        *(f"[{item['claim_id']}] {item['claim_text']}\n" for item in comparison_claims),
        "",
        "## 结果",
        "",
        *(f"[{item['claim_id']}] {item['claim_text']}\n" for item in result_claims),
        "",
        "## 验证",
        "",
        *(f"<!-- validation evidence: {item} -->" for item in validation_items(question)[:5]),
        "",
        "## 统一的方法贡献",
        "",
        *contribution_sections["body"],
        "",
        "## 结论：统一贡献回收",
        "",
        *contribution_sections["conclusion"],
        "",
        "## 局限",
        "",
        *(f"[{item['claim_id']}] {item['claim_text']}\n" for item in limitations),
    ]
    _ = strategy_paths
    atomic_write_text(path, "\n".join(lines) + "\n")
    return path


def _render_author_draft(
    project: Path,
    question_id: str,
    technical: Path,
    responses: list[dict[str, Any]],
) -> str:
    """Author draft is the competition paper; H-gate transcripts stay in the evidence index."""

    write_author_evidence_index(project, question_id, responses)
    content = technical.read_text(encoding="utf-8").rstrip() + "\n"
    ledger_path = project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
    ledger = load_json_object(ledger_path) if ledger_path.is_file() else {}
    # Only already registered, confirmed model-choice/interpretation judgments
    # enter Author. Raw H1 transcripts and gate records remain in the index.
    confirmed_ids = {r.get("entry_id") for r in responses if r.get("confirmed")}
    judgments = [c for c in ledger.get("claims", [])
                 if c.get("verification_status") == "author_judgment"
                 and c.get("section") in {"H3", "H4"}
                 and c.get("human_reasoning_entry") in confirmed_ids]
    if judgments:
        paragraphs = "\n\n".join(f"[{c['claim_id']}] {c['claim_text']}" for c in judgments)
        marker = "## 结果"
        content = content.replace(marker, "## 模型选择与解释\n\n" + paragraphs + "\n\n" + marker, 1)
    return content


def _write_technical_to_author_diff(
    project: Path, question_id: str, technical: Path, content: str
) -> Path:
    diff_path = project / "paper" / "drafts" / f"{question_id}-technical-to-author.diff"
    diff = "".join(
        difflib.unified_diff(
            technical.read_text(encoding="utf-8").splitlines(keepends=True),
            content.splitlines(keepends=True),
            fromfile="technical",
            tofile="author",
        )
    )
    atomic_write_text(diff_path, diff)
    return diff_path


def _author_draft(
    project: Path,
    question_id: str,
    technical: Path,
    responses: list[dict[str, Any]],
) -> tuple[Path, Path]:
    path = project / "paper" / "drafts" / f"{question_id}-author.md"
    content = _render_author_draft(project, question_id, technical, responses)
    if path.exists() and path.read_text(encoding="utf-8") != content:
        raise FileExistsError(
            f"Refusing to overwrite an existing Author draft: {path}"
        )
    if not path.exists():
        atomic_write_text(path, content)
    return path, _write_technical_to_author_diff(project, question_id, technical, content)


def repair_legacy_author_transcript(
    *, project: Path, question_id: str
) -> tuple[Path, Path]:
    """Migrate only the known legacy raw-transcript Author layout to source references."""

    project = project.resolve()
    technical = project / "paper" / "drafts" / f"{question_id}-technical.md"
    path = project / "paper" / "drafts" / f"{question_id}-author.md"
    if not technical.is_file() or not path.is_file():
        raise FileNotFoundError("Legacy Author repair requires existing technical and Author drafts.")
    existing = path.read_text(encoding="utf-8")
    marker = '## 作者判断与解释'
    if marker not in existing:
        raise ValueError("Refusing to rewrite a non-legacy Author draft.")
    responses = [
        item.to_dict()
        for item in confirmed_responses(
            project,
            question_id,
            allow_synthetic=synthetic_test_allowed(project),
        )
    ]
    content = _render_author_draft(project, question_id, technical, responses)
    atomic_write_text(path, content)
    return path, _write_technical_to_author_diff(project, question_id, technical, content)


def prepare_paper(
    *, project: Path, question_id: str, mode: str
) -> PaperStrategySummary:
    project = project.resolve()
    if mode not in PAPER_MODES:
        raise ValueError(f"Unsupported paper mode: {mode}")
    ensure_project_scaffold(project)
    question = load_manifest_question(project, question_id)
    prepare_human_prompts(project, question_id)
    reused = try_reuse_prepare(project, question_id, question, mode)
    if reused is not None:
        return reused
    atomic_write_object(
        strategy_config_path(project, question_id),
        {
            "schema_version": 1,
            "task": {"type": "paper_quality", "question_id": question_id},
            "mode": mode,
            "source_experiment": question["source_experiment"],
        },
    )
    discovery_path, _ = write_discovery(project)
    h1 = _responses(project, question_id, "H1")
    h3 = _responses(project, question_id, "H3")
    h4 = _responses(project, question_id, "H4")
    problem_path = _problem_analysis(project, question_id, question, h1)
    model_table, model_paper = write_model_choice(
        project, question_id, question, " ".join(h3) or None
    )
    innovation_paper, innovation_table, innovation_metrics = write_innovation_evidence(
        project, question_id
    )
    entries = [
        item.to_dict()
        for item in confirmed_responses(
            project,
            question_id,
            allow_synthetic=synthetic_test_allowed(project),
        )
    ]
    ledger_path, ledger = write_claim_ledger(project, question_id, question, entries)
    if semantic_gate_enabled(project):
        binding = semantic_binding_context(project, question_id, question)
        ledger = bind_claim_ledger(
            ledger,
            semantic_contract_hash=binding["semantic_contract_hash"],
            source_result_hash=binding["result_hash"],
            evidence_hashes=binding["evidence_hashes"],
            evidence=claim_binding_evidence(
                question, semantic_context_verified=True
            ),
        )
        atomic_write_object(ledger_path, ledger)
    interpretation_path, critical_path = write_interpretation(
        project, question_id, question, h4, ledger
    )
    contribution_json, contribution_md, contribution_synthesis = write_contribution_synthesis(
        project, question_id, ledger
    )
    figure_path = write_figure_contract(project, question_id, question, ledger)
    figure_decision, figure_spec, figure_planning_status = write_verified_claim_figure_spec(
        project, question_id, question, ledger, figure_path
    )
    technical = _technical_draft(
        project,
        question_id,
        question,
        ledger,
        (problem_path, model_paper, innovation_paper, interpretation_path, critical_path),
        contribution_synthesis,
    )
    abstract_technical, _, _ = write_abstracts(
        project,
        question_id,
        question,
        ledger,
        per_question=(project / "state" / "project-status.json").is_file(),
        contribution_synthesis=contribution_synthesis,
    )
    nature_status = project / "analysis" / f"{question_id}-nature-status.json"
    if not nature_status.exists():
        atomic_write_object(
            nature_status,
            {
                "schema_version": 1,
                "question_id": question_id,
                "status": "not_invoked",
                "audit_passed": None,
            },
        )
    number_path, number_report = lint_files(
        project, question_id, ledger, (technical, abstract_technical)
    )
    language_path, language_report = lint_language_files(
        project, question_id, (technical, abstract_technical)
    )
    gate_report = paper_gate_report(
        project=project,
        question_id=question_id,
        question=question,
        ledger=ledger,
        number_report=number_report,
    )
    outputs = (
        problem_path,
        model_table,
        model_paper,
        innovation_paper,
        innovation_table,
        ledger_path,
        contribution_json,
        contribution_md,
        interpretation_path,
        critical_path,
        technical,
        abstract_technical,
        discovery_path,
        number_path,
        language_path,
        nature_status,
        project / "analysis" / f"{question_id}-paper-gates.json",
        *((figure_path,) if figure_path else ()),
        figure_decision,
        *((figure_spec,) if figure_spec else ()),
    )
    metrics = {
        **ledger_counts(ledger),
        **innovation_metrics,
        "untraced_number_count": number_report["untraced_number_count"],
        "language_finding_count": language_report["finding_count"],
        "figure_planning_status": figure_planning_status,
        "reused_prepare": False,
    }
    store_input_fingerprint(
        project,
        question_id,
        paper_input_fingerprint(project, question_id, question, mode),
        outputs=outputs,
        metrics=metrics,
        action="prepare",
    )
    return PaperStrategySummary(
        action="prepare",
        question_id=question_id,
        status="prepared" if gate_report["passed"] else "author_input_required",
        project_state=project_state(project),
        outputs=tuple(outputs),
        warnings=tuple(
            f"AUTHOR_INPUT_REQUIRED:{gate}"
            for gate in gate_report["missing_required_human_gates"]
        ),
        metrics=metrics,
    )


def enhance_paper(
    *, project: Path, question_id: str, defer_refined: bool = False,
) -> PaperStrategySummary:
    project = project.resolve()
    mode = paper_mode(project, question_id)
    question = load_manifest_question(project, question_id)
    reused = try_reuse_enhance(
        project, question_id, question, mode, defer_refined=defer_refined
    )
    if reused is not None:
        return reused
    prepared = prepare_paper(
        project=project, question_id=question_id, mode=mode
    )
    question = load_manifest_question(project, question_id)
    gates = assess_all_gates(
        project,
        question_id,
        allow_synthetic=synthetic_test_allowed(project),
    )
    missing = [gate for gate in ("H1", "H3", "H4", "H5", "H6") if not gates[gate].completed]
    if missing:
        return PaperStrategySummary(
            action="enhance",
            question_id=question_id,
            status="author_input_required",
            project_state=project_state(project),
            outputs=prepared.outputs,
            warnings=tuple(f"AUTHOR_INPUT_REQUIRED:{gate}" for gate in missing),
            metrics=prepared.metrics,
        )
    entries = [
        item.to_dict()
        for item in confirmed_responses(
            project,
            question_id,
            allow_synthetic=synthetic_test_allowed(project),
        )
    ]
    ledger_path, ledger = write_claim_ledger(project, question_id, question, entries)
    if semantic_gate_enabled(project):
        binding = semantic_binding_context(project, question_id, question)
        ledger = bind_claim_ledger(
            ledger,
            semantic_contract_hash=binding["semantic_contract_hash"],
            source_result_hash=binding["result_hash"],
            evidence_hashes=binding["evidence_hashes"],
            evidence=claim_binding_evidence(
                question, semantic_context_verified=True
            ),
        )
        atomic_write_object(ledger_path, ledger)
    _, _, contribution_synthesis = write_contribution_synthesis(
        project, question_id, ledger
    )
    technical = project / "paper" / "drafts" / f"{question_id}-technical.md"
    author, diff_path = _author_draft(project, question_id, technical, entries)
    h6 = " ".join(_responses(project, question_id, "H6"))
    isolated_abstracts = (project / "state" / "project-status.json").is_file()
    abstract_technical, abstract_author, _ = write_abstracts(
        project,
        question_id,
        question,
        ledger,
        author_conclusion=h6,
        per_question=isolated_abstracts,
        contribution_synthesis=contribution_synthesis,
    )
    nature_status = load_json_object(
        project / "analysis" / f"{question_id}-nature-status.json"
    )
    refined = project / "paper" / "drafts" / f"{question_id}-refined.md"
    if (
        not defer_refined
        and nature_status.get("status") in {"not_invoked", "NATURE_SKILL_UNAVAILABLE"}
    ):
        if not refined.exists():
            atomic_write_text(refined, author.read_text(encoding="utf-8"))
        author_refined_diff = (
            project / "paper" / "drafts" / f"{question_id}-author-to-refined.diff"
        )
        if not author_refined_diff.exists():
            atomic_write_text(author_refined_diff, "")
    final_paths = [technical, author]
    if refined.is_file():
        final_paths.append(refined)
        abstract_refined = project / "paper" / "generated" / (
            f"{question_id}-abstract-refined.md"
            if isolated_abstracts
            else "abstract-refined.md"
        )
        if abstract_author is not None:
            atomic_write_text(abstract_refined, abstract_author.read_text(encoding="utf-8"))
            final_paths.append(abstract_refined)
    ai_outputs, ai_use_status = generate_ai_use_delivery(
        project=project,
        ledger=ledger,
        output_dir=project / "paper" / "delivery",
        paper_path=refined if refined.is_file() else None,
        create_confirmation_template=True,
    )
    number_path, number_report = lint_files(
        project,
        question_id,
        ledger,
        [*final_paths, abstract_technical, *( (abstract_author,) if abstract_author else ())],
    )
    language_path, language_report = lint_language_files(
        project, question_id, final_paths
    )
    gate_report = paper_gate_report(
        project=project,
        question_id=question_id,
        question=question,
        ledger=ledger,
        number_report=number_report,
    )
    enhance_outputs = tuple(
        dict.fromkeys(
            [*prepared.outputs, ledger_path, author, diff_path, number_path, language_path, *final_paths, *ai_outputs]
        )
    )
    store_input_fingerprint(
        project,
        question_id,
        paper_input_fingerprint(project, question_id, question, mode),
        outputs=enhance_outputs,
        metrics={
            **prepared.metrics,
            "untraced_number_count": number_report["untraced_number_count"],
            "language_finding_count": language_report["finding_count"],
            "ai_use_status": ai_use_status,
            "reused_enhance": False,
        },
        action="enhance",
    )
    return PaperStrategySummary(
        action="enhance",
        question_id=question_id,
        status="enhanced" if gate_report["passed"] else "blocked",
        project_state=project_state(project),
        outputs=enhance_outputs,
        warnings=tuple(
            f"AUTHOR_INPUT_REQUIRED:{gate}"
            for gate in gate_report["missing_required_human_gates"]
        ) + (("AI_USE_CONFIRMATION_REQUIRED",) if ai_use_status != "HUMAN_CONFIRMED" else ()),
        metrics={
            **prepared.metrics,
            "untraced_number_count": number_report["untraced_number_count"],
            "language_finding_count": language_report["finding_count"],
            "ai_use_status": ai_use_status,
            "reused_enhance": False,
        },
    )


def prepare_nature_handoff(
    *, project: Path, question_id: str, skill_name: str
) -> PaperStrategySummary:
    # Fail closed with a stable code instead of a bare FileNotFoundError from
    # deep inside the enhancement step.
    manifest = project / "outputs" / "results-manifest.json"
    if not manifest.is_file():
        raise ValueError(
            "NATURE_HANDOFF_REQUIRES_RESULTS_MANIFEST: " + manifest.as_posix()
        )
    enhance_paper(project=project, question_id=question_id)
    author = project / "paper" / "drafts" / f"{question_id}-author.md"
    if not author.is_file():
        raise ValueError("Nature handoff requires an Author draft; complete H gates first.")
    ledger = load_json_object(
        project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
    )
    entries = [
        item.to_dict()
        for item in confirmed_responses(
            project,
            question_id,
            allow_synthetic=synthetic_test_allowed(project),
        )
    ]
    contracts = sorted((project / "paper" / "figures" / "contracts").glob("*.yaml"))
    handoff_id, directory, request = create_handoff(
        project=project,
        question_id=question_id,
        skill_name=skill_name,
        author_draft=author,
        ledger=ledger,
        human_entries=entries,
        figure_contracts=contracts,
    )
    record_ai_assistance(
        project,
        {
            "tool": skill_name,
            "stage": "Nature handoff",
            "purpose": "Prepare a locked style/structure handoff package.",
            "raw_output": "No Nature output was invoked by this command.",
            "adopted_content": "None; awaiting an audited returned file.",
            "human_changes": "Not recorded by the handoff command.",
            "human_confirmation": "Not claimed.",
        },
    )
    warnings = (
        ("NATURE_SKILL_UNAVAILABLE",) if request.get("warning") else ()
    )
    return PaperStrategySummary(
        action="nature-handoff",
        question_id=question_id,
        status="handoff_prepared",
        project_state=project_state(project),
        outputs=(directory,),
        warnings=warnings,
        metrics={"handoff_id": handoff_id, "skill_available": request["skill_available"]},
    )


def audit_paper(
    *, project: Path, question_id: str | None = None, level: str = "national-first"
) -> list[PaperStrategySummary]:
    """Run the review flow while retaining the historical pipeline API."""

    from .audit_flow import audit_paper_impl

    return audit_paper_impl(
        project=project,
        question_id=question_id,
        level=level,
        enhance=enhance_paper,
    )


def defense_paper(*, project: Path) -> list[PaperStrategySummary]:
    """Generate defense materials while retaining the historical pipeline API."""

    from .audit_flow import defense_paper_impl

    return defense_paper_impl(project=project)
