"""Official One-Click abstract from Abstract Fact Sheet. Not a free rewrite."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from ..paper_strategy.abstract_factsheet import (
    build_abstract_fact_sheet,
    check_abstract_against_fact_sheet,
    compose_abstract,
    reviewer_polish_abstract,
    abstract_units,
    _fingerprint,
)
from .io import write_json, write_text
from .io import _n


NOT_RUN = frozenset({"planned", "not_run", "NOT_RUN", "DESIGNED_NOT_RUN", "PLANNED"})


def build_btask_fact_sheet(
    *,
    insight: dict[str, Any],
    numbers: dict[str, Any],
    generated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    original = str(insight.get("raw_user_insight") or "").strip()
    generated = generated or {}
    questions: dict[str, dict[str, Any]] = {}
    q1 = numbers.get("q1_cases")
    if q1 is None or str(numbers.get("q1_status") or "") in NOT_RUN:
        questions["Q1"] = {
            "method": "独立几何核验",
            "result": None,
            "result_source": "Q1_VALIDATION_SUMMARY",
            "status": "DESIGNED_NOT_RUN",
        }
    else:
        questions["Q1"] = {
            "method": "独立几何核验",
            "result": q1,
            "result_source": "Q1_FORMAL_RESULT",
            "status": "formal",
        }
    scenarios = list(numbers.get("q2_scenarios") or [])
    if scenarios:
        questions["Q2"] = {
            "method": "保证域测点（已登记解析场景）",
            "result": len(scenarios),
            "result_source": "Q2_SCENARIO_RESULTS.csv",
            "status": "formal",
        }
    q3 = numbers.get("q3_seed0_pooled_sec_per_source")
    if q3 is None or str(numbers.get("status") or "") in NOT_RUN:
        questions["Q3"] = {
            "method": "冻结策略离线场景",
            "result": None,
            "result_source": "Q3_FORMAL_RESULT",
            "status": "DESIGNED_NOT_RUN",
        }
    else:
        questions["Q3"] = {
            "method": "冻结策略 planner_seed=0 的离线 18 场景",
            "result": float(q3),
            "result_source": "Q3_FORMAL_RESULT",
            "status": "formal",
        }
    practice = numbers.get("q3_practice_pooled")
    if practice is not None:
        questions["Q3p"] = {
            "method": "官方练习三局 pooled",
            "result": float(practice),
            "result_source": "Q3_PRACTICE",
            "status": "formal",
        }
    cover = generated.get("covers_1000")
    worst = generated.get("worst_nearest_m")
    strengths = []
    if cover is not None and worst is not None:
        strengths.append(f"a=1123 m 时最坏最近距离 {_n(worst, 3)} m，覆盖判定 {cover}")
    sheet = build_abstract_fact_sheet(
        problem=(
            "未知全向干扰源的搜索、定位与清除。"
            + (f"用户核心思想：「{original}」。" if original else "")
        ),
        core_methods=(
            "少量保证覆盖的骨架点，并根据信息自适应加点；"
            "定位区域一旦被 20 m 清除圆覆盖即停止测向"
        ),
        questions=questions,
        key_innovations=[
            "用覆盖边界上的骨架点代替全域遍历",
            "可行集被清除圆覆盖即停止测向",
        ],
        key_metrics={
            "q1_cases": q1,
            "q3_s_per_source": q3,
            "q3_practice_pooled": practice,
        },
        validated_strengths=strengths,
        limitations=["练习/离线口径，非正式竞赛成绩", "不得写成全局最优或总体期望"],
        forbidden_claims=["全局最优", "普遍适用", "显著优于"],
        metric_sources={
            "q1_cases": "Q1_FORMAL_RESULT",
            "q3_s_per_source": "Q3_FORMAL_RESULT",
            "q3_practice_pooled": "Q3_PRACTICE",
        },
        innovation_confirmed=False,
    )
    # Counts describe verification scope, not the answer to a search problem.
    # Preserve the old adapter's complete questions for downstream consumers.
    for cid in ("Q1", "Q2"):
        if cid in sheet["questions"]:
            sheet["questions"][cid]["abstract_role"] = "validation_scope"
    if q3 is not None and questions["Q3"]["status"] == "formal":
        sheet["questions"]["Q3"]["statement"] = (
            f"在冻结策略、planner_seed=0 的离线 18 场景中，单位源耗时为 {float(q3):.3f} s/源")
    if practice is not None:
        sheet["questions"]["Q3p"]["statement"] = f"官方练习三局的合并单位源耗时为 {float(practice):.3f} s/源"
    sheet["source_fingerprint"] = _fingerprint({"insight": insight, "numbers": numbers, "generated": generated})
    units = abstract_units(sheet)
    sheet["selection"] = {
        "authority": "DERIVED_SELECTION_NOT_EVIDENCE", "question_ids": ["Q3"],
        "selected_claim_ids": [u["fact_id"] for u in units],
        "omitted": {k: "validation count does not answer the problem; retained as scope" for k in ("Q1", "Q2") if k in questions},
        "selection_reasons": {u["fact_id"]: "legacy adapter's available answer / necessary scope; candidate only" for u in units},
        "missing_evidence": ["AUTHOR_CONTRIBUTION_CONFIRMATION_REQUIRED", "CURRENT_LEDGER_BINDING_NOT_PROVIDED", "CORE_DIFFICULTY_SOURCE_MISSING"],
        "quality": {"status": "PARTIAL", "scope": "legacy candidate; full semantic source verification unavailable"},
    }
    sheet["realizations"] = units
    return sheet



def write_official_abstract(
    run_dir: Path,
    *,
    insight: dict[str, Any],
    numbers: dict[str, Any],
    generated: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Write fact sheet artefacts. Never silently free-generate."""

    run_dir = Path(run_dir)
    paper = run_dir / "paper"
    paper.mkdir(parents=True, exist_ok=True)
    if str(numbers.get("status") or "") in NOT_RUN:
        blocked = "正式摘要未生成：实验状态为未运行，不得把计划中的结果写入摘要。"
        payload = {
            "FORMAL_ABSTRACT_SOURCE": "BLOCKED_NOT_RUN",
            "source": "BLOCKED_NOT_RUN",
            "text": blocked,
            "passed": False,
            "findings": ["NOT_RUN_EXPERIMENT_BLOCKED_FROM_ABSTRACT"],
        }
        write_json(paper / "abstract-fact-sheet.json", {"status": "BLOCKED_NOT_RUN", "questions": {}})
        write_json(run_dir / "ABSTRACT_FACT_SHEET.json", {"status": "BLOCKED_NOT_RUN", "questions": {}})
        write_text(paper / "abstract-draft.md", blocked)
        write_text(paper / "abstract-final.md", blocked)
        write_json(paper / "abstract-consistency.json", payload)
        write_json(run_dir / "ABSTRACT_CONSISTENCY.json", payload)
        return payload
    try:
        sheet = build_btask_fact_sheet(insight=insight, numbers=numbers, generated=generated)
        draft = compose_abstract(sheet, digits=3)
    except Exception as exc:
        blocked = "正式摘要未生成：Abstract Fact Sheet 构建失败，不得静默自由生成。"
        payload = {
            "FORMAL_ABSTRACT_SOURCE": "FACT_SHEET_BUILD_FAILED",
            "source": "FACT_SHEET_BUILD_FAILED",
            "text": blocked,
            "passed": False,
            "findings": [f"FACT_SHEET_BUILD_FAILED:{exc}"],
        }
        write_text(paper / "abstract-draft.md", blocked)
        write_text(paper / "abstract-final.md", blocked)
        write_json(paper / "abstract-consistency.json", payload)
        write_json(run_dir / "ABSTRACT_CONSISTENCY.json", payload)
        return payload
    try:
        final = reviewer_polish_abstract(draft, sheet)
        source = "FACT_SHEET"
        findings: list[str] = []
    except ValueError as exc:
        # Retain the rejected realization for diagnosis, not as a final abstract.
        from ..paper_strategy.abstract_factsheet import EMPTY_PRAISE
        final = draft
        for phrase in EMPTY_PRAISE:
            final = final.replace(phrase, "")
        source = "FACT_SHEET_POLISH_BLOCKED"
        findings = [str(exc)]
    check = check_abstract_against_fact_sheet(final, sheet)
    if findings:
        check["passed"] = False
        check["findings"] = list(check.get("findings") or []) + findings
    if not check.get("passed") and source == "FACT_SHEET":
        source = "FACT_SHEET_CHECK_FAILED"
    write_json(paper / "abstract-fact-sheet.json", sheet)
    write_json(run_dir / "ABSTRACT_FACT_SHEET.json", sheet)
    write_text(paper / "abstract-draft.md", draft)
    accepted = bool(check.get("passed") and source == "FACT_SHEET")
    if not accepted:
        write_text(paper / "abstract-rejected.md", final)
        final = "正式摘要未生成：摘要保真检查或润色被拒绝，详见 abstract-consistency.json。"
    write_text(paper / "abstract-final.md", final)
    report = {
        "FORMAL_ABSTRACT_SOURCE": source,
        "passed": bool(check.get("passed") and source == "FACT_SHEET"),
        "findings": check.get("findings") or [],
        "ABSTRACT_NUMERIC_CONSISTENCY": "PASS" if check.get("passed") else "FAIL",
        "ABSTRACT_CLAIM_CONSISTENCY": "PASS" if source == "FACT_SHEET" else "FAIL",
        "ABSTRACT_EVIDENCE_CONSISTENCY": "PASS" if source == "FACT_SHEET" else "FAIL",
        "ABSTRACT_BOUNDARY_CHECK": "PASS"
        if not any(str(item).startswith("BOUNDARY") for item in check.get("findings") or [])
        else "FAIL",
        "ABSTRACT_INFORMATION_DENSITY": "PARTIAL",
    }
    report["ABSTRACT_CLAIM_CONSISTENCY"] = "PARTIAL"
    report["ABSTRACT_EVIDENCE_CONSISTENCY"] = "PARTIAL"
    report["ABSTRACT_INFORMATION_DENSITY"] = "PARTIAL"
    report["fact_check"] = check
    report["quality"] = sheet["selection"]["quality"]
    report["source_fingerprint"] = sheet["source_fingerprint"]
    report["text_fingerprint"] = _fingerprint(final)
    report["artifact_status"] = "CANDIDATE_REQUIRES_READING_REVIEW" if accepted else "BLOCKED"
    write_json(paper / "abstract-selection.json", sheet["selection"])
    write_json(paper / "abstract-realizations.json", check["realizations"])
    write_json(paper / "abstract-consistency.json", report)
    write_json(run_dir / "ABSTRACT_CONSISTENCY.json", report)
    return {"text": final, "sheet": sheet, "report": report, "source": source}
