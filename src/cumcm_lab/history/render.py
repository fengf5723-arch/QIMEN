from __future__ import annotations

import csv
import io
import re
from pathlib import Path
from typing import Any, Mapping, Sequence

from .storage import write_json, write_text


PROBLEM_ARTIFACTS = (
    "problem-metadata.json",
    "problem-summary.md",
    "question-structure.json",
    "question-structure.md",
    "dependency-graph.json",
    "data-requirements.json",
    "attachment-map.json",
    "model-candidates.json",
    "baseline-plan.json",
    "validation-plan.json",
    "difficulty-assessment.json",
    "skill-coverage.json",
    "innovation-opportunities.json",
    "risk-register.json",
    "evidence-map.json",
)


def write_problem_artifacts(
    knowledge_root: Path,
    analysis: Mapping[str, Any],
    attachments: Sequence[Mapping[str, Any]],
    coverage: Mapping[str, Any],
) -> list[Path]:
    root = knowledge_root / "problems" / str(analysis["year"]) / str(analysis["problem_code"])
    root.mkdir(parents=True, exist_ok=True)
    metadata = dict(analysis)
    metadata.pop("questions", None)
    metadata.pop("dependency_edges", None)
    metadata["artifact_contract"] = list(PROBLEM_ARTIFACTS)
    write_json(root / "problem-metadata.json", metadata)
    write_text(root / "problem-summary.md", _problem_markdown(analysis))
    write_json(root / "question-structure.json", analysis["questions"])
    write_text(root / "question-structure.md", _questions_markdown(analysis["questions"]))
    write_json(
        root / "dependency-graph.json",
        {
            "nodes": [question["question_id"] for question in analysis["questions"]],
            "edges": analysis["dependency_edges"],
            "parallel_questions": analysis["parallel_questions"],
            "error_propagation": analysis["error_propagation"],
        },
    )
    write_json(
        root / "data-requirements.json",
        {
            "data_types": analysis["data_types"],
            "data_scale": analysis["data_scale"],
            "data_sources": analysis["data_sources"],
            "data_units": analysis["data_units"],
            "time_structure": analysis["time_structure"],
            "spatial_structure": analysis["spatial_structure"],
            "network_structure": analysis["network_structure"],
            "shared_inputs": analysis["shared_inputs"],
            "shared_variables": analysis["shared_variables"],
        },
    )
    write_json(
        root / "attachment-map.json",
        {
            "problem_id": analysis["stable_id"],
            "attachments": [
                {
                    "attachment_id": item["attachment_id"],
                    "relative_path": item["relative_path"],
                    "document_type": item["document_type"],
                    "related_question": item.get("related_question", ""),
                    "profile_path": item.get("profile_path", ""),
                    "sha256": item["sha256"],
                }
                for item in attachments
            ],
        },
    )
    write_json(
        root / "model-candidates.json",
        {
            "candidate_models": analysis["candidate_models"],
            "alternatives": analysis["alternative_models"],
            "not_recommended": analysis["not_recommended"],
            "evidence_excerpts": analysis["evidence_excerpts"],
            "warning": "候选方法不等于已运行或数值最优；必须以统一验证协议比较。",
        },
    )
    write_json(
        root / "baseline-plan.json",
        {
            "baselines": analysis["baseline_methods"],
            "comparison_rule": "所有复杂模型必须在相同数据、相同切分和相同指标下与基线比较。",
        },
    )
    write_json(
        root / "validation-plan.json",
        {
            "primary_validation": analysis["validation_methods"],
            "robustness": analysis["robustness_requirements"],
            "leakage_controls": analysis["data_leakage_risks"],
            "evidence_boundary": "未执行模型，不产生最终数值答案或性能声称。",
        },
    )
    write_json(
        root / "difficulty-assessment.json",
        {
            "score_1_to_5": analysis["difficulty_score"],
            "main_difficulty": analysis["main_difficulty"],
            "competition_72h_risk": analysis["competition_72h_risk"],
            "domain_expert_needed": analysis["requires_domain_expert"],
            "candidate_eligible": analysis["v0_7_candidate_eligible"],
        },
    )
    write_json(
        root / "skill-coverage.json",
        {
            "overall": analysis["overall_skill_support"],
            "dimensions": coverage,
            "fully_supported_parts": analysis["fully_supported_parts"],
            "partially_supported_parts": analysis["partially_supported_parts"],
            "unsupported_parts": analysis["unsupported_parts"],
        },
    )
    write_json(
        root / "innovation-opportunities.json",
        {
            "primary_focus": analysis["innovation_focus"],
            "opportunities": analysis["real_innovation_opportunities"],
            "boundary": "创新是可验证的建模改进，不是算法复杂度或模型堆叠。",
        },
    )
    write_json(
        root / "risk-register.json",
        {
            "data_leakage": analysis["data_leakage_risks"],
            "wrong_assumptions": analysis["wrong_assumption_risks"],
            "model_piling": analysis["model_piling_risk"],
            "low_award_risk": analysis["low_award_risk"],
            "competition_72h_risk": analysis["competition_72h_risk"],
        },
    )
    write_json(
        root / "evidence-map.json",
        {
            "source_paths": analysis["source_paths"],
            "competition_group_evidence": analysis["competition_group_evidence"],
            "parse_methods": analysis["parse_methods"],
            "taxonomy_evidence": analysis["evidence_excerpts"],
            "question_evidence": {
                question["question_id"]: question["evidence_excerpt"]
                for question in analysis["questions"]
            },
            "attachment_profiles": [item.get("profile_path", "") for item in attachments],
        },
    )
    return [root / name for name in PROBLEM_ARTIFACTS]


