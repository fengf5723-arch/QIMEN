"""Light adapter for page-level findings produced by existing document tooling."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Iterable, Mapping, Any


SUPPORTED_ISSUES = {
    "figure_too_small",
    "figure_caption_detached",
    "table_overflow",
    "equation_broken",
    "title_orphan",
    "large_blank_space",
    "inconsistent_figure_typography",
    "unreadable_annotations",
    "page_layout_issue",
}


@dataclass(frozen=True, slots=True)
class VisualQAIssue:
    page: int
    issue: str
    severity: str
    suggested_fix: str


def build_visual_qa_report(findings: Iterable[Mapping[str, Any]]) -> dict[str, Any]:
    """Normalize existing renderer/PDF findings; do not infer unseen page defects."""

    issues: list[VisualQAIssue] = []
    for item in findings:
        issue = str(item.get("issue", ""))
        if issue not in SUPPORTED_ISSUES:
            raise ValueError(f"Unsupported or unobserved Visual QA issue: {issue}")
        page = item.get("page")
        if isinstance(page, bool) or not isinstance(page, int) or page < 1:
            raise ValueError("Visual QA page must be a positive integer")
        severity = str(item.get("severity", ""))
        if severity not in {"information", "warning", "high"}:
            raise ValueError("Visual QA severity is invalid")
        suggestion = str(item.get("suggested_fix", "")).strip()
        if not suggestion:
            raise ValueError("Visual QA issue requires a suggested fix")
        issues.append(VisualQAIssue(page, issue, severity, suggestion))
    return {
        "schema_version": 1,
        "passed": not any(item.severity == "high" for item in issues),
        "issues": [asdict(item) for item in issues],
    }
