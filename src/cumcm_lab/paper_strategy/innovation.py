"""Innovation evidence validation without algorithm-name inflation."""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from .config import atomic_write_text, load_json_object


INNOVATION_STATUSES = {
    "candidate",
    "unsupported",
    "supported",
    "author_confirmed",
    "selected_for_paper",
    "rejected",
}
REQUIRED_FIELDS = (
    "innovation_id",
    "question_id",
    "baseline_problem",
    "proposed_change",
    "reasoning_source",
    "baseline_experiment",
    "comparison_experiment",
    "metric_before",
    "metric_after",
    "measured_gain",
    "tradeoff",
    "applicability",
    "author_confirmed",
    "status",
)


def validate_innovation(value: dict[str, Any]) -> tuple[bool, list[str]]:
    errors = [field for field in REQUIRED_FIELDS if field not in value]
    if value.get("status") not in INNOVATION_STATUSES:
        errors.append("status")
    evidence_fields = (
        "baseline_problem",
        "proposed_change",
        "baseline_experiment",
        "comparison_experiment",
        "metric_before",
        "metric_after",
        "measured_gain",
        "tradeoff",
        "applicability",
    )
    supported = not any(value.get(field) in (None, "") for field in evidence_fields)
    selected = value.get("status") == "selected_for_paper"
    if selected and (not supported or value.get("author_confirmed") is not True):
        errors.append("selected_without_evidence_or_author_confirmation")
    return not errors, errors


def load_innovations(project: Path, question_id: str) -> tuple[list[dict[str, Any]], bool]:
    path = project / "human" / "innovations" / f"{question_id}.yaml"
    if not path.is_file():
        return [], False
    payload = load_json_object(path)
    values = payload.get("innovations", [])
    if not isinstance(values, list) or not all(isinstance(item, dict) for item in values):
        raise ValueError(f"{path} innovations must be an object array.")
    return list(values), bool(payload.get("no_verifiable_innovation", False))


def classify_innovations(
    innovations: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    accepted: list[dict[str, Any]] = []
    rejected: list[dict[str, Any]] = []
    for item in innovations:
        valid, errors = validate_innovation(item)
        if valid and item.get("status") == "selected_for_paper":
            accepted.append(item)
        else:
            copy = dict(item)
            copy["validation_errors"] = errors or ["not_selected_for_paper"]
            rejected.append(copy)
    return accepted, rejected


def write_innovation_evidence(
    project: Path,
    question_id: str,
) -> tuple[Path, Path, dict[str, int | bool]]:
    innovations, explicit_none = load_innovations(project, question_id)
    accepted, rejected = classify_innovations(innovations)
    table_path = project / "outputs" / "tables" / f"{question_id}-innovation-comparison.csv"
    table_path.parent.mkdir(parents=True, exist_ok=True)
    fields = list(REQUIRED_FIELDS) + ["validation_errors"]
    with table_path.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields, extrasaction="ignore")
        writer.writeheader()
        for item in [*accepted, *rejected]:
            row = dict(item)
            row["validation_errors"] = ";".join(row.get("validation_errors", []))
            writer.writerow(row)
    paper_path = project / "paper" / "strategy" / f"{question_id}-innovation-evidence.md"
    lines = [f"# {question_id} 创新证据", ""]
    if accepted:
        for item in accepted:
            lines.extend(
                [
                    f"## {item['innovation_id']}",
                    "",
                    f"原方法问题：{item['baseline_problem']}",
                    f"针对性改进：{item['proposed_change']}",
                    f"对照：`{item['baseline_experiment']}` → `{item['comparison_experiment']}`",
                    f"证据：{item['metric_before']} → {item['metric_after']}；变化 {item['measured_gain']}。",
                    f"代价与范围：{item['tradeoff']}；{item['applicability']}。",
                    "",
                ]
            )
    elif explicit_none:
        lines.append("作者已明确：当前没有满足对照和量化证据要求的可验证创新。")
    else:
        lines.append("AUTHOR_INPUT_REQUIRED：尚无可进入论文的创新证据，也未明确声明无可验证创新。")
    if rejected:
        lines.extend(["", f"未进入论文的候选：{len(rejected)} 项；原因见对照表。"])
    atomic_write_text(paper_path, "\n".join(lines) + "\n")
    return paper_path, table_path, {
        "candidate_count": len(innovations),
        "supported_count": len(accepted),
        "rejected_count": len(rejected),
        "explicit_no_innovation": explicit_none,
    }
