from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from .analysis import BASELINES, MODEL_LIBRARY, TAXONOMY_RULES, VALIDATIONS, overall_support
from .capabilities import coverage_for
from .storage import write_csv, write_json, write_text


YEAR_FILES = (
    "year-summary.json",
    "year-summary.md",
    "problems.csv",
    "questions.csv",
    "attachments.csv",
    "model-needs.csv",
    "validation-needs.csv",
    "skill-coverage.csv",
)


def write_year_summary(
    knowledge_root: Path,
    year: str,
    problems: Sequence[Mapping[str, Any]],
    attachments: Sequence[Mapping[str, Any]],
    coverage: Mapping[str, Mapping[str, Any]],
) -> list[Path]:
    root = knowledge_root / "years" / year
    year_problems = [problem for problem in problems if str(problem["year"]) == year]
    year_attachments = [attachment for attachment in attachments if str(attachment["year"]) == year]
    questions = [question for problem in year_problems for question in problem["questions"]]
    tag_counts = Counter(tag for problem in year_problems for tag in problem["taxonomy_tags"])
    model_counts = Counter(model for problem in year_problems for model in problem["candidate_models"])
    validation_counts = Counter(method for problem in year_problems for method in problem["validation_methods"])
    support_counts = Counter(problem["overall_skill_support"] for problem in year_problems)
    sheet_count = sum(len(item.get("profile", {}).get("sheets", [])) for item in year_attachments)
    summary = {
        "year": year,
        "official_problem_count": len(year_problems),
        "question_count": len(questions),
        "attachment_count": len(year_attachments),
        "data_table_count": sheet_count,
        "primary_taxonomy": tag_counts.most_common(10),
        "primary_model_needs": model_counts.most_common(10),
        "primary_validation_needs": validation_counts.most_common(10),
        "skill_coverage": dict(support_counts),
        "typical_difficulty": _typical_difficulty(year_problems),
        "representative_problem": _representative_problem(year_problems),
        "missing_materials": [item["relative_path"] for item in year_attachments if not item.get("readable", True)],
    }
    write_json(root / "year-summary.json", summary)
    write_text(root / "year-summary.md", _year_markdown(summary))
    write_csv(root / "problems.csv", [_problem_row(problem) for problem in year_problems])
    write_csv(root / "questions.csv", [_question_row(problem, question) for problem in year_problems for question in problem["questions"]])
    write_csv(root / "attachments.csv", [_attachment_row(item) for item in year_attachments])
    write_csv(root / "model-needs.csv", [{"model": key, "problem_count": value} for key, value in model_counts.most_common()])
    write_csv(root / "validation-needs.csv", [{"validation": key, "problem_count": value} for key, value in validation_counts.most_common()])
    coverage_rows = []
    for problem in year_problems:
        for dimension, item in coverage.get(problem["stable_id"], {}).items():
            coverage_rows.append(
                {
                    "problem_id": problem["stable_id"],
                    "dimension": dimension,
                    "status": item.get("status", ""),
                    "reason": item.get("reason", ""),
                }
            )
    write_csv(root / "skill-coverage.csv", coverage_rows)
    return [root / name for name in YEAR_FILES]


