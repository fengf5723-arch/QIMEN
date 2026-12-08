from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any, Mapping, Sequence

from .contamination import (
    ContaminationAudit,
    RetrievalMode,
    apply_contamination_policy,
    normalize_problem_id,
)
from .storage import stable_id, utc_now, write_json, write_jsonl, write_text


INDEX_FILES = (
    "problems.jsonl",
    "questions.jsonl",
    "attachments.jsonl",
    "methods.jsonl",
    "baselines.jsonl",
    "validation.jsonl",
    "risks.jsonl",
    "fields.jsonl",
    "skill-coverage.jsonl",
    "inverted-index.json",
    "index-metadata.json",
    "README.md",
)


def build_indexes(
    knowledge_root: Path,
    problems: Sequence[Mapping[str, Any]],
    attachments: Sequence[Mapping[str, Any]],
    coverage: Mapping[str, Mapping[str, Any]],
) -> list[Path]:
    root = knowledge_root / "index"
    root.mkdir(parents=True, exist_ok=True)
    problem_rows = [_problem_record(problem) for problem in problems]
    question_rows = [
        _question_record(problem, question)
        for problem in problems
        for question in problem["questions"]
    ]
    attachment_rows = [_attachment_record(item) for item in attachments]
    method_rows = _facet_rows(problems, "candidate_models", "method")
    baseline_rows = _facet_rows(problems, "baseline_methods", "baseline")
    validation_rows = _facet_rows(problems, "validation_methods", "validation")
    risk_rows = _risk_rows(problems)
    field_rows = _facet_rows(problems, "field_tags", "field")
    skill_rows = _skill_rows(problems, coverage)
    collections = {
        "problems.jsonl": problem_rows,
        "questions.jsonl": question_rows,
        "attachments.jsonl": attachment_rows,
        "methods.jsonl": method_rows,
        "baselines.jsonl": baseline_rows,
        "validation.jsonl": validation_rows,
        "risks.jsonl": risk_rows,
        "fields.jsonl": field_rows,
        "skill-coverage.jsonl": skill_rows,
    }
    for name, rows in collections.items():
        write_jsonl(root / name, rows)
    searchable = problem_rows + question_rows + attachment_rows
    inverted: dict[str, set[str]] = defaultdict(set)
    for row in searchable:
        haystack = " ".join(
            str(row.get(key, ""))
            for key in ("title", "summary", "tags", "year", "problem_code", "attachment_format", "support")
        )
        for token in tokenize(haystack):
            inverted[token].add(row["stable_id"])
    write_json(root / "inverted-index.json", {key: sorted(value) for key, value in sorted(inverted.items())})
    metadata = {
        "generated_at": utc_now(),
        "index_version": "1.0",
        "record_counts": {name: len(rows) for name, rows in collections.items()},
        "searchable_record_count": len(searchable),
        "token_count": len(inverted),
        "source": "structured CUMCM historical problem metadata and official attachment profiles",
        "semantic_model_used": False,
    }
    write_json(root / "index-metadata.json", metadata)
    write_text(root / "README.md", _readme(metadata))
    return [root / name for name in INDEX_FILES]


def search_index(
    index_root: Path,
    query: str = "",
    year: str = "",
    tag: str = "",
    support: str = "",
    problem_code: str = "",
    limit: int = 20,
    retrieval_mode: RetrievalMode | str = RetrievalMode.ASSISTED_COMPETITION,
    holdout_problem: str = "",
) -> list[dict[str, Any]]:
    """Search the local corpus under an explicit contamination policy."""

    audit = search_index_with_audit(
        index_root,
        query=query,
        year=year,
        tag=tag,
        support=support,
        problem_code=problem_code,
        limit=limit,
        retrieval_mode=retrieval_mode,
        holdout_problem=holdout_problem,
    )
    return list(audit.allowed)