def write_attachment_artifacts(
    knowledge_root: Path,
    attachment_id: str,
    relative_path: str,
    profile: Mapping[str, Any],
    question_links: Sequence[str],
) -> list[Path]:
    root = knowledge_root / "attachments" / attachment_id
    root.mkdir(parents=True, exist_ok=True)
    sheets = list(profile.get("sheets", []))
    schema = {
        "attachment_id": attachment_id,
        "relative_path": relative_path,
        "kind": profile.get("kind"),
        "format": profile.get("format"),
        "sheets": [
            {
                "sheet_name": sheet.get("sheet_name"),
                "row_count": sheet.get("row_count"),
                "column_count": sheet.get("column_count"),
                "columns": sheet.get("schema", []),
            }
            for sheet in sheets
        ],
    }
    write_json(root / "schema.json", schema)
    write_json(root / "profile.json", dict(profile))
    write_text(root / "sample-head.csv", _sample_csv(sheets, "sample_head"))
    write_text(root / "sample-tail.csv", _sample_csv(sheets, "sample_tail"))
    write_text(root / "data-quality.md", _data_quality_markdown(relative_path, profile))
    write_json(
        root / "question-links.json",
        {
            "attachment_id": attachment_id,
            "related_questions": list(question_links),
            "link_method": "problem-code and explicit attachment-reference matching",
        },
    )
    return [
        root / "schema.json",
        root / "profile.json",
        root / "sample-head.csv",
        root / "sample-tail.csv",
        root / "data-quality.md",
        root / "question-links.json",
    ]


def _problem_markdown(analysis: Mapping[str, Any]) -> str:
    lines = [
        f"# {analysis['year']} 年 {analysis['problem_code']} 题：{analysis['title']}",
        "",
        "> 本页是题面与官方附件的结构化读题记录，不包含未经运行的最终数值答案。",
        "",
        "## 背景与任务",
        "",
        str(analysis["real_world_background"]),
        "",
        f"- 小问数：{analysis['question_count']}",
        f"- 题型：{', '.join(analysis['taxonomy_tags']) or '待复核'}",
        f"- 现实领域：{', '.join(analysis['field_tags'])}",
        f"- 主要难点：{analysis['main_difficulty']}",
        f"- 72 小时风险：{analysis['competition_72h_risk']}",
        f"- 当前总体支持：{analysis['overall_skill_support']}",
        "",
        "## 基线、候选与验证",
        "",
        f"- 基线：{'；'.join(analysis['baseline_methods'])}",
        f"- 候选：{'；'.join(analysis['candidate_models'])}",
        f"- 验证：{'；'.join(analysis['validation_methods'])}",
        "",
        "## 证据边界",
        "",
        "所有标签均保留题面原文证据；候选模型仅表示任务路由，不表示当前已经求解、超过基线或得到最终答案。",
    ]
    return "\n".join(lines) + "\n"


def _questions_markdown(questions: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 小问结构", ""]
    for question in questions:
        lines += [
            f"## {question['question_id']}",
            "",
            str(question["original_requirement"]),
            "",
            f"- 真正输出：{'；'.join(question['expected_output'])}",
            f"- 上游：{', '.join(question['upstream_questions']) or '无显式上游'}",
            f"- 基线：{'；'.join(question['baseline'])}",
            f"- 候选：{'；'.join(question['candidate_models'])}",
            f"- 验证：{'；'.join(question['validation'])}",
            f"- 支持状态：{question['current_skill_support']}",
            "",
        ]
    return "\n".join(lines)


def _sample_csv(sheets: Sequence[Mapping[str, Any]], key: str) -> str:
    output = io.StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["sheet_name", "row_number", "values_json"])
    import json

    for sheet in sheets:
        for index, values in enumerate(sheet.get(key, []), start=1):
            writer.writerow([sheet.get("sheet_name", ""), index, json.dumps(values, ensure_ascii=False)])
    return output.getvalue()


def _data_quality_markdown(relative_path: str, profile: Mapping[str, Any]) -> str:
    lines = [f"# 附件结构与数据质量：{relative_path}", ""]
    lines += [
        f"- 解析方法：{profile.get('parse_method', '')}",
        f"- 类型：{profile.get('kind', '')}",
        f"- 格式：{profile.get('format', '')}",
    ]
    for sheet in profile.get("sheets", []):
        lines += [
            "",
            f"## {sheet.get('sheet_name', '')}",
            "",
            f"- 行数（含表头）：{sheet.get('row_count', 0)}",
            f"- 数据行数：{sheet.get('data_row_count', 0)}",
            f"- 列数：{sheet.get('column_count', 0)}",
            f"- 缺失单元格：{sheet.get('missing_count', 0)}",
            f"- 缺失比例：{sheet.get('missing_ratio', 0):.6f}",
            f"- 重复数据行：{sheet.get('duplicate_rows', 0)}",
        ]
    warnings = profile.get("warnings", [])
    if warnings:
        lines += ["", "## 警告", ""] + [f"- {warning}" for warning in warnings]
    return "\n".join(lines) + "\n"


def slug(value: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "-", value).strip("-") or "item"