def write_taxonomy(knowledge_root: Path, problems: Sequence[Mapping[str, Any]]) -> list[Path]:
    used = Counter(tag for problem in problems for tag in problem["taxonomy_tags"])
    entries = []
    for tag, count in sorted(used.items(), key=lambda item: (-item[1], item[0])):
        rule = TAXONOMY_RULES[tag]
        representatives = [problem["stable_id"] for problem in problems if tag in problem["taxonomy_tags"]][:8]
        entries.append(
            {
                "taxonomy_id": tag,
                "name": rule["name"],
                "definition": f"题面实际任务或约束涉及{rule['name']}，并保留命中原文证据。",
                "inclusion_criteria": rule["terms"],
                "exclusion_criteria": ["仅文件名出现但正文未出现", "仅作为背景名词而非需要完成的任务"],
                "representative_problems": representatives,
                "common_data_structures": _data_structures(tag),
                "baseline_methods": BASELINES.get(tag, ["可人工复核的简化参照"]),
                "candidate_methods": MODEL_LIBRARY.get(tag, ["由输出合同与约束选择"]),
                "validation_requirements": VALIDATIONS.get(tag, ["边界检查", "独立复算"]),
                "common_failures": _common_failures(tag),
                "current_skill_support": overall_support([tag]),
                "required_plugins": _required_plugins(tag),
                "problem_count": count,
            }
        )
    write_text(knowledge_root / "taxonomy.yaml", _yaml_list("taxonomy", entries))
    write_text(knowledge_root / "taxonomy.md", _taxonomy_markdown(entries))
    rows = []
    for problem in problems:
        for tag in problem["taxonomy_tags"]:
            rows.append(
                {
                    "problem_id": problem["stable_id"],
                    "year": problem["year"],
                    "problem_code": problem["problem_code"],
                    "taxonomy_id": tag,
                    "evidence": problem["evidence_excerpts"].get(tag, [])[:2],
                }
            )
    write_csv(knowledge_root / "problem-taxonomy.csv", rows)
    return [knowledge_root / "taxonomy.yaml", knowledge_root / "taxonomy.md", knowledge_root / "problem-taxonomy.csv"]


def write_cross_year_analysis(
    knowledge_root: Path,
    problems: Sequence[Mapping[str, Any]],
    attachments: Sequence[Mapping[str, Any]],
) -> list[Path]:
    root = knowledge_root / "analysis"
    yearly = []
    for year in sorted({str(problem["year"]) for problem in problems}, key=lambda value: int(value)):
        selected = [problem for problem in problems if str(problem["year"]) == year]
        yearly.append(
            {
                "year": year,
                "problem_count": len(selected),
                "question_count": sum(problem["question_count"] for problem in selected),
                "data_driven_count": sum(problem["data_scale"]["attachment_count"] > 0 for problem in selected),
                "mechanistic_count": sum("mechanistic_model" in problem["taxonomy_tags"] for problem in selected),
                "hybrid_count": sum("multi_stage_hybrid" in problem["taxonomy_tags"] for problem in selected),
                "prediction_count": sum("forecasting" in problem["taxonomy_tags"] for problem in selected),
                "optimization_count": sum("optimization" in problem["taxonomy_tags"] for problem in selected),
                "evaluation_count": sum("comprehensive_evaluation" in problem["taxonomy_tags"] for problem in selected),
                "statistics_count": sum(bool(set(problem["taxonomy_tags"]) & {"statistical_inference", "regression", "descriptive_statistics"}) for problem in selected),
            }
        )
    write_csv(root / "yearly-summary.csv", yearly)
    _frequency_csv(root / "problem-frequency.csv", Counter(tag for problem in problems for tag in problem["taxonomy_tags"]), "taxonomy_tag")
    _frequency_csv(root / "task-frequency.csv", Counter(output for problem in problems for question in problem["questions"] for output in question["expected_output"]), "task_output")
    _frequency_csv(root / "model-need-frequency.csv", Counter(model for problem in problems for model in problem["candidate_models"]), "model_need")
    _frequency_csv(root / "validation-frequency.csv", Counter(method for problem in problems for method in problem["validation_methods"]), "validation")
    _frequency_csv(root / "data-format-frequency.csv", Counter(item["extension"] for item in attachments), "extension")
    _frequency_csv(root / "attachment-frequency.csv", Counter(item["document_type"] for item in attachments), "attachment_type")
    patterns = Counter(
        "dependent" if problem["dependency_edges"] else "parallel_or_independent"
        for problem in problems
    )
    _frequency_csv(root / "cross-question-patterns.csv", patterns, "pattern")
    _frequency_csv(root / "field-frequency.csv", Counter(field for problem in problems for field in problem["field_tags"]), "field")
    recent_vs_early = _period_rows(problems)
    write_csv(root / "recent-vs-early.csv", recent_vs_early)
    gaps = Counter(tag for problem in problems if problem["overall_skill_support"] != "fully_supported" for tag in problem["taxonomy_tags"])
    _frequency_csv(root / "coverage-gaps.csv", gaps, "taxonomy_tag")
    write_text(root / "history-report.md", _history_report(yearly, recent_vs_early, problems, attachments))
    names = [
        "yearly-summary.csv", "problem-frequency.csv", "task-frequency.csv", "model-need-frequency.csv",
        "validation-frequency.csv", "data-format-frequency.csv", "attachment-frequency.csv",
        "cross-question-patterns.csv", "field-frequency.csv", "recent-vs-early.csv",
        "coverage-gaps.csv", "history-report.md",
    ]
    return [root / name for name in names]


