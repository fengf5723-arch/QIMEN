"""Paper readiness/completeness review; legacy machine keys are retained."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from .config import atomic_write_object, atomic_write_text, load_json_object
from .human_reasoning import GATE_PROMPTS


DIMENSIONS = (
    ("problem_understanding", "题目理解与核心矛盾", 12),
    ("question_links", "小问联系与整体路线", 8),
    ("assumptions", "假设合理性", 8),
    ("model_choice", "模型选择论证", 10),
    ("reality_match", "模型与现实匹配", 8),
    ("baseline", "基线和对照", 7),
    ("innovation", "创新证据", 10),
    ("validation", "模型验证", 10),
    ("interpretation", "结果解释", 10),
    ("stability_limits", "稳定性与限制", 6),
    ("abstract_density", "摘要信息密度", 5),
    ("figure_quality", "图表质量", 3),
    ("consistency", "数字与事实一致性", 3),
)


def quality_evidence(
    project: Path,
    question_id: str,
    question: dict[str, Any],
    gate_report: dict[str, Any],
) -> dict[str, Any]:
    """Build the evidence flags consumed by the internal quality rubric."""
    gates = gate_report["human_gates"]
    return {
        **{gate: gates[gate]["completed"] for gate in GATE_PROMPTS},
        "problem_analysis": (
            project / "paper" / "strategy" / f"{question_id}-problem-analysis.md"
        ).is_file(),
        "model_choice": gate_report["checks"]["model_choice"],
        "innovation_ready": gate_report["supported_innovation_count"] > 0,
        "innovation_explicit": gate_report["explicit_no_innovation"],
        "validation": bool(question.get("validation")),
        "interpretation": (
            project / "paper" / "strategy" / f"{question_id}-result-interpretation.md"
        ).is_file(),
        "limitations": gate_report["checks"]["limitations"],
        "abstract_numbers": any(
            item.get("claim_type") == "numerical_result"
            for item in load_json_object(
                project / "paper" / "strategy" / f"{question_id}-claim-ledger.json"
            ).get("claims", [])
            if isinstance(item, dict)
        ),
        "figure_contract": any(
            (project / "paper" / "figures" / "contracts").glob("*.yaml")
        ),
        "ledger_clean": gate_report["checks"]["claim_ledger"],
        "numbers_clean": gate_report["checks"]["paper_numbers"],
    }


def _level(condition: bool, partial: bool = False) -> int:
    return 4 if condition else (2 if partial else 0)


def score_quality(evidence: dict[str, Any], *, before: bool = False) -> dict[str, Any]:
    if before:
        levels = {
            "problem_understanding": 1,
            "question_links": 1,
            "assumptions": 1,
            "model_choice": 1,
            "reality_match": 1,
            "baseline": 2,
            "innovation": 0,
            "validation": 3 if evidence.get("validation") else 1,
            "interpretation": 1,
            "stability_limits": 2 if evidence.get("limitations") else 1,
            "abstract_density": 1,
            "figure_quality": 1,
            "consistency": 2,
        }
    else:
        levels = {
            "problem_understanding": _level(bool(evidence.get("H1"))),
            "question_links": _level(bool(evidence.get("problem_analysis"))),
            "assumptions": _level(bool(evidence.get("H2"))),
            "model_choice": _level(bool(evidence.get("H3") and evidence.get("model_choice"))),
            "reality_match": _level(bool(evidence.get("H1") and evidence.get("H4"))),
            "baseline": _level(bool(evidence.get("model_choice"))),
            "innovation": _level(bool(evidence.get("innovation_ready")), bool(evidence.get("innovation_explicit"))),
            "validation": _level(bool(evidence.get("validation"))),
            "interpretation": _level(bool(evidence.get("H4") and evidence.get("interpretation"))),
            "stability_limits": _level(bool(evidence.get("limitations"))),
            "abstract_density": _level(bool(evidence.get("abstract_numbers"))),
            "figure_quality": _level(bool(evidence.get("figure_contract"))),
            "consistency": _level(bool(evidence.get("ledger_clean") and evidence.get("numbers_clean"))),
        }
    rows = []
    total = 0.0
    for key, label, weight in DIMENSIONS:
        level = levels[key]
        points = weight * level / 4
        total += points
        rows.append(
            {
                "dimension": key,
                "label": label,
                "weight": weight,
                "level": level,
                "points": points,
                "anchor": {
                    0: "缺失或不可验证",
                    1: "仅有零散提及",
                    2: "基本存在但证据薄弱",
                    3: "证据较完整，仍有局部缺口",
                    4: "完整、可追溯并通过对应门禁",
                }[level],
            }
        )
    return {"score": round(total, 2), "dimensions": rows, "label": "论文完备度检查 / Paper Readiness / Completeness", "disclaimer": "Not judge score, award probability, research quality or innovation depth."}


def build_review(
    question_id: str,
    evidence: dict[str, Any],
    gate_report: dict[str, Any],
) -> dict[str, Any]:
    issues: list[dict[str, str]] = []
    for gate in gate_report.get("missing_required_human_gates", []):
        issues.append(
            {
                "level": "blocking",
                "code": f"MISSING_{gate}",
                "evidence": "人工门禁报告",
                "impact": "作者层不完整，不能进入正式论文状态",
                "fix": "由作者回答并确认对应问题",
                "retest": "重新运行 paper enhance/audit",
                "status": "open",
            }
        )
    if gate_report.get("unsupported_claim_count", 0):
        issues.append(
            {
                "level": "blocking",
                "code": "UNSUPPORTED_CLAIM",
                "evidence": "Claim Ledger",
                "impact": "论文包含无证据主张",
                "fix": "补证据、降级为明确作者判断或删除",
                "retest": "重新验证 Claim Ledger",
                "status": "open",
            }
        )
    if gate_report.get("untraced_number_count", 0):
        issues.append(
            {
                "level": "blocking",
                "code": "UNTRACED_NUMBER",
                "evidence": "数字Lint",
                "impact": "论文数字无法追溯",
                "fix": "绑定结果清单、实验和源表并记录舍入规则",
                "retest": "重新运行数字Lint",
                "status": "open",
            }
        )
    if gate_report.get("unresolved_high_warning_count", 0):
        issues.append(
            {
                "level": "blocking",
                "code": "UNRESOLVED_HIGH_WARNING",
                "evidence": "结果清单 warning_records",
                "impact": "未解决的高风险警告不能进入竞赛稿",
                "fix": "处理或降级该警告后重新验证",
                "retest": "重新运行 paper audit",
                "status": "open",
            }
        )
    if not evidence.get("H2"):
        issues.append(
            {
                "level": "major",
                "code": "ASSUMPTION_AUTHOR_REVIEW_PENDING",
                "evidence": "H2门禁",
                "impact": "关键假设的现实接受度尚未由作者完整复核",
                "fix": "若该假设关键，则补充H2；否则记录为非关键并跟踪",
                "retest": "复核假设重要性和H2状态",
                "status": "tracked",
            }
        )
    return {
        "schema_version": 1,
        "question_id": question_id,
        "level": "national-first",
        "issues": issues,
        "counts": {
            level: sum(item["level"] == level for item in issues)
            for level in ("blocking", "major", "minor", "suggestion")
        },
        "decision": (
            "blocked"
            if any(item["level"] == "blocking" for item in issues)
            else "evidence_ready_for_internal_review"
        ),
        "award_probability": None,
    }


def write_review_outputs(
    project: Path,
    question_id: str,
    evidence: dict[str, Any],
    gate_report: dict[str, Any],
    *,
    include_scorecard: bool = False,
) -> tuple[Path, Path, Path, Path, dict[str, Any]]:
    score_json = project / "review" / "paper-quality-scorecard.json"
    score_md = project / "review" / "paper-quality-scorecard.md"
    if include_scorecard:
        before = score_quality(evidence, before=True)
        after = score_quality(evidence)
        scorecard = {
            "schema_version": 1,
            "question_id": question_id,
            "disclaimer": "Paper Readiness / Completeness; not judge score, award probability, research quality or innovation depth.",
            "before": before,
            "after": after,
        }
        atomic_write_object(score_json, scorecard)
        lines = [
            "# 论文完备度检查 / Paper Readiness / Completeness",
            "",
            f"Before：{before['score']}/100；After：{after['score']}/100。",
            "",
            "该量表仅衡量材料完备度，不等于评委评分、获奖概率、科研质量或创新深度。",
            "",
            "| 维度 | 权重 | Before | After |",
            "|---|---:|---:|---:|",
        ]
        for before_row, after_row in zip(before["dimensions"], after["dimensions"]):
            lines.append(
                f"| {after_row['label']} | {after_row['weight']} | "
                f"{before_row['points']:.2f} | {after_row['points']:.2f} |"
            )
        atomic_write_text(score_md, "\n".join(lines) + "\n")
    review = build_review(question_id, evidence, gate_report)
    review_json = project / "review" / f"{question_id}-national-first-review.json"
    review_md = project / "review" / f"{question_id}-national-first-review.md"
    atomic_write_object(review_json, review)
    review_lines = [
        f"# {question_id} 论文完备度与证据内部审查",
        "",
        f"结论：{review['decision']}。这不是奖项预测。",
        "",
    ]
    for item in review["issues"]:
        review_lines.extend(
            [
                f"## [{item['level']}] {item['code']}",
                "",
                f"证据：{item['evidence']}；影响：{item['impact']}；",
                f"修复：{item['fix']}；复验：{item['retest']}。",
                "",
            ]
        )
    if not review["issues"]:
        review_lines.append("未发现阻断或主要问题；仍需按当年官方规则完成人工提交检查。")
    atomic_write_text(review_md, "\n".join(review_lines) + "\n")
    return score_json, score_md, review_json, review_md, review


def write_before_after(
    project: Path,
    question_id: str,
    evidence: dict[str, Any],
    scorecard: dict[str, Any],
    gate_report: dict[str, Any],
) -> tuple[Path, Path]:
    dimensions = [
        ("问题分析", "仅复述或缺少作者核心矛盾", "加入核心矛盾、任务、现实约束和失败风险证据"),
        ("模型选择论证", "只有采用某模型的结论", "加入基线、候选矩阵、验证和H3作者确认"),
        ("创新可信度", "可能把常规步骤当创新", "只保留有对照证据的创新，或明确无可验证创新"),
        ("结果解释", "数字与解释脱节", "区分事实、比较、机制、稳定性和边界"),
        ("摘要信息密度", "模型名称多、核心结果少", "从Claim Ledger加入登记结果和验证边界"),
        ("数字一致性", "缺少逐数追踪", "以Ledger和舍入规则实现零未追溯数字门禁"),
        ("限制完整性", "限制可能空泛或被弱化", "锁定源实验限制并纳入Nature差异审计"),
        ("模板语言", "存在空泛过渡和强度升级风险", "语言Lint给出可定位证据而不输出AI概率"),
        ("图表证据价值", "图表目的和源数据不明确", "Figure Contract锁定核心信息、源表、单位和禁用失真"),
        ("作者输入覆盖", "技术稿无法证明个人理解", "H1-H6区分作者、合成测试和导入笔记来源"),
    ]
    nature_status = str(gate_report.get("nature_status", "not_invoked"))
    payload = {
        "schema_version": 1,
        "question_id": question_id,
        "before_score": scorecard["before"]["score"],
        "after_score": scorecard["after"]["score"],
        "dimensions": [
            {"dimension": name, "before_gap": before, "after_evidence": after}
            for name, before, after in dimensions
        ],
        "author_sources": [gate for gate in ("H1", "H3", "H4", "H5", "H6") if evidence.get(gate)],
        "nature_changed": (
            "Only audited style/structure changes were accepted."
            if nature_status == "audit_passed"
            else "No Nature content was accepted into the current draft."
        ),
        "nature_not_allowed": "facts, numbers, experiments, citations, claim strength, author views, limitations, terminology",
        "removed_vague_sentences": "No unsupported generic sentence was automatically deleted; language-lint findings remain explicitly traceable.",
        "remaining_gaps": list(gate_report.get("missing_required_human_gates", [])),
    }
    json_path = project / "review" / f"{question_id}-before-after.json"
    md_path = project / "review" / f"{question_id}-before-after.md"
    atomic_write_object(json_path, payload)
    lines = [
        f"# {question_id} Before / After 论文完备度对照",
        "",
        f"Before：{payload['before_score']}；After：{payload['after_score']}。",
        "",
        "| 维度 | 原稿缺口 | 增强后证据 |",
        "|---|---|---|",
        *(f"| {name} | {before} | {after} |" for name, before, after in dimensions),
        "",
        f"作者观点来源：{', '.join(payload['author_sources']) or '无'}。",
        f"Nature修改：{payload['nature_changed']}",
        f"Nature不得修改：{payload['nature_not_allowed']}。",
        f"空泛句处理：{payload['removed_vague_sentences']}",
        f"仍存缺口：{', '.join(payload['remaining_gaps']) or '无阻断缺口'}。",
    ]
    atomic_write_text(md_path, "\n".join(lines) + "\n")
    return json_path, md_path
