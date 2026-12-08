"""Generate human-confirmed AI-use disclosure artifacts from existing provenance."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

from .config import atomic_write_object, atomic_write_text, load_json_object


CONFIRMATION_RELATIVE_PATH = Path("human/ai-use-confirmation.json")
STATEMENT_HEADING = "## 人工智能工具使用声明"
_UNKNOWN = {"", "unknown", "未知", "待确认", "待人工确认"}


def _split_row(line: str) -> list[str]:
    sentinel = "\0PIPE\0"
    return [
        item.strip().replace(sentinel, "|")
        for item in line.strip().strip("|").replace("\\|", sentinel).split("|")
    ]


def _ai_log_candidates(project: Path) -> list[dict[str, Any]]:
    path = project / "compliance" / "ai-assistance-log.md"
    if not path.is_file():
        return []
    candidates: list[dict[str, Any]] = []
    for line_number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        columns = _split_row(line) if line.lstrip().startswith("|") else []
        if len(columns) != 8 or columns[0] in {"时间", "---"}:
            continue
        adopted = columns[5].strip()
        if adopted.casefold() in _UNKNOWN or adopted.casefold().startswith("none"):
            continue
        digest = hashlib.sha256(line.encode("utf-8")).hexdigest()[:12]
        candidates.append(
            {
                "use_id": f"AI-LOG-{digest}",
                "source": f"compliance/ai-assistance-log.md:{line_number}",
                "tool": columns[1] or "unknown",
                "stage": columns[2] or "unknown",
                "purpose": columns[3] or "unknown",
                "adopted_content": adopted,
                "human_changes": columns[6] or "unknown",
            }
        )
    return candidates


def _claim_trace(project: Path, ledger: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for claim in ledger.get("claims", []):
        if not isinstance(claim, dict) or claim.get("verification_status") not in {
            "verified",
            "author_judgment",
        }:
            continue
        row: dict[str, Any] = {
            "claim_id": claim.get("claim_id", "unknown"),
            "verification_status": claim.get("verification_status", "unknown"),
            "source_experiment": claim.get("source_experiment") or "unknown",
            "source_artifact": claim.get("source_artifact") or "unknown",
            "human_reasoning_entry": claim.get("human_reasoning_entry") or "unknown",
        }
        source = claim.get("source_artifact")
        if isinstance(source, str) and source.startswith("analysis/math-intuition/"):
            insight_path = (project / source).resolve()
            try:
                insight_path.relative_to(project.resolve())
            except ValueError:
                insight_path = Path()
            if insight_path.is_file():
                insight = load_json_object(insight_path)
                provenance = insight.get("provenance", {})
                row["insight"] = {
                    "insight_id": insight.get("insight_id", "unknown"),
                    "raw_user_insight": insight.get("raw_user_insight", "unknown"),
                    "mathematical_translation": insight.get("mathematical_translation", "unknown"),
                    "origin": provenance.get("origin", "unknown") if isinstance(provenance, dict) else "unknown",
                    "formalization": provenance.get("formalization", "unknown") if isinstance(provenance, dict) else "unknown",
                    "final_selection": provenance.get("final_selection", "unknown") if isinstance(provenance, dict) else "unknown",
                }
        rows.append(row)
    return rows


def _confirmation_template(candidate_ids: list[str]) -> dict[str, Any]:
    return {
        "confirmation_version": 1,
        "confirmed": False,
        "confirmed_by": "unknown",
        "confirmed_at": "unknown",
        "included_use_ids": [],
        "reviewed_candidate_use_ids": candidate_ids,
        "note": "仅勾选实际影响最终作品的 AI 使用；unknown 信息须由作者核实。",
    }


def _confirmed_selection(
    confirmation: dict[str, Any] | None, candidates: list[dict[str, Any]]
) -> tuple[bool, list[dict[str, Any]], str]:
    if not confirmation or confirmation.get("confirmed") is not True:
        return False, [], "HUMAN_CONFIRMATION_REQUIRED"
    if confirmation.get("confirmation_version") != 1:
        raise ValueError("Unsupported AI-use confirmation version")
    for field in ("confirmed_by", "confirmed_at"):
        if str(confirmation.get(field, "")).strip().casefold() in _UNKNOWN:
            raise ValueError(f"AI-use confirmation field is unknown: {field}")
    included = confirmation.get("included_use_ids")
    if not isinstance(included, list) or any(not isinstance(item, str) for item in included):
        raise ValueError("included_use_ids must be a list of strings")
    by_id = {item["use_id"]: item for item in candidates}
    missing = [item for item in included if item not in by_id]
    if missing:
        raise ValueError("Confirmed AI use is absent from provenance: " + ", ".join(missing))
    selected = [by_id[item] for item in included]
    for item in selected:
        for field in ("tool", "stage", "purpose", "adopted_content"):
            if str(item[field]).strip().casefold() in _UNKNOWN:
                raise ValueError(f"Confirmed AI use contains unknown {field}: {item['use_id']}")
    return True, selected, "HUMAN_CONFIRMED"


def _statement(selected: list[dict[str, Any]]) -> str:
    if not selected:
        body = "本参赛队未使用任何AI工具。"
    else:
        tools = "、".join(dict.fromkeys(str(item["tool"]) for item in selected))
        stages = "、".join(dict.fromkeys(str(item["stage"]) for item in selected))
        body = (
            f"经作者人工核对，本作品在{stages}阶段使用了{tools}。"
            "作者逐项审阅并决定最终采纳内容，对问题理解、建模选择、实验执行、"
            "结果解释和最终表述承担责任；具体用途与溯源见《人工智能工具使用详情》。"
        )
    return f"{STATEMENT_HEADING}\n\n{body}\n"


_EXISTING_AI_SECTION_RE = re.compile(
    r"(?ms)^(#{1,6})[ \t]*(?:[一二三四五六七八九十0-9]+[、.． \t]+)?(?:AI|人工智能)[ \t]*(?:工具)?[ \t]*使用声明[ \t]*\n.*?(?=^#{1,6}[ \t]+\S|\Z)"
)
_REFERENCES_HEADING_RE = re.compile(
    r"^(#{1,6})[ \t]*(?:[一二三四五六七八九十0-9]+[、.． \t]+)?(?:参考文献|References)[ \t]*$"
)
_APPENDIX_HEADING_RE = re.compile(
    r"^(#{1,6})[ \t]*(?:[一二三四五六七八九十0-9]+[、.． \t]+)?(?:附录|Appendix)\b.*$"
)
_HEADING_LINE_RE = re.compile(r"^(#{1,6})[ \t]+\S")
_FENCE_LINE_RE = re.compile(r"^[ \t]*(`{3,}|~{3,})")


def _strip_existing_ai_sections(paper_text: str) -> str:
    lines = paper_text.splitlines(keepends=True)
    kept: list[str] = []
    in_fence: str | None = None
    skipping_level: int | None = None
    ai_heading_re = re.compile(
        r"^(#{1,6})[ \t]*(?:[一二三四五六七八九十0-9]+[、.． \t]+)?(?:AI|人工智能)[ \t]*(?:工具)?[ \t]*使用声明[ \t]*$"
    )
    for line in lines:
        stripped = line.rstrip("\r\n")
        fence_match = _FENCE_LINE_RE.match(stripped)
        if fence_match is not None:
            marker = fence_match.group(1)[0]
            if in_fence is None:
                in_fence = marker
            elif in_fence == marker:
                in_fence = None
        if in_fence is None:
            ai_match = ai_heading_re.match(stripped)
            if ai_match is not None:
                skipping_level = len(ai_match.group(1))
                continue
            if skipping_level is not None:
                heading_match = _HEADING_LINE_RE.match(stripped)
                if heading_match is not None and len(heading_match.group(1)) <= skipping_level:
                    skipping_level = None
        if skipping_level is None:
            kept.append(line)
    return "".join(kept)


def insert_statement_after_references(paper_text: str, statement: str) -> str:
    """Insert or replace the AI disclosure after References and before Appendix."""

    cleaned = _strip_existing_ai_sections(paper_text).rstrip()
    if not cleaned:
        return statement.rstrip() + "\n"
    cleaned += "\n"
    lines = cleaned.splitlines(keepends=True)
    offsets: list[int] = []
    cursor = 0
    for line in lines:
        offsets.append(cursor)
        cursor += len(line)

    in_fence: str | None = None
    ref_idx: int | None = None
    ref_level = 2
    appendix_idx: int | None = None
    next_after_ref_idx: int | None = None

    for idx, line in enumerate(lines):
        stripped = line.rstrip("\r\n")
        fence_match = _FENCE_LINE_RE.match(stripped)
        if fence_match is not None:
            marker = fence_match.group(1)[0]
            if in_fence is None:
                in_fence = marker
            elif in_fence == marker:
                in_fence = None
            continue
        if in_fence is not None:
            continue
        if ref_idx is None:
            ref_match = _REFERENCES_HEADING_RE.match(stripped)
            if ref_match is not None:
                ref_idx = idx
                ref_level = len(ref_match.group(1))
                continue
            if appendix_idx is None and _APPENDIX_HEADING_RE.match(stripped) is not None:
                appendix_idx = idx
        else:
            if _APPENDIX_HEADING_RE.match(stripped) is not None:
                next_after_ref_idx = idx
                break
            heading_match = _HEADING_LINE_RE.match(stripped)
            if heading_match is not None and len(heading_match.group(1)) <= ref_level:
                next_after_ref_idx = idx
                break

    if ref_idx is not None:
        position = offsets[next_after_ref_idx] if next_after_ref_idx is not None else len(cleaned)
    elif appendix_idx is not None:
        position = offsets[appendix_idx]
    else:
        position = len(cleaned)

    prefix = cleaned[:position].rstrip()
    suffix = cleaned[position:].lstrip("\n")
    rendered = (prefix + "\n\n" if prefix else "") + statement.rstrip() + "\n"
    return rendered + "\n" + suffix if suffix else rendered


insert_statement_before_references = insert_statement_after_references


def generate_ai_use_delivery(
    *, project: Path, ledger: dict[str, Any], output_dir: Path,
    paper_path: Path | None = None, create_confirmation_template: bool = False,
) -> tuple[tuple[Path, ...], str]:
    """Create review/detail artifacts and insert a statement only after confirmation."""

    project = project.resolve()
    candidates = _ai_log_candidates(project)
    trace = _claim_trace(project, ledger)
    confirmation_path = project / CONFIRMATION_RELATIVE_PATH
    if create_confirmation_template and not confirmation_path.exists():
        atomic_write_object(confirmation_path, _confirmation_template([item["use_id"] for item in candidates]))
    confirmation = load_json_object(confirmation_path) if confirmation_path.is_file() else None
    confirmed, selected, status = _confirmed_selection(confirmation, candidates)

    output_dir.mkdir(parents=True, exist_ok=True)
    review_path = output_dir / "ai-use-review.json"
    detail_path = output_dir / "人工智能工具使用详情.md"
    atomic_write_object(review_path, {
        "review_version": 1, "status": status, "candidate_uses": candidates,
        "included_use_ids": [item["use_id"] for item in selected],
        "human_contribution_trace": trace,
        "confirmation_source": CONFIRMATION_RELATIVE_PATH.as_posix(),
    })
    lines = ["# 人工智能工具使用详情", "", f"确认状态：{status}", "",
             "仅收录作者明确确认且实际影响最终作品的使用记录。", "", "## 已确认使用", ""]
    if selected:
        lines.extend(["| 工具 | 阶段 | 用途 | 采纳内容 | 人工修改 | 溯源 |", "|---|---|---|---|---|---|"])
        lines.extend(
            f"| {item['tool']} | {item['stage']} | {item['purpose']} | {item['adopted_content']} | "
            f"{item['human_changes']} | `{item['source']}` |" for item in selected
        )
    else:
        lines.append("- 无；等待作者确认，或作者已确认没有影响最终作品的 AI 使用。")
    lines.extend(["", "## 人工贡献与作品主张溯源", ""])
    for item in trace:
        lines.append(
            f"- `{item['claim_id']}`：实验 `{item['source_experiment']}`；来源 `{item['source_artifact']}`；"
            f"人工判断 `{item['human_reasoning_entry']}`。"
        )
        insight = item.get("insight")
        if isinstance(insight, dict):
            lines.append(
                f"  用户原始直觉 `{insight['insight_id']}` 与 AI 形式化分开保存；"
                f"origin={insight['origin']}，formalization={insight['formalization']}，"
                f"final_selection={insight['final_selection']}。"
            )
    atomic_write_text(detail_path, "\n".join(lines) + "\n")
    outputs: list[Path] = [review_path, detail_path]
    if confirmed:
        statement_path = output_dir / "ai-tool-use-statement.md"
        statement = _statement(selected)
        atomic_write_text(statement_path, statement)
        outputs.append(statement_path)
        if paper_path is not None:
            atomic_write_text(paper_path, insert_statement_before_references(paper_path.read_text(encoding="utf-8"), statement))
            outputs.append(paper_path)
    return tuple(outputs), status
