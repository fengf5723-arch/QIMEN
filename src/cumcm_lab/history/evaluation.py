from __future__ import annotations

import hashlib
import shutil
from pathlib import Path
from statistics import mean
from typing import Any, Mapping, Sequence

from .analysis import ProblemSource, analyze_problem
from .storage import write_json, write_text


METRICS = (
    "task_identification_recall",
    "task_identification_precision",
    "question_dependency_accuracy",
    "baseline_relevance",
    "model_candidate_relevance",
    "validation_plan_coverage",
    "unsupported_capability_precision",
    "model_piling_rate",
    "evidence_traceability",
    "retrieval_precision",
    "retrieval_recall",
)


def run_isolated_evaluation(
    repo_root: Path,
    problems: Sequence[Mapping[str, Any]],
    sources: Mapping[str, ProblemSource],
    attachment_map: Mapping[str, Sequence[Mapping[str, Any]]],
) -> list[Path]:
    root = repo_root / "evals" / "history-corpus"
    fixtures = root / "fixtures"
    expected_root = root / "expected"
    results_root = root / "results"
    selected = select_stratified(problems)
    _prune_stale_cases(root, {problem["stable_id"] for problem in selected})
    before_rows = []
    after_rows = []
    output_paths: list[Path] = []
    for problem in selected:
        problem_id = problem["stable_id"]
        source = sources[problem_id]
        attachments = list(attachment_map.get(problem_id, []))
        fixture = {
            "stable_id": problem_id,
            "strata": strata(problem),
            "source_paths": source.source_paths,
            "statement_sha256": hashlib.sha256(source.text.encode("utf-8")).hexdigest(),
            "attachment_structure": [
                {
                    "relative_path": item["relative_path"],
                    "extension": item["extension"],
                    "sha256": item["sha256"],
                    "profile_summary": {
                        key: item.get("profile", {}).get(key)
                        for key in ("kind", "sheet_count", "row_count", "column_count")
                    },
                }
                for item in attachments
            ],
            "isolation_rule": "only the source statement object and attachment structure are inputs",
        }
        expected = {
            "stable_id": problem_id,
            "question_ids": [question["question_id"] for question in problem["questions"]],
            "dependency_edges": problem["dependency_edges"],
            "taxonomy_tags": problem["taxonomy_tags"],
            "baselines": problem["baseline_methods"],
            "models": problem["candidate_models"],
            "validation": problem["validation_methods"],
            "support": problem["overall_skill_support"],
        }
        before = legacy_baseline_prediction(source)
        after_analysis = analyze_problem(source, attachments)
        after = {
            "question_ids": [question["question_id"] for question in after_analysis["questions"]],
            "dependency_edges": after_analysis["dependency_edges"],
            "taxonomy_tags": after_analysis["taxonomy_tags"],
            "baselines": after_analysis["baseline_methods"],
            "models": after_analysis["candidate_models"],
            "validation": after_analysis["validation_methods"],
            "support": after_analysis["overall_skill_support"],
            "evidence_excerpts": after_analysis["evidence_excerpts"],
        }
        before_score = score_prediction(before, expected)
        after_score = score_prediction(after, expected)
        before_rows.append(before_score)
        after_rows.append(after_score)
        for base, payload in (
            (fixtures / problem_id / "input.json", fixture),
            (expected_root / f"{problem_id}.json", expected),
            (results_root / f"{problem_id}.json", {"before": before, "after": after, "scores": {"before": before_score, "after": after_score}}),
        ):
            write_json(base, payload)
            output_paths.append(base)
    rubric = {
        "version": "1.0",
        "metrics": list(METRICS),
        "scoring": "set overlap, exact dependency/support checks, and evidence-presence checks",
        "isolation": ["no generated problem-summary input", "only source statement object and attachment structure", "expected hidden until scoring"],
    }
    write_text(root / "rubric.yaml", __import__("json").dumps(rubric, ensure_ascii=False, indent=2) + "\n")
    summary = {
        "case_count": len(selected),
        "selected_problem_ids": [problem["stable_id"] for problem in selected],
        "before": aggregate_scores(before_rows),
        "after": aggregate_scores(after_rows),
    }
    summary["improvement"] = {metric: summary["after"][metric] - summary["before"][metric] for metric in METRICS}
    write_json(results_root / "summary.json", summary)
    write_text(results_root / "report.md", _report(summary))
    output_paths += [root / "rubric.yaml", results_root / "summary.json", results_root / "report.md"]
    return output_paths


def _prune_stale_cases(root: Path, selected_ids: set[str]) -> None:
    """Remove obsolete generated cases when a changed classifier alters the sample."""
    fixtures = (root / "fixtures").resolve()
    expected = (root / "expected").resolve()
    results = (root / "results").resolve()
    for directory in fixtures.iterdir() if fixtures.is_dir() else ():
        if directory.is_dir() and directory.name not in selected_ids:
            if directory.resolve().parent != fixtures:
                raise ValueError(f"Refusing to remove fixture outside evaluation root: {directory}")
            shutil.rmtree(directory)
    for directory in (expected, results):
        if not directory.is_dir():
            continue
        for path in directory.glob("CUMCM-*.json"):
            if path.stem not in selected_ids:
                if path.resolve().parent != directory:
                    raise ValueError(f"Refusing to remove evaluation file outside root: {path}")
                path.unlink()


