#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright 2026 QIMEN Contributors
# SPDX-License-Identifier: Apache-2.0
"""Check LaTeX source under 论文/main.tex for risky whitespace or empty floats."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re


FORCED_BREAK_RE = re.compile(r"\\(?:newpage|clearpage|pagebreak|vfill)\b")
VSPACE_RE = re.compile(r"\\vspace\*?\s*\{([^}]*)\}")
FLOAT_ENV_RE = re.compile(r"\\begin\{(figure|table)\}(.*?)\\end\{\1\}", re.DOTALL)
UNIT_LIMITS: dict[str, float] = {
    "cm": 1.0,
    "mm": 10.0,
    "in": 0.4,
    "pt": 24.0,
    "em": 2.0,
    "ex": 4.0,
    r"\baselineskip": 1.0,
}


def _strip_tex_comment(line: str) -> str:
    return re.split(r"(?<!\\)%", line, maxsplit=1)[0]


def _is_oversized_vspace(raw_value: str) -> bool:
    compact = raw_value.replace(" ", "")
    if any(token in compact for token in ("textheight", "pageheight", "paperheight", "fill")):
        return True
    match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)(cm|mm|in|pt|em|ex|\\baselineskip)", compact)
    if not match:
        return True
    amount = float(match.group(1))
    unit = match.group(2)
    return amount > UNIT_LIMITS[unit]


def _extract_region(text: str, *, frozen_content: bool) -> tuple[str, list[str]]:
    doc_start = text.find(r"\begin{document}")
    doc_end = text.rfind(r"\end{document}")
    if doc_start < 0 or doc_end <= doc_start:
        return "", ["Missing valid LaTeX document environment"]
    if frozen_content:
        return text[doc_start:doc_end], []
    body_start = text.find(r"\label{body:start}", doc_start, doc_end)
    body_end = text.find(r"\label{body:end}", doc_start, doc_end)
    if 0 <= body_start < body_end:
        return text[body_start:body_end], []
    return text[doc_start:doc_end], []


def _emit(ok: bool, errors: list[str], output: Path | None) -> int:
    payload = {"check": "check_paper_layout_whitespace", "ok": ok, "errors": errors}
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Project root directory")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON report path")
    parser.add_argument(
        "--frozen-content",
        action="store_true",
        help="Validate layout on frozen Paper Strategy content without standalone section rules",
    )
    args = parser.parse_args()

    project = Path(args.project).resolve()
    tex_path = project / "论文" / "main.tex"
    if not tex_path.is_file():
        return _emit(False, [f"Missing main TeX source: {tex_path}"], args.output)

    text = tex_path.read_text(encoding="utf-8", errors="replace")
    region, region_errors = _extract_region(text, frozen_content=args.frozen_content)
    if region_errors:
        return _emit(False, region_errors, args.output)

    errors: list[str] = []
    abstract_end = region.find(r"\label{abstract:end}")
    first_section = region.find(r"\section{")
    blank_streak = 0
    cursor = 0

    for line_no, raw_line in enumerate(region.splitlines(), start=1):
        code_line = _strip_tex_comment(raw_line)
        line_pos = cursor
        cursor += len(raw_line) + 1
        if not code_line.strip():
            blank_streak += 1
            if blank_streak == 6:
                errors.append(f"Line {line_no}: excessive consecutive blank lines in paper body")
            continue
        blank_streak = 0

        for match in FORCED_BREAK_RE.finditer(code_line):
            cmd = match.group(0)
            in_abstract_transition = (
                cmd in (r"\newpage", r"\clearpage")
                and abstract_end != -1
                and first_section != -1
                and abstract_end < line_pos < first_section
            )
            if not in_abstract_transition:
                errors.append(f"Line {line_no}: disallowed forced page/fill command {cmd}")

        for match in VSPACE_RE.finditer(code_line):
            if _is_oversized_vspace(match.group(1)):
                errors.append(f"Line {line_no}: oversized vertical spacing {match.group(0)}")

    for match in FLOAT_ENV_RE.finditer(region):
        kind, inner = match.group(1), match.group(2)
        if not re.search(r"\\includegraphics|\\begin\{tabular\}|\\begin\{longtable\}", inner):
            line_no = region[: match.start()].count("\n") + 1
            errors.append(f"Line {line_no}: empty {kind} environment without graphic or table")

    return _emit(not errors, errors, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
