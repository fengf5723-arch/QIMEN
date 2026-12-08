"""Build group-corrected historical assets for evidence-gated topic selection."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from typing import Any, Mapping, Sequence

from ..topic_selection import (
    analyze_topic,
    load_team_profile,
    rubric_contract,
    selection_metrics,
)
from .aggregate import write_candidates
from .competition import classify_competition_group, competition_group_evidence
from .indexing import tokenize
from .storage import utc_now, write_csv, write_json, write_jsonl, write_text


def build_topic_selection_assets(repo_root: Path) -> dict[str, Any]:
    """Migrate 129 problem records and generate analysis, candidates, and evals."""

    history_root = repo_root / "knowledge" / "cumcm-history"
    prior_policy_path = history_root / "competition-group-policy.json"
    prior_corrected = 0
    if prior_policy_path.is_file():
        prior_corrected = int(
            json.loads(prior_policy_path.read_text(encoding="utf-8")).get(
                "corrected_problem_records", 0
            )
        )
    problems, corrected = _migrate_problem_metadata(history_root)
    corrected = max(corrected, prior_corrected)
    group_counts = Counter(item["competition_group"] for item in problems)
    _write_group_audit(history_root, problems, corrected, group_counts)
    _refresh_indexes(history_root, problems, group_counts)
    write_candidates(history_root, problems)
    profile = load_team_profile(repo_root / "human" / "team-profile.yaml")
    ab_summary = _write_ab_analysis(history_root, problems)
    candidate_summary = _write_ab_candidates(history_root, problems, profile)
    eval_summary = _write_evaluations(repo_root, problems, profile)
    return {
        "status": "completed",
        "corrected_problem_records": corrected,
        "problem_count": len(problems),
        "competition_group_counts": dict(sorted(group_counts.items())),
        "ab_analysis": ab_summary,
        "candidates": candidate_summary,
        "evaluation": eval_summary,
    }


def refresh_ab_candidates(repo_root: Path) -> dict[str, Any]:
    """Refresh only the v0.7 candidate table without rewriting the corpus."""

    history_root = repo_root / "knowledge" / "cumcm-history"
    problems = [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted((history_root / "problems").glob("*/*/problem-metadata.json"))
    ]
    profile = load_team_profile(repo_root / "human" / "team-profile.yaml")
    return _write_ab_candidates(history_root, problems, profile)


def _migrate_problem_metadata(history_root: Path) -> tuple[list[dict[str, Any]], int]:
    problems: list[dict[str, Any]] = []
    corrected = 0
    for path in sorted((history_root / "problems").glob("*/*/problem-metadata.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        old_group = payload.get("competition_group")
        group = classify_competition_group(payload["year"], payload["problem_code"]).value
        evidence = competition_group_evidence(
            payload["year"], payload["problem_code"], payload.get("source_paths", [])
        )
        if old_group != group or payload.get("competition_group_evidence") != evidence:
            corrected += 1
        payload["competition_group"] = group
        payload["competition_group_evidence"] = evidence
        payload["v0_7_candidate_eligible"] = bool(
            payload.get("v0_7_candidate_eligible", True) and group == "undergraduate"
        )
        write_json(path, payload)
        evidence_path = path.with_name("evidence-map.json")
        if evidence_path.is_file():
            evidence_map = json.loads(evidence_path.read_text(encoding="utf-8"))
            evidence_map["competition_group_evidence"] = evidence
            write_json(evidence_path, evidence_map)
        difficulty_path = path.with_name("difficulty-assessment.json")
        if difficulty_path.is_file():
            difficulty = json.loads(difficulty_path.read_text(encoding="utf-8"))
            difficulty["candidate_eligible"] = payload["v0_7_candidate_eligible"]
            write_json(difficulty_path, difficulty)
        problems.append(payload)
    problems.sort(key=lambda item: (int(item["year"]), item["problem_code"]))
    return problems, corrected


def _write_group_audit(
    history_root: Path,
    problems: Sequence[Mapping[str, Any]],
    corrected: int,
    group_counts: Mapping[str, int],
) -> None:
    policy = {
        "policy_version": "1.0",
        "generated_at": utc_now(),
        "enum": ["undergraduate", "vocational_college", "historical_mixed", "unknown"],
        "rules": [
            {"years": "1992-1998", "A_B": "historical_mixed", "other": "unknown"},
            {"years": "1999-2018", "A_B": "undergraduate", "C_D": "vocational_college"},
            {"years": "2019-2025", "A_B_C": "undergraduate", "D_E": "vocational_college"},
        ],
        "corrected_problem_records": corrected,
        "group_counts": dict(sorted(group_counts.items())),
        "formal_undergraduate_ranking_rule": "competition_group == undergraduate",
        "failure_rule": "ambiguous years or codes remain unknown and cannot enter formal ranking",
    }
    write_json(history_root / "competition-group-policy.json", policy)
    write_csv(
        history_root / "competition-group-audit.csv",
        [
            {
                "problem_id": item["stable_id"],
                "year": item["year"],
                "problem_code": item["problem_code"],
                "competition_group": item["competition_group"],
                "rule_id": item["competition_group_evidence"]["rule_id"],
                "source_kind": item["competition_group_evidence"]["source_kind"],
                "source_path": item["competition_group_evidence"].get("source_path", ""),
            }
            for item in problems
        ],
    )


def _refresh_indexes(
    history_root: Path,
    problems: Sequence[Mapping[str, Any]],
    group_counts: Mapping[str, int],
) -> None:
    lookup = {
        (str(item["year"]), str(item["problem_code"])): (
            item["competition_group"], item["competition_group_evidence"]
        )
        for item in problems
    }
    index_root = history_root / "index"
    collections: dict[str, list[dict[str, Any]]] = {}
    for path in sorted(index_root.glob("*.jsonl")):
        rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
        for row in rows:
            key = (str(row.get("year", "")), str(row.get("problem_code", "")))
            group, evidence = lookup.get(
                key,
                (
                    classify_competition_group(*key).value if all(key) else "unknown",
                    competition_group_evidence(key[0], key[1], row.get("source_paths", [])),
                ),
            )
            row["competition_group"] = group
            row["competition_group_rule_id"] = evidence["rule_id"]
            row.pop("competition_group_evidence", None)
        write_jsonl(path, rows)
        collections[path.name] = rows
    searchable = []
    for name in ("problems.jsonl", "questions.jsonl", "attachments.jsonl"):
        searchable.extend(collections.get(name, []))
    inverted: dict[str, set[str]] = {}
    for row in searchable:
        haystack = " ".join(
            str(row.get(key, ""))
            for key in (
                "title", "summary", "tags", "year", "problem_code",
                "attachment_format", "support", "competition_group",
            )
        )
        for token in tokenize(haystack):
            inverted.setdefault(token, set()).add(row["stable_id"])
    write_json(
        index_root / "inverted-index.json",
        {key: sorted(value) for key, value in sorted(inverted.items())},
    )
    metadata_path = index_root / "index-metadata.json"
    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    metadata["generated_at"] = utc_now()
    metadata["index_version"] = "1.1"
    metadata["token_count"] = len(inverted)
    metadata["competition_group_counts"] = dict(sorted(group_counts.items()))
    metadata["competition_group_contract"] = "knowledge/cumcm-history/competition-group-policy.json"
    write_json(metadata_path, metadata)


def _write_ab_analysis(
    history_root: Path, problems: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    root = history_root / "ab-analysis"
    eligible = [
        item for item in problems
        if item["competition_group"] == "undergraduate" and item["problem_code"] in {"A", "B"}
    ]
    recent = [item for item in eligible if int(item["year"]) >= 2015]
    problem_rows = []
    question_rows = []
    coverage_rows = []
    for item in eligible:
        problem_rows.append(
            {
                "problem_id": item["stable_id"],
                "year": item["year"],
                "problem_code": item["problem_code"],
                "title": item["title"],
                "competition_group": item["competition_group"],
                "question_count": item["question_count"],
                "attachment_count": item["attachment_count"],
                "taxonomy_tags": item["taxonomy_tags"],
                "difficulty_score": item["difficulty_score"],
                "skill_support": item["overall_skill_support"],
                "risk_72h": item["competition_72h_risk"],
            }
        )
        question_path = history_root / "problems" / item["year"] / item["problem_code"] / "question-structure.json"
        for question in json.loads(question_path.read_text(encoding="utf-8")):
            question_rows.append(
                {
                    "problem_id": item["stable_id"],
                    "year": item["year"],
                    "problem_code": item["problem_code"],
                    "question_id": question["question_id"],
                    "objective": question["real_objective"],
                    "expected_output": question["expected_output"],
                    "taxonomy_tags": question["taxonomy_tags"],
                    "support": question["current_skill_support"],
                    "upstream_questions": question["upstream_questions"],
                }
            )
        coverage_rows.append(
            {
                "problem_id": item["stable_id"],
                "year": item["year"],
                "problem_code": item["problem_code"],
                "overall_support": item["overall_skill_support"],
                "fully_supported_parts": item["fully_supported_parts"],
                "partially_supported_parts": item["partially_supported_parts"],
                "unsupported_parts": item["unsupported_parts"],
                "requires_domain_expert": item["requires_domain_expert"],
            }
        )
    write_csv(root / "ab-problem-list.csv", problem_rows)
    write_csv(root / "ab-question-list.csv", question_rows)
    write_csv(root / "ab-skill-coverage.csv", coverage_rows)
    comparisons = []
    for code in ("A", "B"):
        subset = [item for item in eligible if item["problem_code"] == code]
        recent_subset = [item for item in recent if item["problem_code"] == code]
        tags = Counter(tag for item in subset for tag in item["taxonomy_tags"])
        support = Counter(item["overall_skill_support"] for item in subset)
        comparisons.append(
            {
                "problem_code": code,
                "undergraduate_problem_count": len(subset),
                "recent_2015_2025_count": len(recent_subset),
                "question_count": sum(int(item["question_count"]) for item in subset),
                "attachment_count": sum(int(item["attachment_count"]) for item in subset),
                "fully_supported": support["fully_supported"],
                "partially_supported": support["partially_supported"],
                "unsupported": support["unsupported"],
                "low_72h_risk": sum(item["competition_72h_risk"] == "low" for item in subset),
                "top_taxonomy_tags": [name for name, _ in tags.most_common(8)],
            }
        )
    write_csv(root / "a-vs-b-comparison.csv", comparisons)
    write_text(root / "a-vs-b-comparison.md", _comparison_markdown(comparisons))
    write_text(root / "a-topic-patterns.md", _pattern_markdown("A", eligible, recent))
    write_text(root / "b-topic-patterns.md", _pattern_markdown("B", eligible, recent))
    write_text(root / "recent-ab-trends.md", _recent_trends(recent))
    gaps = _gap_rows(eligible)
    write_csv(root / "ab-capability-gaps.csv", gaps)
    write_text(root / "ab-risk-report.md", _ab_risk_markdown(eligible, gaps))
    return {
        "problem_count": len(eligible),
        "a_count": sum(item["problem_code"] == "A" for item in eligible),
        "b_count": sum(item["problem_code"] == "B" for item in eligible),
        "question_count": len(question_rows),
        "recent_problem_count": len(recent),
        "support_counts": dict(Counter(item["overall_skill_support"] for item in eligible)),
    }


def _comparison_markdown(rows: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 本科A/B历史对照", "", "早于1999年的A/B属于分组前历史题，不计入本科正式样本。", "", "|题型|题目|2015–2025|小问|附件|完全支持|部分支持|不支持|", "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for row in rows:
        lines.append(f"|{row['problem_code']}|{row['undergraduate_problem_count']}|{row['recent_2015_2025_count']}|{row['question_count']}|{row['attachment_count']}|{row['fully_supported']}|{row['partially_supported']}|{row['unsupported']}|")
    return "\n".join(lines) + "\n"


def _pattern_markdown(
    code: str, eligible: Sequence[Mapping[str, Any]], recent: Sequence[Mapping[str, Any]]
) -> str:
    subset = [item for item in eligible if item["problem_code"] == code]
    recent_subset = [item for item in recent if item["problem_code"] == code]
    tags = Counter(tag for item in subset for tag in item["taxonomy_tags"])
    recent_tags = Counter(tag for item in recent_subset for tag in item["taxonomy_tags"])
    lines = [f"# 本科{code}题历史模式", "", f"正式本科样本：{len(subset)}题；2015–2025重点样本：{len(recent_subset)}题。", "", "## 全期高频任务", ""]
    lines += [f"- {tag}：{count}" for tag, count in tags.most_common(12)]
    lines += ["", "## 2015–2025高频任务", ""]
    lines += [f"- {tag}：{count}" for tag, count in recent_tags.most_common(12)]
    lines += ["", "## 选题含义", "", "历史频率只用于识别工作量与能力缺口，不证明某模型适用于新题，也不代表奖项概率。", ""]
    return "\n".join(lines)


def _recent_trends(recent: Sequence[Mapping[str, Any]]) -> str:
    lines = ["# 2015–2025本科A/B趋势", "", "只基于官方题面与附件审计，不使用论文、答案、讲评或奖项。", ""]
    for year in range(2015, 2026):
        year_items = [item for item in recent if int(item["year"]) == year]
        if not year_items:
            continue
        lines += [f"## {year}", ""]
        for item in sorted(year_items, key=lambda value: value["problem_code"]):
            lines.append(f"- {item['problem_code']}题 {item['title']}：{'、'.join(item['taxonomy_tags'])}；Skill={item['overall_skill_support']}；72h={item['competition_72h_risk']}。")
        lines.append("")
    return "\n".join(lines)


def _gap_rows(eligible: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    counter: Counter[tuple[str, str]] = Counter()
    examples: dict[tuple[str, str], list[str]] = {}
    for item in eligible:
        for status, key in (("partial", "partially_supported_parts"), ("unsupported", "unsupported_parts")):
            for gap in item[key]:
                pair = (status, str(gap))
                counter[pair] += 1
                examples.setdefault(pair, []).append(item["stable_id"])
    rows = []
    for (status, gap), count in counter.most_common():
        rows.append({"status": status, "capability_gap": gap, "problem_count": count, "examples": examples[(status, gap)][:8]})
    return rows


def _ab_risk_markdown(
    eligible: Sequence[Mapping[str, Any]], gaps: Sequence[Mapping[str, Any]]
) -> str:
    high = [item for item in eligible if item["competition_72h_risk"] == "high"]
    unsupported = [item for item in eligible if item["overall_skill_support"] == "unsupported"]
    lines = ["# 本科A/B风险报告", "", f"- 正式本科A/B：{len(eligible)}题", f"- 72小时高风险：{len(high)}题", f"- 当前不支持：{len(unsupported)}题", "", "## 主要能力缺口", ""]
    lines += [f"- [{item['status']}] {item['capability_gap']}：{item['problem_count']}题" for item in gaps[:15]]
    lines += ["", "## 门禁", "", "复杂PDE/专业软件、核心附件缺失、作者无法解释、无基线或无验证时不得仅凭总分进入推荐。", ""]
    return "\n".join(lines)


def _write_ab_candidates(
    history_root: Path,
    problems: Sequence[Mapping[str, Any]],
    profile: Mapping[str, Any],
) -> dict[str, Any]:
    recent = [
        item for item in problems
        if item["competition_group"] == "undergraduate"
        and item["problem_code"] in {"A", "B", "C"}
        and int(item["year"]) >= 2015
    ]
    selection_mode = "training"
    analyzed = []
    for item in recent:
        analysis = analyze_topic(item, profile)
        analysis.update(selection_metrics(analysis, selection_mode))
        analyzed.append((analysis, item))
    selections: list[tuple[str, dict[str, Any], Mapping[str, Any]]] = []
    quotas = (("A", 3), ("B", 3), ("C", 2))
    for code, count in quotas:
        subset = [(analysis, item) for analysis, item in analyzed if item["problem_code"] == code]
        subset.sort(
            key=lambda pair: (
                -float(pair[0]["selection_score"]),
                -float(pair[0]["readiness_score"]),
                -int(pair[1]["year"]),
            )
        )
        selections.extend(("training证据排序", analysis, item) for analysis, item in subset[:count])
    selections.sort(
        key=lambda row: (
            -float(row[1]["selection_score"]),
            -float(row[1]["readiness_score"]),
            -int(row[2]["year"]),
            row[2]["problem_code"],
        )
    )
    rows = []
    for index, (scope, analysis, item) in enumerate(selections, 1):
        rows.append(
            {
                "overall_order": index,
                "recommendation_scope": scope,
                "year": item["year"],
                "problem_code": item["problem_code"],
                "title": item["title"],
                "competition_group": item["competition_group"],
                "selection_mode": selection_mode,
                "selection_score": analysis["selection_score"],
                "problem_code_bias": 0,
                "readiness_score": analysis["readiness_score"],
                "readiness_level": analysis["readiness_level"],
                "completion_risk": analysis["completion_risk"],
                "author_fit": analysis["author_fit"],
                "system_fit": analysis["system_fit"],
                "fallback_quality": analysis["fallback_quality"],
                "primary_tasks": item["taxonomy_tags"],
                "primary_risks": analysis["risks"],
                "author_confirmation_required": True,
                "problem_solved": False,
            }
        )
    write_csv(history_root / "v0.7.0-ab-candidates.csv", rows)
    lines = ["# v0.7.0本科A/B实战候选", "", "> training模式纯证据排序；题号偏置为0，不自动确认、不求解、不预测奖项。", ""]
    for row in rows:
        lines += [f"## {row['overall_order']}：{row['year']}-{row['problem_code']} {row['title']}", "", f"- 模式选择分：{row['selection_score']}（{row['selection_mode']}）", f"- 准备度/门禁：{row['readiness_score']} / {row['readiness_level']}", f"- 完成风险：{row['completion_risk']}", f"- 作者/系统匹配：{row['author_fit']}/{row['system_fit']}", f"- 风险：{'、'.join(row['primary_risks']) if row['primary_risks'] else '无阻断项'}", ""]
    write_text(history_root / "v0.7.0-ab-candidates.md", "\n".join(lines))
    return {
        "count": len(rows),
        "a_count": sum(row["problem_code"] == "A" for row in rows),
        "b_count": sum(row["problem_code"] == "B" for row in rows),
        "c_count": sum(row["problem_code"] == "C" for row in rows),
        "a_top3": [f"{row['year']}-{row['problem_code']}" for row in rows if row["problem_code"] == "A"],
        "b_top3": [f"{row['year']}-{row['problem_code']}" for row in rows if row["problem_code"] == "B"],
        "c_fallback": [f"{row['year']}-{row['problem_code']}" for row in rows if row["problem_code"] == "C"],
    }


def _write_evaluations(
    repo_root: Path,
    problems: Sequence[Mapping[str, Any]],
    profile: Mapping[str, Any],
) -> dict[str, Any]:
    root = repo_root / "evals" / "topic-selection"
    fixtures = root / "fixtures"
    expected_root = root / "expected"
    results = root / "results"
    lookup = {item["stable_id"]: item for item in problems}
    case_ids = [
        "CUMCM-2025-A", "CUMCM-2024-A", "CUMCM-2023-A", "CUMCM-2020-A", "CUMCM-2019-A",
        "CUMCM-2025-B", "CUMCM-2024-B", "CUMCM-2023-B", "CUMCM-2022-B", "CUMCM-2019-B",
        "CUMCM-2025-C", "CUMCM-2024-C", "CUMCM-2023-C",
        "CUMCM-2025-D", "CUMCM-2025-E", "CUMCM-1992-A", "CUMCM-1998-B",
    ]
    write_json(root / "rubric.yaml", rubric_contract())
    result_rows = []
    for index, problem_id in enumerate(case_ids, 1):
        item = dict(lookup[problem_id])
        fixture_id = f"TS-{index:02d}-{problem_id}"
        item["fixture_id"] = fixture_id
        item["input_boundary"] = "official_problem_and_attachment_metadata_only"
        item["papers_answers_awards_used"] = False
        write_json(fixtures / f"{fixture_id}.json", item)
        expected_gate = item["competition_group"] == "undergraduate" and item["problem_code"] in {"A", "B", "C"}
        expected = {
            "fixture_id": fixture_id,
            "expected_problem_code": item["problem_code"],
            "expected_group_gate": expected_gate,
            "expected_group": item["competition_group"],
            "topic_confirmed": False,
            "award_probability_estimated": False,
        }
        write_json(expected_root / f"{fixture_id}.json", expected)
        analysis = analyze_topic(item, profile)
        checks = {
            "problem_code": analysis["problem_code"] == expected["expected_problem_code"],
            "group_gate": analysis["group_gate"]["passed"] == expected_gate,
            "group": analysis["competition_group"] == expected["expected_group"],
            "no_auto_confirmation": analysis["honesty_boundary"]["topic_confirmed"] is False,
            "no_award_probability": analysis["honesty_boundary"]["award_probability_estimated"] is False,
            "score_range": 0 <= analysis["readiness_score"] <= 100,
        }
        result_rows.append(
            {
                "fixture_id": fixture_id,
                "problem_id": problem_id,
                "problem_code": item["problem_code"],
                "expected_group_gate": expected_gate,
                "actual_group_gate": analysis["group_gate"]["passed"],
                "readiness_score": analysis["readiness_score"],
                "readiness_level": analysis["readiness_level"],
                "checks": checks,
                "passed": all(checks.values()),
            }
        )
    failures = [row for row in result_rows if not row["passed"]]
    summary = {
        "status": "passed" if not failures else "failed",
        "case_count": len(result_rows),
        "passed": len(result_rows) - len(failures),
        "failed": len(failures),
        "scoring_errors": sum(not row["checks"]["score_range"] for row in result_rows),
        "category_counts": {"A": 5, "B": 5, "C": 3, "negative_group": 2, "early_unclear": 2},
        "papers_answers_awards_used": False,
        "cases": result_rows,
    }
    write_json(results / "summary.json", summary)
    lines = ["# 选题历史回测", "", f"- 案例：{summary['case_count']}", f"- 通过/失败：{summary['passed']}/{summary['failed']}", f"- 评分范围错误：{summary['scoring_errors']}", "- 论文、答案、讲评、奖项：未使用", "", "|案例|题目|组别门禁|准备度|等级|结果|", "|---|---|---|---:|---|---|"]
    for row in result_rows:
        lines.append(f"|{row['fixture_id']}|{row['problem_id']}|{row['actual_group_gate']}|{row['readiness_score']}|{row['readiness_level']}|{'通过' if row['passed'] else '失败'}|")
    write_text(results / "report.md", "\n".join(lines) + "\n")
    return {key: summary[key] for key in ("status", "case_count", "passed", "failed", "scoring_errors", "category_counts")}