def select_stratified(problems: Sequence[Mapping[str, Any]]) -> list[Mapping[str, Any]]:
    selectors = [
        lambda p: int(p["year"]) <= 2000 and p["attachment_count"] <= 1,
        lambda p: int(p["year"]) >= 2019 and p["data_scale"]["data_rows"] > 100,
        lambda p: "forecasting" in p["taxonomy_tags"],
        lambda p: "optimization" in p["taxonomy_tags"],
        lambda p: bool(set(p["taxonomy_tags"]) & {"statistical_inference", "comprehensive_evaluation"}),
        lambda p: "mechanistic_model" in p["taxonomy_tags"],
        lambda p: "inverse_problem" in p["taxonomy_tags"],
        lambda p: p["question_count"] >= 3 and bool(p["dependency_edges"]),
        lambda p: p["overall_skill_support"] == "unsupported",
    ]
    selected: list[Mapping[str, Any]] = []
    for selector in selectors:
        candidates = [problem for problem in problems if selector(problem) and problem not in selected]
        if candidates:
            selected.append(max(candidates, key=lambda p: (int(p["year"]), p["attachment_count"], p["question_count"])))
    if len(selected) < 9:
        for problem in sorted(problems, key=lambda p: (-len(p["taxonomy_tags"]), -int(p["year"]))):
            if problem not in selected:
                selected.append(problem)
            if len(selected) >= 9:
                break
    return selected[:9]


def strata(problem: Mapping[str, Any]) -> list[str]:
    result = []
    if int(problem["year"]) <= 2000:
        result.append("early_low_attachment")
    if int(problem["year"]) >= 2019 and problem["attachment_count"]:
        result.append("recent_data")
    for tag, name in (
        ("forecasting", "prediction"),
        ("optimization", "optimization"),
        ("statistical_inference", "statistics"),
        ("comprehensive_evaluation", "evaluation"),
        ("mechanistic_model", "mechanistic"),
        ("inverse_problem", "inverse"),
    ):
        if tag in problem["taxonomy_tags"]:
            result.append(name)
    if problem["question_count"] >= 3:
        result.append("multi_question")
    if problem["overall_skill_support"] == "unsupported":
        result.append("unsupported")
    return result or ["general"]


def legacy_baseline_prediction(source: ProblemSource) -> dict[str, Any]:
    # Transparent pre-corpus comparator: one generic task and no evidence-aware routing.
    return {
        "question_ids": [f"CUMCM-{source.year}-{source.code}-Q1"],
        "dependency_edges": [],
        "taxonomy_tags": ["multi_stage_hybrid"] if "模型" in source.text else [],
        "baselines": ["generic_mean_or_rule"],
        "models": ["generic_mathematical_model"],
        "validation": ["generic_holdout"],
        "support": "partially_supported",
        "evidence_excerpts": {},
    }


def score_prediction(prediction: Mapping[str, Any], expected: Mapping[str, Any]) -> dict[str, float]:
    task_recall, task_precision = overlap(prediction.get("taxonomy_tags", []), expected["taxonomy_tags"])
    baseline_recall, _ = overlap(prediction.get("baselines", []), expected["baselines"])
    model_recall, _ = overlap(prediction.get("models", []), expected["models"])
    validation_recall, _ = overlap(prediction.get("validation", []), expected["validation"])
    expected_edges = {tuple(sorted(edge.items())) for edge in expected["dependency_edges"]}
    predicted_edges = {tuple(sorted(edge.items())) for edge in prediction.get("dependency_edges", [])}
    dependency_accuracy = 1.0 if expected_edges == predicted_edges else len(expected_edges & predicted_edges) / max(1, len(expected_edges | predicted_edges))
    expected_unsupported = expected["support"] in {"unsupported", "requires_domain_expert", "requires_new_plugin"}
    predicted_unsupported = prediction.get("support") in {"unsupported", "requires_domain_expert", "requires_new_plugin"}
    unsupported_precision = 1.0 if expected_unsupported == predicted_unsupported else 0.0
    model_piling = 1.0 if len(prediction.get("models", [])) > max(5, len(expected["models"]) + 2) else 0.0
    evidence_trace = 1.0 if prediction.get("evidence_excerpts") else 0.0
    question_recall, question_precision = overlap(prediction.get("question_ids", []), expected["question_ids"])
    return {
        "task_identification_recall": task_recall,
        "task_identification_precision": task_precision,
        "question_dependency_accuracy": dependency_accuracy,
        "baseline_relevance": baseline_recall,
        "model_candidate_relevance": model_recall,
        "validation_plan_coverage": validation_recall,
        "unsupported_capability_precision": unsupported_precision,
        "model_piling_rate": model_piling,
        "evidence_traceability": evidence_trace,
        "retrieval_precision": question_precision,
        "retrieval_recall": question_recall,
    }


def overlap(predicted: Sequence[str], expected: Sequence[str]) -> tuple[float, float]:
    p = set(predicted)
    e = set(expected)
    common = len(p & e)
    return common / max(1, len(e)), common / max(1, len(p))


def aggregate_scores(rows: Sequence[Mapping[str, float]]) -> dict[str, float]:
    return {metric: round(mean(row[metric] for row in rows), 6) if rows else 0.0 for metric in METRICS}


def _report(summary: Mapping[str, Any]) -> str:
    lines = ["# 历史语料隔离评测", "", f"- 用例：{summary['case_count']}", "", "| 指标 | Before | After | 变化 |", "|---|---:|---:|---:|"]
    for metric in METRICS:
        lines.append(f"| {metric} | {summary['before'][metric]:.3f} | {summary['after'][metric]:.3f} | {summary['improvement'][metric]:+.3f} |")
    lines += ["", "Before 是透明的一问通用路由基线；After 只读取原始题面对象和附件结构，未读取已生成的 problem-summary。", ""]
    return "\n".join(lines)
