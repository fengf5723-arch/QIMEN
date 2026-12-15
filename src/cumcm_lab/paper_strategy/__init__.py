"""Deterministic anti-AI-ese audit, zero-drift semantic locks, language lint, and number lint."""

from __future__ import annotations

from .deai_audit import DISCLAIMER, audit_deai_text, render_deai_brief_markdown, run_paper_deai, verify_deai_rewrite
from .language_lint import lint_language, lint_language_files
from .number_lint import extract_numbers, lint_files, lint_text_numbers, source_number_ledger, traced_numbers

__all__ = [
    "DISCLAIMER", "audit_deai_text", "extract_numbers", "lint_files", "lint_language",
    "lint_language_files", "lint_text_numbers", "render_deai_brief_markdown",
    "run_paper_deai", "source_number_ledger", "traced_numbers", "verify_deai_rewrite",
]
