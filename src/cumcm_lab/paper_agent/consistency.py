"""Equation / figure / table consistency for the generated manuscript."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from .io import write_json


def check_equation_consistency(markdown: str, equations: dict[str, Any]) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    items = list((equations or {}).get("equations") or [])
    ids = [str(item.get("id") or "") for item in items]
    if len(ids) != len(set(ids)):
        findings.append({"code": "EQUATION_ID_DUPLICATE", "severity": "high", "detail": ",".join(ids)})
    for item in items:
        number = item.get("number")
        eq_id = str(item.get("id") or "")
        cited = list(item.get("cited_in") or [])
        token = f"({number})"
        if not cited:
            findings.append({"code": "EQUATION_UNCITED", "severity": "high", "detail": eq_id})
        elif token not in markdown and eq_id not in markdown:
            findings.append({"code": "EQUATION_NOT_IN_PROSE", "severity": "medium", "detail": eq_id})
    uncited = list((equations or {}).get("uncited") or [])
    if uncited:
        findings.append({"code": "EQUATION_ORPHAN", "severity": "high", "detail": ",".join(uncited)})
    return {
        "passed": not any(item["severity"] == "high" for item in findings),
        "findings": findings,
        "count": len(items),
    }


def check_figure_table_consistency(
    markdown: str,
    figures: list[dict[str, Any]],
    sections: dict[str, str],
    run_dir: Path | None = None,
) -> dict[str, Any]:
    findings: list[dict[str, str]] = []
    fig_ids = [str(item.get("id") or "") for item in figures]
    if len(fig_ids) != len(set(fig_ids)):
        findings.append({"code": "FIGURE_ID_DUPLICATE", "severity": "high", "detail": ",".join(fig_ids)})
    notes = sections.get("figure_notes", "")
    results = sections.get("results", "")
    body = markdown + "\n" + notes + "\n" + results
    for item in figures:
        ident = str(item.get("id") or "")
        caption = str(item.get("caption") or item.get("binding") or "")
        path = item.get("path")
        if not caption.strip():
            findings.append({"code": "FIGURE_CAPTION_MISSING", "severity": "medium", "detail": ident})
        if ident and ident not in body and "图" not in notes:
            findings.append({"code": "FIGURE_UNCITED", "severity": "high", "detail": ident})
        if path:
            candidate = Path(str(path))
            if not candidate.is_file() and run_dir is not None:
                candidate = Path(run_dir) / path
            if not candidate.is_file():
                findings.append({"code": "FIGURE_FILE_MISSING", "severity": "high", "detail": ident})
        if caption and "单位" not in caption and "m" not in caption and "s /" not in caption and "s/" not in caption and "无量纲" not in caption and "秒" not in caption:
            findings.append({"code": "FIGURE_UNIT_UNDECLARED", "severity": "medium", "detail": ident})

    table_titles = re.findall(r"表\s*\d+", sections.get("results", "") + sections.get("sensitivity", ""))
    if table_titles:
        for title in sorted(set(table_titles)):
            if title not in markdown and title not in results:
                findings.append({"code": "TABLE_UNCITED", "severity": "medium", "detail": title})
    return {
        "passed": not any(item["severity"] == "high" for item in findings),
        "findings": findings,
        "figure_count": len(figures),
        "table_mentions": sorted(set(table_titles)),
    }


def write_consistency_report(
    run_dir: Path,
    *,
    markdown: str,
    sections: dict[str, str],
    equations: dict[str, Any],
    figures: list[dict[str, Any]],
) -> dict[str, Any]:
    eq = check_equation_consistency(markdown, equations)
    ft = check_figure_table_consistency(markdown, figures, sections, run_dir=run_dir)
    payload = {
        "schema_version": 1,
        "equation": eq,
        "figure_table": ft,
        "EQUATION_CONSISTENCY": "PASS" if eq["passed"] else "FAIL",
        "FIGURE_TABLE_CONSISTENCY": "PASS" if ft["passed"] else "FAIL",
    }
    write_json(Path(run_dir) / "reviews" / "consistency.json", payload)
    return payload