def write_skill_mapping(
    knowledge_root: Path,
    problems: Sequence[Mapping[str, Any]],
    evidence: Mapping[str, Any],
) -> tuple[list[Path], dict[str, dict[str, Any]]]:
    root = knowledge_root / "skill-mapping"
    problem_rows = []
    question_rows = []
    mapping: dict[str, dict[str, Any]] = {}
    for problem in problems:
        coverage = coverage_for(problem["taxonomy_tags"], evidence)
        mapping[problem["stable_id"]] = coverage
        for dimension, item in coverage.items():
            problem_rows.append(_coverage_row(problem, dimension, item))
        for question in problem["questions"]:
            question_coverage = coverage_for(question["taxonomy_tags"], evidence)
            for dimension, item in question_coverage.items():
                question_rows.append(
                    {
                        "question_id": question["question_id"],
                        "year": problem["year"],
                        "problem_code": problem["problem_code"],
                        "dimension": dimension,
                        "status": item["status"],
                        "supporting_module": item.get("supporting_module", ""),
                        "supporting_schema": item.get("supporting_schema", ""),
                        "supporting_test": item.get("supporting_test", ""),
                        "supporting_cli": item.get("supporting_cli", ""),
                        "missing_component": item.get("missing_component", ""),
                        "reason": item.get("reason", ""),
                    }
                )
    write_csv(root / "problem-skill-matrix.csv", problem_rows)
    write_json(root / "problem-skill-matrix.json", mapping)
    write_csv(root / "question-skill-matrix.csv", question_rows)
    write_json(root / "skill-capability-evidence.json", dict(evidence))
    write_text(root / "coverage-report.md", _coverage_report(problem_rows, question_rows))
    return (
        [root / name for name in ("problem-skill-matrix.csv", "problem-skill-matrix.json", "question-skill-matrix.csv", "skill-capability-evidence.json", "coverage-report.md")],
        mapping,
    )


