"""Multi-target typesetting exporters (Typst 6 templates, XeLaTeX, DOCX) and CLIs."""
from __future__ import annotations

import argparse, json, sys
from pathlib import Path
from typing import Any, Sequence

from ._typeset_docx import export_markdown_to_docx
from ._typeset_latex import compile_latex_pdf, escape_latex, export_markdown_to_latex, markdown_to_latex, parse_typesetting_log
from ._typeset_typst import (
    CONTEST_TEMPLATE_IDS, compile_typst_project, convert_latex_math_block, discover_typst,
    export_markdown_to_typst, latex_math_to_typst, markdown_to_typst, resolve_typst_contest_id,
)

__all__ = [
    "CONTEST_TEMPLATE_IDS", "compile_latex_pdf", "compile_typst_project", "convert_latex_math_block",
    "discover_typst", "escape_latex", "export_docx_main", "export_latex_main",
    "export_markdown_to_docx", "export_markdown_to_latex", "export_markdown_to_typst",
    "export_typst_main", "latex_math_to_typst", "markdown_to_latex", "markdown_to_typst",
    "parse_typesetting_log", "resolve_typst_contest_id",
]

def _common_parser(prog: str, desc: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog=prog, description=desc)
    p.add_argument("markdown_pos", nargs="?", type=Path, metavar="MARKDOWN")
    p.add_argument("--markdown", "-m", type=Path, dest="markdown")
    p.add_argument("--output-dir", "--out", "-o", dest="output_dir", type=Path)
    p.add_argument("--contest", default="cumcm"); p.add_argument("--team-number", default="T0000")
    p.add_argument("--problem-code", default="A"); p.add_argument("--language", choices=("zh", "en"), default=None)
    p.add_argument("--contest-year", default="2026")
    return p

def _run_cli(fn: Any, ns: argparse.Namespace, extra: dict[str, Any]) -> int:
    md = ns.markdown or ns.markdown_pos
    if md is None:
        print("[ERROR] Markdown input path is required (positional or --markdown)", file=sys.stderr)
        return 2
    try:
        res = fn(md.resolve(), ns.output_dir.resolve() if ns.output_dir else None, contest=ns.contest,
                 team_number=ns.team_number, problem_code=ns.problem_code, language=ns.language,
                 contest_year=ns.contest_year, **extra)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
        return 0
    except (ValueError, OSError, FileNotFoundError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2

def export_typst_main(argv: Sequence[str] | None = None) -> int:
    p = _common_parser("qimen paper export-typst", "Export Markdown manuscript to a modular Typst project.")
    p.add_argument("--compile-pdf", "--compile", dest="compile_pdf", action="store_true")
    p.add_argument("--typst-bin", default=None)
    ns = p.parse_args(argv)
    return _run_cli(lambda *a, **kw: {"status": "SUCCESS", "engine": "typst", **export_markdown_to_typst(*a, **kw)},
                    ns, {"compile_pdf": bool(ns.compile_pdf), "typst_bin": ns.typst_bin})

def export_docx_main(argv: Sequence[str] | None = None) -> int:
    p = _common_parser("qimen paper export-docx", "Export Markdown manuscript to a clean academic .docx.")
    p.add_argument("--output", dest="output_path", type=Path, default=None)
    p.add_argument("--title", default=None)
    p.add_argument("--template", "--docx-template", dest="docx_template", type=Path, default=None)
    ns = p.parse_args(argv)
    return _run_cli(export_markdown_to_docx, ns, {
        "output_path": ns.output_path.resolve() if ns.output_path else None,
        "title": ns.title, "docx_template": ns.docx_template,
    })

def export_latex_main(argv: Sequence[str] | None = None) -> int:
    p = _common_parser("qimen paper export-latex", "Export Markdown manuscript to XeLaTeX.")
    p.add_argument("--template", "--latex-template", dest="latex_template", type=Path, default=None)
    p.add_argument("--compile-pdf", "--compile", dest="compile_pdf", action="store_true")
    ns = p.parse_args(argv)
    return _run_cli(export_markdown_to_latex, ns, {"latex_template": ns.latex_template, "compile_pdf": bool(ns.compile_pdf)})