def search_index_with_audit(
    index_root: Path,
    query: str = "",
    year: str = "",
    tag: str = "",
    support: str = "",
    problem_code: str = "",
    limit: int = 20,
    retrieval_mode: RetrievalMode | str = RetrievalMode.ASSISTED_COMPETITION,
    holdout_problem: str = "",
) -> ContaminationAudit:
    """Return allowed rows plus evidence for every clean-holdout block."""

    if type(limit) is not int or limit < 1:
        raise ValueError("limit must be a positive integer")
    rows = []
    for name in ("problems.jsonl", "questions.jsonl", "attachments.jsonl"):
        path = index_root / name
        if not path.is_file():
            continue
        rows.extend(
            _history_retrieval_metadata(json.loads(line))
            for line in path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    query_tokens = tokenize(query)
    results: list[tuple[int, dict[str, Any]]] = []
    for row in rows:
        if year and str(row.get("year", "")) != str(year):
            continue
        if problem_code and str(row.get("problem_code", "")).upper() != problem_code.upper():
            continue
        if tag and tag.lower() not in " ".join(row.get("tags", [])).lower():
            continue
        if support and row.get("support", "") != support:
            continue
        haystack_tokens = Counter(tokenize(json.dumps(row, ensure_ascii=False)))
        score = sum(haystack_tokens.get(token, 0) for token in query_tokens)
        if query_tokens and score == 0:
            continue
        results.append((score, row))
    ordered = [
        row
        for _, row in sorted(
            results, key=lambda item: (-item[0], item[1]["stable_id"])
        )
    ]
    audit = apply_contamination_policy(
        ordered,
        mode=retrieval_mode,
        holdout_problem=holdout_problem,
    )
    return ContaminationAudit(
        mode=audit.mode,
        holdout_problem=audit.holdout_problem,
        allowed=tuple(audit.allowed[:limit]),
        blocked=audit.blocked,
        contamination_risk=audit.contamination_risk,
        clean_holdout_eligible=audit.clean_holdout_eligible,
    )


def _history_retrieval_metadata(row: Mapping[str, Any]) -> dict[str, Any]:
    """Decorate older index versions without rewriting the frozen corpus."""

    decorated = dict(row)
    source_problem = normalize_problem_id(
        f"{decorated.get('year', '')}{decorated.get('problem_code', '')}"
    )
    decorated.setdefault("source_type", "HISTORICAL_CUMCM")
    decorated.setdefault("source_problem", source_problem)
    decorated.setdefault("same_problem_holdout_allowed", False)
    return decorated


def tokenize(text: str) -> list[str]:
    lowered = text.lower()
    tokens = re.findall(r"[a-z0-9_+-]{2,}|[\u4e00-\u9fff]{2,}", lowered)
    result: list[str] = []
    for token in tokens:
        if re.fullmatch(r"[\u4e00-\u9fff]+", token):
            result.append(token)
            result.extend(token[index : index + 2] for index in range(len(token) - 1))
        else:
            result.append(token)
    return list(dict.fromkeys(result))


def _base(problem: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "year": problem["year"],
        "problem_code": problem["problem_code"],
        "title": problem["title"],
        "competition_group": problem["competition_group"],
        "competition_group_rule_id": problem.get("competition_group_evidence", {}).get(
            "rule_id", "CUMCM-GROUP-UNKNOWN"
        ),
        "tags": problem["taxonomy_tags"],
        "source_paths": problem["source_paths"],
        "evidence_paths": [
            f"knowledge/cumcm-history/problems/{problem['year']}/{problem['problem_code']}/evidence-map.json"
        ],
        "source_type": "HISTORICAL_CUMCM",
        "source_problem": f"CUMCM-{problem['year']}-{problem['problem_code']}",
        "same_problem_holdout_allowed": False,
    }


def _problem_record(problem: Mapping[str, Any]) -> dict[str, Any]:
    row = _base(problem)
    row.update(
        {
            "stable_id": problem["stable_id"],
            "record_type": "problem",
            "question_id": "",
            "summary": problem["real_world_background"],
            "fields": problem["field_tags"],
            "data_types": problem["data_types"],
            "attachment_formats": problem.get("attachment_formats", []),
            "baselines": problem["baseline_methods"],
            "candidate_models": problem["candidate_models"],
            "validation": problem["validation_methods"],
            "risks": [problem["low_award_risk"], problem["model_piling_risk"]],
            "support": problem["overall_skill_support"],
            "difficulty": problem["difficulty_score"],
            "cross_question_structure": bool(problem["dependency_edges"]),
        }
    )
    return row


def _question_record(problem: Mapping[str, Any], question: Mapping[str, Any]) -> dict[str, Any]:
    row = _base(problem)
    row.update(
        {
            "stable_id": question["question_id"],
            "record_type": "question",
            "question_id": question["question_id"],
            "summary": question["real_objective"],
            "tags": question["taxonomy_tags"],
            "baselines": question["baseline"],
            "candidate_models": question["candidate_models"],
            "validation": question["validation"],
            "risks": question["risks"],
            "support": question["current_skill_support"],
            "upstream_questions": question["upstream_questions"],
        }
    )
    return row


def _attachment_record(item: Mapping[str, Any]) -> dict[str, Any]:
    profile = item.get("profile", {})
    return {
        "stable_id": item["attachment_id"],
        "record_type": "attachment",
        "year": item["year"],
        "problem_code": item.get("problem_code", ""),
        "question_id": item.get("related_question", ""),
        "title": item["file_name"],
        "tags": [profile.get("kind", item.get("document_type", ""))],
        "source_paths": [item["relative_path"]],
        "summary": f"{profile.get('kind', '')} rows={profile.get('row_count', 0)} columns={profile.get('column_count', 0)}",
        "evidence_paths": [item.get("profile_path", "")],
        "attachment_format": item["extension"].lstrip("."),
        "support": "fully_supported" if profile.get("kind") in {"workbook", "delimited_table", "text"} else "partially_supported",
        "source_type": "HISTORICAL_CUMCM",
        "source_problem": normalize_problem_id(
            f"{item['year']}{item.get('problem_code', '')}"
        ),
        "same_problem_holdout_allowed": False,
    }


def _facet_rows(problems: Sequence[Mapping[str, Any]], key: str, facet: str) -> list[dict[str, Any]]:
    rows = []
    for problem in problems:
        for value in problem.get(key, []):
            row = _base(problem)
            row.update(
                {
                    "stable_id": stable_id(problem["stable_id"], facet, value, prefix=f"{facet.upper()}-"),
                    "record_type": facet,
                    "question_id": "",
                    "summary": str(value),
                    facet: value,
                }
            )
            rows.append(row)
    return rows


def _risk_rows(problems: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for problem in problems:
        risks = [problem["low_award_risk"], problem["model_piling_risk"], *problem["data_leakage_risks"], *problem["wrong_assumption_risks"]]
        for risk in risks:
            row = _base(problem)
            row.update(
                {
                    "stable_id": stable_id(problem["stable_id"], "risk", risk, prefix="RISK-"),
                    "record_type": "risk",
                    "question_id": "",
                    "summary": risk,
                    "risk": risk,
                }
            )
            rows.append(row)
    return rows


def _skill_rows(problems: Sequence[Mapping[str, Any]], coverage: Mapping[str, Mapping[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for problem in problems:
        for dimension, item in coverage.get(problem["stable_id"], {}).items():
            row = _base(problem)
            row.update(
                {
                    "stable_id": stable_id(problem["stable_id"], dimension, prefix="SKILL-"),
                    "record_type": "skill_coverage",
                    "question_id": "",
                    "summary": item.get("reason", ""),
                    "dimension": dimension,
                    "support": item.get("status", ""),
                    "missing_component": item.get("missing_component", ""),
                }
            )
            rows.append(row)
    return rows


def _readme(metadata: Mapping[str, Any]) -> str:
    return f"""# CUMCM 历年赛题本地索引

索引来自结构化题面和官方附件审计，不包含论文、答案、讲评或未经运行的最终结果。

```powershell
python scripts/search_cumcm_history.py --year 2023
python scripts/search_cumcm_history.py --tag optimization
python scripts/search_cumcm_history.py --query "时间序列 预测 优化"
python scripts/search_cumcm_history.py --support partially_supported
```

- 可检索记录：{metadata['searchable_record_count']}
- 倒排词元：{metadata['token_count']}
- 未安装或下载大型语义模型。
"""