def write_skill_gaps(knowledge_root: Path, problems: Sequence[Mapping[str, Any]]) -> list[Path]:
    gap_counts: dict[str, dict[str, Any]] = {}
    for problem in problems:
        for tag in problem["taxonomy_tags"]:
            status = overall_support([tag])
            if status == "fully_supported":
                continue
            item = gap_counts.setdefault(tag, {"problems": set(), "questions": set(), "recent": set()})
            item["problems"].add(problem["stable_id"])
            item["questions"].update(q["question_id"] for q in problem["questions"] if tag in q["taxonomy_tags"])
            if int(problem["year"]) >= 2019:
                item["recent"].add(problem["stable_id"])
    entries = []
    for tag, values in gap_counts.items():
        frequency = len(values["problems"])
        recent = len(values["recent"])
        cost = 5 if tag in {"image_processing", "signal_processing", "differential_equation", "inverse_problem"} else 3
        validation = 5 if tag in {"inverse_problem", "mechanistic_model", "image_processing"} else 3
        score = round(3 * frequency + 5 * recent + 8 - 2 * cost - validation, 2)
        entries.append(
            {
                "gap_id": f"GAP-{tag.upper()}",
                "capability": tag,
                "description": f"缺少{TAXONOMY_RULES[tag]['name']}的完整可执行、可失败、可验证闭环",
                "affected_problem_count": frequency,
                "affected_question_count": len(values["questions"]),
                "affected_recent_problem_count": recent,
                "representative_problems": sorted(values["problems"])[:8],
                "competition_value": min(5, 1 + frequency // 5 + recent),
                "implementation_cost": cost,
                "dependency_cost": 4 if tag in {"image_processing", "signal_processing", "spatial_analysis"} else 2,
                "validation_difficulty": validation,
                "paper_quality_value": 4,
                "failure_risk": 5 if validation >= 5 else 3,
                "priority_score": score,
                "recommended_version": "post-v0.7 roadmap",
                "recommended_plugin": _required_plugins(tag),
                "reason_not_currently_supported": "缺少代码、Schema、CLI、测试、结果证据或失败路径中的至少一项",
            }
        )
    entries.sort(key=lambda item: (-item["priority_score"], item["gap_id"]))
    write_text(knowledge_root / "skill-gaps.yaml", _yaml_list("skill_gaps", entries))
    write_text(knowledge_root / "skill-gaps.md", _gaps_markdown(entries))
    write_text(knowledge_root / "recommended-roadmap.md", _roadmap_markdown(entries))
    return [knowledge_root / "skill-gaps.yaml", knowledge_root / "skill-gaps.md", knowledge_root / "recommended-roadmap.md"]


def write_candidates(knowledge_root: Path, problems: Sequence[Mapping[str, Any]]) -> list[Path]:
    scored = []
    for problem in problems:
        if problem.get("competition_group") != "undergraduate":
            continue
        score = (
            min(problem["question_count"], 5) * 2
            + min(problem["attachment_count"], 5)
            + min(len(problem["taxonomy_tags"]), 5)
            + (4 if problem.get("dependency_edges") else 0)
            + (3 if problem["overall_skill_support"] == "fully_supported" else 1)
            - (4 if problem["overall_skill_support"] == "unsupported" else 0)
            - max(0, problem["difficulty_score"] - 4) * 2
        )
        if problem["question_count"] >= 3 and problem["attachment_count"] > 0 and problem["overall_skill_support"] != "unsupported":
            scored.append((score, problem))
    selected = [problem for _, problem in sorted(scored, key=lambda item: (-item[0], -int(item[1]["year"]), item[1]["problem_code"]))[:5]]
    rows = []
    levels = ["第一推荐", "第二推荐", "第三推荐", "备用一", "备用二"]
    for level, problem in zip(levels, selected):
        rows.append(
            {
                "recommendation": level,
                "year": problem["year"],
                "problem_code": problem["problem_code"],
                "title": problem["title"],
                "group": problem["competition_group"],
                "question_count": problem["question_count"],
                "attachment_count": problem["attachment_count"],
                "data_scale": problem["data_scale"],
                "primary_tasks": problem["taxonomy_tags"],
                "possible_baselines": problem["baseline_methods"],
                "primary_models": problem["candidate_models"],
                "current_coverage": problem["overall_skill_support"],
                "primary_gaps": problem["partially_supported_parts"] + problem["unsupported_parts"],
                "innovation_space": problem["real_innovation_opportunities"],
                "paper_space": "跨问证据链、误差传播、稳健性与现实解释",
                "nature_collaboration_value": "结构化写作、统计审计、图表与严格评审协作",
                "estimated_risk": problem["competition_72h_risk"],
                "estimated_72h_plan": "0-8h读题审计；8-24h基线与数据；24-48h主模型与验证；48-64h跨问整合；64-72h论文审计",
                "reason": "题面和附件完整，具有多小问、可验证空间与至少两个现有闭环；未自动求解。",
            }
        )
    write_csv(knowledge_root / "v0.7.0-candidates.csv", rows)
    write_text(knowledge_root / "v0.7.0-candidates.md", _candidates_markdown(rows))
    return [knowledge_root / "v0.7.0-candidates.csv", knowledge_root / "v0.7.0-candidates.md"]


def _problem_row(problem: Mapping[str, Any]) -> dict[str, Any]:
    return {key: problem[key] for key in ("stable_id", "year", "problem_code", "title", "question_count", "attachment_count", "difficulty_score", "overall_skill_support")} | {"taxonomy_tags": problem["taxonomy_tags"], "field_tags": problem["field_tags"]}


def _question_row(problem: Mapping[str, Any], question: Mapping[str, Any]) -> dict[str, Any]:
    return {"question_id": question["question_id"], "problem_id": problem["stable_id"], "objective": question["real_objective"], "expected_output": question["expected_output"], "upstream": question["upstream_questions"], "tags": question["taxonomy_tags"], "support": question["current_skill_support"]}


def _attachment_row(item: Mapping[str, Any]) -> dict[str, Any]:
    return {key: item.get(key, "") for key in ("attachment_id", "year", "problem_code", "file_name", "extension", "size_bytes", "sha256", "relative_path", "profile_path")}


def _coverage_row(problem: Mapping[str, Any], dimension: str, item: Mapping[str, Any]) -> dict[str, Any]:
    return {"problem_id": problem["stable_id"], "year": problem["year"], "problem_code": problem["problem_code"], "dimension": dimension, "status": item["status"], "supporting_module": item.get("supporting_module", ""), "supporting_schema": item.get("supporting_schema", ""), "supporting_test": item.get("supporting_test", ""), "supporting_cli": item.get("supporting_cli", ""), "missing_component": item.get("missing_component", ""), "reason": item.get("reason", "")}


def _frequency_csv(path: Path, counts: Counter, key_name: str) -> None:
    write_csv(path, [{key_name: key, "count": value} for key, value in counts.most_common()])


def _period_rows(problems: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    periods = ((1992, 2000), (2001, 2010), (2011, 2018), (2019, 2025))
    rows = []
    for start, end in periods:
        selected = [problem for problem in problems if start <= int(problem["year"]) <= end]
        rows.append({"period": f"{start}-{end}", "problem_count": len(selected), "data_driven_ratio": _ratio(selected, lambda p: p["attachment_count"] > 0), "mechanistic_ratio": _ratio(selected, lambda p: "mechanistic_model" in p["taxonomy_tags"]), "hybrid_ratio": _ratio(selected, lambda p: "multi_stage_hybrid" in p["taxonomy_tags"]), "prediction_ratio": _ratio(selected, lambda p: "forecasting" in p["taxonomy_tags"]), "optimization_ratio": _ratio(selected, lambda p: "optimization" in p["taxonomy_tags"]), "unsupported_ratio": _ratio(selected, lambda p: p["overall_skill_support"] == "unsupported")})
    return rows


def _ratio(rows: Sequence[Mapping[str, Any]], predicate) -> float:
    return sum(bool(predicate(row)) for row in rows) / max(1, len(rows))


def _typical_difficulty(problems: Sequence[Mapping[str, Any]]) -> str:
    if not problems:
        return "no_readable_problem"
    average = sum(problem["difficulty_score"] for problem in problems) / len(problems)
    return "high" if average >= 4 else "medium" if average >= 2.5 else "low"


def _representative_problem(problems: Sequence[Mapping[str, Any]]) -> str:
    if not problems:
        return ""
    return max(problems, key=lambda item: (len(item["taxonomy_tags"]), item["question_count"], item["attachment_count"]))["stable_id"]


def _data_structures(tag: str) -> list[str]:
    if tag in {"forecasting", "time_series"}:
        return ["time-indexed table"]
    if tag in {"routing", "graph_theory", "network_flow"}:
        return ["node-edge network", "distance/cost matrix"]
    if tag in {"image_processing"}:
        return ["raster image", "pixel coordinates"]
    return ["tabular observations", "statement parameters"]


def _common_failures(tag: str) -> list[str]:
    base = ["输出合同未对齐题面", "模型复杂但缺少基线与验证"]
    if tag in {"forecasting", "time_series"}:
        base.append("时间泄漏或随机打乱")
    if "optimization" in tag or tag in {"routing", "scheduling", "facility_location"}:
        base.append("约束未复算或不可行")
    return base


def _required_plugins(tag: str) -> list[str]:
    mapping = {"image_processing": ["computer-vision"], "signal_processing": ["signal-processing"], "text_analysis": ["nlp"], "spatial_analysis": ["gis"], "inverse_problem": ["domain-specific-inverse-model"]}
    return mapping.get(tag, [])


def _yaml_list(key: str, entries: Sequence[Mapping[str, Any]]) -> str:
    # JSON is a strict YAML 1.2 subset; this avoids a runtime PyYAML dependency.
    return json.dumps({key: list(entries)}, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _year_markdown(summary: Mapping[str, Any]) -> str:
    return f"""# {summary['year']} 年赛题汇总

- 正式题目：{summary['official_problem_count']}
- 小问：{summary['question_count']}
- 附件：{summary['attachment_count']}
- 数据表：{summary['data_table_count']}
- Skill覆盖：{json.dumps(summary['skill_coverage'], ensure_ascii=False)}
- 典型难度：{summary['typical_difficulty']}
- 代表题：{summary['representative_problem'] or '无可读题面'}
"""


def _taxonomy_markdown(entries: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# CUMCM 历年赛题统一分类", "", "分类由题面正文命中证据聚合，允许一题多标签。", ""]
    for entry in entries:
        lines += [f"## {entry['name']} (`{entry['taxonomy_id']}`)", "", f"- 题目数：{entry['problem_count']}", f"- 当前支持：{entry['current_skill_support']}", f"- 代表题：{', '.join(entry['representative_problems'])}", ""]
    return "\n".join(lines)


def _history_report(yearly: Sequence[Mapping[str, Any]], periods: Sequence[Mapping[str, Any]], problems: Sequence[Mapping[str, Any]], attachments: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 1992—2025 CUMCM 赛题结构化趋势报告", "", "所有频数和比例均由逐题结构化元数据计算。", "", "## 四阶段对比", ""]
    for row in periods:
        lines.append(f"- {row['period']}：题目 {row['problem_count']}，数据驱动比例 {row['data_driven_ratio']:.3f}，机理比例 {row['mechanistic_ratio']:.3f}，混合比例 {row['hybrid_ratio']:.3f}，预测比例 {row['prediction_ratio']:.3f}，优化比例 {row['optimization_ratio']:.3f}。")
    lines += ["", "## 证据边界", "", f"本报告聚合 {len(problems)} 道题、{sum(p['question_count'] for p in problems)} 个小问和 {len(attachments)} 个纳入语料的附件记录；不包含模型运行结果。", ""]
    return "\n".join(lines)


def _coverage_report(problem_rows: Sequence[Mapping[str, Any]], question_rows: Sequence[Mapping[str, Any]]) -> str:
    p = Counter(row["status"] for row in problem_rows)
    q = Counter(row["status"] for row in question_rows)
    return f"# 七 Skill 能力覆盖审计\n\n- 题目×维度：{dict(p)}\n- 小问×维度：{dict(q)}\n\n`fully_supported` 仅在代码、Schema、CLI、测试、结果证据和失败路径同时成立时使用。\n"


def _gaps_markdown(entries: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 能力缺口排序", "", "优先级同时考虑历年频率、近年频率、验证难度与实现成本。", ""]
    for index, entry in enumerate(entries, start=1):
        lines.append(f"{index}. **{entry['capability']}** — score={entry['priority_score']}，题目={entry['affected_problem_count']}，近年={entry['affected_recent_problem_count']}")
    return "\n".join(lines) + "\n"


def _roadmap_markdown(entries: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 推荐能力路线图", "", "本阶段只给出路线图，不批量实现算法。", ""]
    for entry in entries[:12]:
        lines += [f"## {entry['capability']}", "", f"- 优先分：{entry['priority_score']}", f"- 建议版本：{entry['recommended_version']}", f"- 先决条件：代码、Schema、CLI、测试、结果证据、失败路径和隔离评测", ""]
    return "\n".join(lines)


def _candidates_markdown(rows: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# v0.7.0 完整实战候选题", "", "> 候选选择止于选题，不自动求解。", ""]
    for row in rows:
        lines += [f"## {row['recommendation']}：{row['year']}-{row['problem_code']} {row['title']}", "", f"- 小问/附件：{row['question_count']}/{row['attachment_count']}", f"- 任务：{'、'.join(row['primary_tasks'])}", f"- 当前覆盖：{row['current_coverage']}", f"- 风险：{row['estimated_risk']}", f"- 72小时：{row['estimated_72h_plan']}", ""]
    return "\n".join(lines)
