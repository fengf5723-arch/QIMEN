"""Command-line interface for CUMCM Modeling Lab."""

from __future__ import annotations

import argparse
import inspect
import json
import re
import sys
import traceback
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .workflows.failures import (
    ConfigurationError,
    WorkflowExitCode,
    exit_code_for_exception,
)
from .runtime.resources import bundle_resource



def _load_config(
    loader: Callable[[Path, Path | None], tuple[dict[str, Any], str]],
    config_path: Path,
    schema_path: Path,
) -> tuple[dict[str, Any], str]:
    """Separate pre-experiment configuration failure from domain execution."""
    try:
        return loader(config_path, schema_path)
    except ConfigurationError:
        raise
    except (ValueError, OSError) as exc:
        raise ConfigurationError(str(exc)) from exc


def parse_approval_tokens(items: list[str] | None) -> dict[str, str]:
    """Parse explicit CLI approval references without accepting empty values."""
    approvals = {}
    for item in items or []:
        step, separator, reference = item.partition("=")
        if not separator or not step.strip() or not reference.strip():
            raise ConfigurationError("APPROVE_TOKEN_MUST_BE_STEP_EQUALS_REF")
        approvals[step.strip()] = reference.strip()
    return approvals


def _write_internal_error_log(project: Path, error: BaseException) -> Path | None:
    """Persist debug details for internal failures without printing a traceback."""
    try:
        path = project / "logs" / "cli-internal-error.log"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"{type(error).__name__}: {error}\n\n{traceback.format_exc()}",
            encoding="utf-8",
        )
        return path
    except OSError:
        return None


_LANGUAGE_LINT_ERROR_CODES = frozenset(
    {
        "INTERNAL_PROCESS_LEAK",
        "CAUSAL_UPGRADE",
        "OPTIMALITY_UPGRADE",
        "EXPERIMENT_AS_PROOF",
        "ACCURACY_OVERCLAIM",
    }
)


def _run_language_lint_file(target: Path, *, strict: bool = False) -> dict[str, Any]:
    """Run evidence-oriented language lint on a .tex or .md manuscript file."""
    from .paper_strategy.language_lint import lint_language

    resolved = target.resolve()
    if not resolved.is_file():
        raise ConfigurationError(f"LINT_FILE_NOT_FOUND: {resolved}")
    raw_text = resolved.read_text(encoding="utf-8-sig")
    lint_text = (
        re.sub(r"(?<!\\)%[^\n]*", "", raw_text)
        if resolved.suffix.lower() == ".tex"
        else raw_text
    )
    raw_findings = lint_language(lint_text)
    findings: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    warnings: list[dict[str, Any]] = []
    for item in raw_findings:
        code = str(item.get("code") or "")
        base_severity = "error" if code in _LANGUAGE_LINT_ERROR_CODES else "warning"
        severity = "error" if (strict and base_severity == "warning") else base_severity
        entry = {
            "code": code,
            "severity": severity,
            "text": item.get("text", ""),
            "offset": item.get("offset", 0),
        }
        findings.append(entry)
        if severity == "error":
            errors.append(entry)
        else:
            warnings.append(entry)
    if errors:
        status = "FAIL"
    elif warnings:
        status = "WARN"
    else:
        status = "PASS"
    return {
        "status": status,
        "file": str(resolved),
        "strict": bool(strict),
        "finding_count": len(findings),
        "error_count": len(errors),
        "warning_count": len(warnings),
        "findings": findings,
        "errors": errors,
        "warnings": warnings,
        "ai_probability": None,
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qimen")
    domains = parser.add_subparsers(dest="domain", required=True)
    modeling = domains.add_parser("modeling", help="Turn source problems into reviewed models and verified domain runs.")
    modeling_actions = modeling.add_subparsers(dest="action", required=True)
    modeling_run = modeling_actions.add_parser("run", help="Start or resume the host-assisted modeling agent.")
    modeling_run.add_argument("--project", type=Path, required=True)
    modeling_run.add_argument("--problem", type=Path, help="Original UTF-8 problem statement; required for a new run.")
    modeling_run.add_argument("--data", type=Path, action="append", default=[], help="Original data file; repeat for multiple files.")
    modeling_run.add_argument("--run-id", help="Stable run id used for continuation.")
    modeling_run.add_argument("--resume", action="store_true")
    modeling_run.add_argument("--model-response", type=Path, help="Host-authored declarative model response to the saved request.")
    modeling_run.add_argument("--review-response", type=Path, help="Independent semantic review response bound to the candidate.")
    modeling_run.add_argument("--max-invocations", type=int, default=12, help="Outer runtime invocation limit, including host handoffs (default: 12).")
    modeling_run.add_argument("--max-wall-seconds", type=float, help="Execution time limit checked between capabilities.")
    prediction = domains.add_parser("prediction", help="Prediction workflows.")
    actions = prediction.add_subparsers(dest="action", required=True)
    run = actions.add_parser("run", help="Run a traceable prediction experiment.")
    run.add_argument("--project", type=Path, required=True)
    run.add_argument("--config", type=Path, required=True)
    run.add_argument("--agent", action="store_true", help="Run baseline-first prediction with independent verification and bounded recovery.")
    run.add_argument("--run-id", help="Prediction agent run id.")
    run.add_argument("--resume", action="store_true", help="Resume the named prediction agent run.")
    run.add_argument("--max-invocations", type=int, default=3, help="Prediction agent invocation limit (default: 3).")
    run.add_argument("--max-wall-seconds", type=float, help="Prediction agent time limit checked between capabilities.")
    optimization = domains.add_parser("optimization", help="Optimization workflows.")
    optimization_actions = optimization.add_subparsers(dest="action", required=True)
    optimization_run = optimization_actions.add_parser(
        "run",
        help="Run a traceable optimization experiment.",
    )
    optimization_run.add_argument("--project", type=Path, required=True)
    optimization_run.add_argument("--config", type=Path, required=True)
    optimization_run.add_argument("--agent", action="store_true", help="Run a verified feasible baseline before a bounded optimization solve.")
    optimization_run.add_argument("--run-id", help="Optimization agent run id.")
    optimization_run.add_argument("--resume", action="store_true", help="Resume the named optimization agent run.")
    optimization_run.add_argument("--max-invocations", type=int, default=3, help="Optimization agent invocation limit (default: 3).")
    optimization_run.add_argument("--max-wall-seconds", type=float, help="Agent time limit checked between capabilities; solver uses its own configured limit.")
    evaluation = domains.add_parser(
        "evaluation",
        help="Comprehensive-evaluation workflows.",
    )
    evaluation_actions = evaluation.add_subparsers(dest="action", required=True)
    evaluation_run = evaluation_actions.add_parser(
        "run",
        help="Run a traceable comprehensive-evaluation experiment.",
    )
    evaluation_run.add_argument("--project", type=Path, required=True)
    evaluation_run.add_argument("--config", type=Path, required=True)
    statistics = domains.add_parser(
        "statistics",
        help="Statistical-inference and relationship-modeling workflows.",
    )
    statistics_actions = statistics.add_subparsers(dest="action", required=True)
    statistics_run = statistics_actions.add_parser(
        "run",
        help="Run a traceable statistical experiment.",
    )
    statistics_run.add_argument("--project", type=Path, required=True)
    statistics_run.add_argument("--config", type=Path, required=True)
    paper = domains.add_parser(
        "paper",
        help="Human-reasoning and evidence-gated paper quality workflows.",
    )
    paper_actions = paper.add_subparsers(dest="action", required=True)
    abstract = paper_actions.add_parser("abstract", help="Host-agent abstract writing, independent review, adoption and export.")
    abstract.add_argument("--project", type=Path, required=True)
    abstract.add_argument("--stage", choices=("prepare", "candidate", "review", "export"), default="prepare")
    abstract.add_argument("--materials", type=Path)
    abstract.add_argument("--run", type=Path)
    abstract.add_argument("--response", type=Path)
    abstract.add_argument("--actor")
    abstract.add_argument("--writer")
    abstract.add_argument("--reviewer")
    abstract.add_argument("--renderer", type=Path)
    abstract.add_argument("--python", type=Path)
    paper_prepare = paper_actions.add_parser("prepare", help="Prepare a Technical draft and author prompts.")
    paper_prepare.add_argument("--project", type=Path, required=True)
    paper_prepare.add_argument("--question", required=True)
    paper_prepare.add_argument(
        "--mode", choices=("learning", "competition", "emergency"), default="competition"
    )
    paper_enhance = paper_actions.add_parser("enhance", help="Build the Author layer when H gates pass.")
    paper_enhance.add_argument("--project", type=Path, required=True)
    paper_enhance.add_argument("--question", required=True)
    paper_handoff = paper_actions.add_parser(
        "nature-handoff", help="Create a locked Nature Skill handoff package."
    )
    paper_handoff.add_argument("--project", type=Path, required=True)
    paper_handoff.add_argument("--question", required=True)
    paper_handoff.add_argument("--skill", required=True)
    paper_import = paper_actions.add_parser(
        "import-nature-result", help="Audit an external Nature revision before import."
    )
    paper_import.add_argument("--project", type=Path, required=True)
    paper_import.add_argument("--handoff", required=True)
    paper_import.add_argument("--result", type=Path, required=True)
    paper_audit = paper_actions.add_parser("audit", help="Run the national-first internal audit.")
    paper_audit.add_argument("--project", type=Path, required=True)
    paper_audit.add_argument("--question", default=None)
    paper_audit.add_argument("--level", default="national-first")
    paper_defense = paper_actions.add_parser("defense", help="Generate defense and understanding materials.")
    paper_defense.add_argument("--project", type=Path, required=True)
    paper_build = paper_actions.add_parser(
        "build",
        help="One-click paper agent: freeze user insight and produce a traceable paper package.",
    )
    paper_build.add_argument("--project", type=Path, required=True, help="Experiment copy root; paper-run is created under it.")
    paper_build.add_argument("--problem", type=Path, help="Problem statement file (read-only).")
    paper_build.add_argument("--insight", type=Path, help="User original insight file (verbatim freeze).")
    paper_build.add_argument("--insight-text", help="Inline user original insight when --insight is omitted.")
    paper_build.add_argument(
        "--approve",
        action="append",
        default=[],
        help="Human gate token as step_id=reference (repeatable). Example: delivery.staging=experiment-copy",
    )
    paper_build.add_argument("--run-id", help="Paper-run id; required with --resume.")
    paper_build.add_argument("--resume", action="store_true", help="Resume the named paper run from its last complete capability.")
    paper_build.add_argument("--existing-paper", type=Path, help="Existing manuscript for comparison only.")
    paper_build.add_argument("--pack", type=Path, help="Generic paper-project pack (json/yaml). Independent of B-task paths.")
    paper_summary = paper_actions.add_parser(
        "summary-table",
        help="Generate same-protocol ablation/comparison tables (Markdown + LaTeX booktabs), claim-tier summary, and per-question spine from a paper pack.",
    )
    paper_summary.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional, defaults to current directory).")
    paper_summary.add_argument("--pack", type=Path, required=True, help="Generic paper-project pack (json/yaml).")
    paper_summary.add_argument("--question", help="Optional question ID filter for ablation table.")
    paper_summary.add_argument("--output", type=Path, help="Optional JSON output path.")
    paper_diag = paper_actions.add_parser(
        "residual-diagnosis",
        help="Diagnose why a complex candidate model underperforms or beats a simple baseline on per-series backtest CSV.",
    )
    paper_diag.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_diag.add_argument("--csv", type=Path, required=True, help="Per-series backtest CSV file.")
    paper_diag.add_argument("--y-col", default="sum_y", help="Actual volume/target column name.")
    paper_diag.add_argument("--baseline-err-col", required=True, help="Baseline absolute error column name.")
    paper_diag.add_argument("--candidate-err-col", required=True, help="Candidate absolute error column name.")
    paper_diag.add_argument("--baseline-pred-col", help="Optional baseline prediction column name.")
    paper_diag.add_argument("--candidate-pred-col", help="Optional candidate prediction column name.")
    paper_diag.add_argument("--series-id-col", help="Optional series identifier column name.")
    paper_diag.add_argument("--baseline-name", default="simple_baseline", help="Label for baseline model.")
    paper_diag.add_argument("--candidate-name", default="complex_candidate", help="Label for candidate model.")
    paper_diag.add_argument("--output", type=Path, help="Optional JSON output path.")
    paper_realize = paper_actions.add_parser(
        "realize-sections",
        help="Apply verified host-authored section realizations onto sections.json and refresh provenance/abstract receipts.",
    )
    paper_realize.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_realize.add_argument("--pack", type=Path, required=True, help="Generic paper-project pack (json/yaml).")
    paper_realize.add_argument("--sections", type=Path, required=True, help="Path to sections.json to update.")
    paper_realize.add_argument("--realizations", type=Path, help="Optional JSON file mapping claim_id -> {section: text}.")
    paper_realize.add_argument("--output", type=Path, help="Optional output sections.json path (defaults to in-place update on --sections).")
    paper_strategy = paper_actions.add_parser(
        "model-strategy",
        help="Recommend per-question Baseline, Rival, and C-R-F structural innovations for an unfamiliar problem.",
    )
    paper_strategy.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_strategy.add_argument("--problem", type=Path, required=True, help="Problem statement file (md/txt).")
    paper_strategy.add_argument("--top-k", type=int, default=5, help="Number of similar historical problems to retrieve.")
    paper_strategy.add_argument("--output", type=Path, help="Optional JSON output path.")
    paper_init_pack = paper_actions.add_parser(
        "init-pack",
        help="Automatically scaffold or refresh a receipt-synchronized generic paper pack from a project directory.",
    )
    paper_init_pack.add_argument("--project", type=Path, default=Path("."), help="Project directory.")
    paper_init_pack.add_argument("--problem", type=Path, help="Optional problem statement file.")
    paper_init_pack.add_argument("--title", help="Optional paper title override.")
    paper_init_pack.add_argument("--insight", help="Optional user insight text.")
    paper_init_pack.add_argument("--author-response", help="Optional explicit author confirmation response.")
    paper_init_pack.add_argument("--results", type=Path, help="Optional results JSON file.")
    paper_init_pack.add_argument("--figures-dir", type=Path, help="Optional figures directory.")
    paper_init_pack.add_argument("--refresh", type=Path, help="Refresh receipts on an existing pack.json file.")
    paper_init_pack.add_argument("--output", type=Path, help="Output pack JSON path (defaults to <project>/inputs/project-pack.json).")
    paper_visual = paper_actions.add_parser(
        "visual-audit",
        help="Render PDF pages to labeled contact sheets and run deterministic visual layout checks.",
    )
    paper_visual.add_argument("pdf_pos", nargs="?", type=Path, metavar="PDF", help="Compiled PDF file to audit (positional alternative to --pdf).")
    paper_visual.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_visual.add_argument("--pdf", type=Path, help="Compiled PDF file to audit.")
    paper_visual.add_argument("--output-dir", "--out", dest="output_dir", type=Path, help="Directory for rendered pages, contact sheets, and JSON report.")
    paper_visual.add_argument("--dpi", type=int, default=150, help="Rasterization DPI (default: 150).")
    paper_visual.add_argument("--grid", default="2x2", help="Contact-sheet grid layout CxR (default: 2x2).")
    paper_visual.add_argument("--max-pages", type=int, help="Optional maximum page count error threshold.")
    paper_visual.add_argument("--max-body-pages", type=int, help="Optional maximum main-body page count threshold (excluding front matter and appendices).")
    paper_visual.add_argument("--min-margin-mm", type=float, default=12.0, help="Safe left/right body margin threshold in mm (default: 12.0).")
    paper_visual.add_argument("--strict", action="store_true", help="Promote warnings to blocking errors (non-zero exit).")
    paper_visual.add_argument("--require-embedded-fonts", action="store_true", help="Flag unembedded PDF Standard-14 fonts (IEEE PDF eXpress readiness).")
    paper_visual.add_argument("--truncate-at-max-pages", action="store_true", help="Cap page rendering at --max-pages when PDF exceeds limit.")
    paper_visual.add_argument("--pages", help="Optional 1-based page list or ranges, e.g. '1-4,8'.")
    paper_visual.add_argument("--workers", type=int, default=None, help="Optional worker count for parallel page rendering.")
    paper_visual.add_argument(
        "--html",
        nargs="?",
        const="__AUTO__",
        default=None,
        help="Also generate a single-file offline interactive HTML report (optional path, default: <out>/qimen-report.html).",
    )
    paper_check = paper_actions.add_parser(
        "check",
        help="Run deterministic LaTeX/PDF format, anonymity, citation, and contest layout checks.",
    )
    paper_check.add_argument("tex_pos", nargs="?", type=Path, metavar="TEX", help="LaTeX manuscript path (positional alternative to --tex).")
    paper_check.add_argument("--tex", type=Path, help="LaTeX manuscript path.")
    paper_check.add_argument("--pdf", type=Path, help="Optional compiled PDF path (defaults to sibling <tex>.pdf).")
    paper_check.add_argument("--contest", help="Optional contest identifier override (e.g. apmcm, cumcm, mathorcup, mcm-icm).")
    paper_check.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_check.add_argument("--strict", action="store_true", help="Promote warnings to blocking FAIL (non-zero exit).")
    paper_lint = paper_actions.add_parser(
        "lint",
        help="Run evidence-oriented language lint on a .tex or .md manuscript file.",
    )
    paper_lint.add_argument("source_pos", nargs="?", type=Path, metavar="FILE", help="Manuscript file (.tex/.md) to lint (positional alternative to --file/--tex).")
    paper_lint.add_argument("--file", "--tex", dest="file", type=Path, help="Manuscript file (.tex/.md) to lint.")
    paper_lint.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_lint.add_argument("--strict", action="store_true", help="Promote warnings to blocking FAIL (non-zero exit).")
    paper_deai = paper_actions.add_parser(
        "deai",
        help="Run deterministic anti-AI-ese academic style audit & zero-drift rewrite verification.",
    )
    paper_deai.add_argument("source_pos", nargs="?", type=Path, metavar="FILE", help="Manuscript file (.tex/.md/.docx) to audit or verify.")
    paper_deai.add_argument("--file", "--tex", dest="file", type=Path, help="Manuscript file (.tex/.md/.docx) to audit or verify.")
    paper_deai.add_argument("--verify-against", type=Path, help="Original manuscript path to verify zero number/formula/citation/claim drift after de-AI-ese rewriting.")
    paper_deai.add_argument("--language", choices=["auto", "zh", "en", "mixed"], default="auto", help="Manuscript language mode (default: auto).")
    paper_deai.add_argument("--profile", choices=["competition", "thesis"], default="competition", help="Academic style profile (default: competition).")
    paper_deai.add_argument("--max-risk", type=float, default=None, help="Target AI-style risk score threshold 0..100 (default: 30.0 for competition, 20.0 for thesis).")
    paper_deai.add_argument("--emit-brief", type=Path, help="Write a zero-drift Markdown rewrite brief to this path.")
    paper_deai.add_argument("--output", type=Path, help="Optional JSON report output path.")
    paper_deai.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_deai.add_argument("--strict", action="store_true", help="Promote style-risk warnings to blocking FAIL (non-zero exit).")
    paper_qa = paper_actions.add_parser(
        "qa",
        help="Run unified one-shot paper QA (paper_check + language_lint + visual_audit).",
    )
    paper_qa.add_argument("tex_pos", nargs="?", type=Path, metavar="TEX", help="LaTeX manuscript path (positional alternative to --tex).")
    paper_qa.add_argument("--tex", type=Path, help="LaTeX manuscript path.")
    paper_qa.add_argument("--pdf", type=Path, help="Compiled PDF path (defaults to sibling <tex>.pdf if present).")
    paper_qa.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_qa.add_argument("--contest", help="Optional contest identifier override (e.g. apmcm, cumcm, mathorcup, mcm-icm).")
    paper_qa.add_argument("--max-pages", type=int, help="Optional maximum total page count error threshold.")
    paper_qa.add_argument("--max-body-pages", type=int, help="Optional maximum main-body page count threshold (excluding front matter and appendices).")
    paper_qa.add_argument("--min-margin-mm", type=float, default=12.0, help="Safe left/right body margin threshold in mm (default: 12.0).")
    paper_qa.add_argument("--dpi", type=int, default=150, help="Rasterization DPI for visual audit (default: 150).")
    paper_qa.add_argument("--output-dir", "--out", dest="output_dir", type=Path, help="Directory for visual audit rendered pages, contact sheets, and JSON report.")
    paper_qa.add_argument("--strict", action="store_true", help="Promote warnings to blocking FAIL (non-zero exit).")
    paper_qa.add_argument("--require-embedded-fonts", action="store_true", help="Flag unembedded PDF Standard-14 fonts (IEEE PDF eXpress readiness).")
    paper_qa.add_argument("--skip-visual", action="store_true", help="Skip the PDF visual-audit stage.")
    paper_qa.add_argument(
        "--html",
        nargs="?",
        const="__AUTO__",
        default=None,
        help="Also generate a single-file offline interactive HTML report (optional path, default: <out>/qimen-report.html).",
    )
    paper_typst = paper_actions.add_parser(
        "export-typst",
        help="Export a competition Markdown manuscript to a modular clean-room Typst project (and compile PDF when typst is installed).",
    )
    paper_typst.add_argument("markdown_pos", nargs="?", type=Path, metavar="MARKDOWN", help="Authoritative Markdown paper path (positional alternative to --markdown).")
    paper_typst.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_typst.add_argument("--markdown", type=Path, help="Authoritative Markdown paper path.")
    paper_typst.add_argument("--output-dir", "--out", dest="output_dir", type=Path, help="Output directory for main.typ, template.typ, and sections/.")
    paper_typst.add_argument("--contest", default="cumcm", help="Contest template id or alias (cumcm/huaweibei/huashubei/mathorcup/mcm-icm/apmcm).")
    paper_typst.add_argument("--team-number", default="T0000", help="Anonymous team control number.")
    paper_typst.add_argument("--problem-code", default="A", help="Contest problem code (e.g. A/B/C).")
    paper_typst.add_argument("--language", choices=("zh", "en"), help="Optional language override.")
    paper_typst.add_argument("--contest-year", default="2026", help="Contest year label.")
    paper_typst.add_argument("--engine", choices=("typst", "latex"), default="typst", help="Typesetting engine (default: typst).")
    paper_typst.add_argument("--compile", dest="compile_pdf", action="store_true", default=True, help="Compile PDF when compiler is available (default).")
    paper_typst.add_argument("--no-compile", dest="compile_pdf", action="store_false", help="Skip calling compiler and emit source project only.")
    paper_typst.add_argument("--typst-bin", help="Optional explicit path to the typst executable.")
    paper_conf = paper_actions.add_parser(
        "to-conference",
        help="Convert a competition project or Markdown paper into an evidence-audited IEEE English conference LaTeX package.",
    )
    paper_conf.add_argument("source_pos", nargs="?", type=Path, metavar="SOURCE", help="Competition project directory or .md paper (positional alternative to --source).")
    paper_conf.add_argument("--project", type=Path, default=Path("."), help="Project directory (optional).")
    paper_conf.add_argument("--source", type=Path, help="QIMEN competition project directory or standalone .md paper.")
    paper_conf.add_argument("--output", "--out", dest="output", type=Path, help="Fresh external output directory (defaults to <source_parent>/conference_ieee).")
    paper_conf.add_argument("--title", help="Optional English conference paper title override.")
    paper_conf.add_argument("--results", "--manifest", dest="results", type=Path, help="Optional results-manifest.json path.")
    paper_conf.add_argument("--figures-dir", type=Path, help="Optional figures directory.")
    paper_conf.add_argument("--compile", action="store_true", help="Compile main.tex if a local LaTeX compiler is available.")
    paper_conf.add_argument("--overwrite", action="store_true", help="Allow overwriting an existing non-empty output directory.")
    competition = domains.add_parser(
        "competition", help="Competition intake and evidence-gated topic selection."
    )
    competition_actions = competition.add_subparsers(dest="action", required=True)
    select_topic = competition_actions.add_parser(
        "select-topic", help="Compare A/B/C and stop before author confirmation."
    )
    select_topic.add_argument("--project", type=Path, required=True)
    select_topic.add_argument("--problems", type=Path, required=True)
    select_topic.add_argument(
        "--group",
        choices=("undergraduate", "vocational_college", "historical_mixed", "unknown"),
        required=True,
    )
    select_topic.add_argument("--profile", type=Path, required=True)
    select_topic.add_argument(
        "--selection-mode",
        choices=("training", "competition"),
        default="competition",
        help="Use transparent training or competition evidence weights; never a problem-code preference.",
    )
    solve = domains.add_parser(
        "solve",
        help="Profile-driven solve. innovation_structure formalizes a user structural intuition.",
        allow_abbrev=False,
    )
    solve.add_argument(
        "--profile",
        default="innovation_structure",
        choices=("innovation_structure",),
        help="Currently only innovation_structure. Does not rewrite one-click paper.",
    )
    solve.add_argument("--project", type=Path, required=True)
    solve.add_argument("--problem", type=Path, help="Problem statement file.")
    solve.add_argument("--insight", type=Path, help="User original insight file.")
    solve.add_argument("--insight-text", help="Inline user insight.")
    solve.add_argument("--insight-origin", choices=("USER_ORIGINAL", "HUMAN_SEEDED", "USER_TRANSFERRED_PRINCIPLE"),
                       default="USER_ORIGINAL", help="Explicit source attribution; transferred principles are not task-original ideas.")
    solve.add_argument("--run-id", default="innovation-structure")
    solve.add_argument("--derive-from-seed", action="store_true", help="Run the internal Modeling derivation loop from the existing problem and insight inputs.")
    solve.add_argument("--modeling-handoff", type=Path, help="Explicit mathematical model in QIMEN_MODELING_HANDOFF.json, subject to strict validation.")
    solve.add_argument("--handoff-validate-only", action="store_true", help="Read-only handoff validation; do not run implementation or experiments.")
    return parser


def main() -> int:
    """Run the requested CLI workflow and report real status."""
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    if len(sys.argv) >= 2 and sys.argv[1] == "conference":
        from .conference.cli import main as conference_main
        return conference_main(sys.argv[2:])
    if len(sys.argv) >= 2 and sys.argv[1] == "manifest":
        from .experiments.sidecar_manifest import main as manifest_main
        return manifest_main(sys.argv[2:])
    if len(sys.argv) >= 2 and sys.argv[1] == "delivery":
        from .delivery_pack import main as delivery_main
        return delivery_main(sys.argv[2:])
    args = _parser().parse_args()
    if args.domain == "solve":
        pass
    elif (
        args.domain not in {"paper", "competition"}
        and getattr(args, "action", None) != "run"
    ):
        print("[ERROR] Unsupported command.")
        return 2
    try:
        project = args.project.resolve()
        if (project / "thesis-project.json").exists():
            raise ConfigurationError("THESIS_PROJECT_REQUIRES_THESIS_ENTRY")
        if args.domain == "solve" and args.run_id == "":
            raise ConfigurationError("INVALID_RUN_ID")
        config_path = args.config.resolve() if hasattr(args, "config") else None
        if args.domain == "modeling":
            from .agent.modeling import run_modeling_agent
            try:
                payload = run_modeling_agent(
                    project=project, problem_path=args.problem, data_paths=args.data,
                    run_id=args.run_id, resume=args.resume,
                    model_response=args.model_response, review_response=args.review_response,
                    max_invocations=args.max_invocations, max_wall_seconds=args.max_wall_seconds,
                )
            except (ValueError, OSError) as exc:
                raise ConfigurationError(str(exc)) from exc
        elif args.domain == "solve":
            if args.derive_from_seed:
                from .innovation_structure.seed_modeling import derive_from_seed
                if args.modeling_handoff or args.handoff_validate_only:
                    raise ConfigurationError("AMBIGUOUS_SEED_AND_HANDOFF_INPUT")
                if not args.problem or not args.insight or args.insight_text:
                    raise ConfigurationError("PROBLEM_AND_BYTE_PRESERVED_INSIGHT_FILES_REQUIRED")
                payload=derive_from_seed(problem=args.problem.read_text(encoding="utf-8"),
                    seed=args.insight.read_bytes(),origin=args.insight_origin or "USER_ORIGINAL",
                    project=project,run_id=args.run_id or "seed-derivation")
                print(json.dumps(payload,ensure_ascii=False,indent=2))
                return 0 if payload['HANDOFF_READY'] else int(WorkflowExitCode.VALIDATION_GATE_FAILURE)
            if args.modeling_handoff or args.handoff_validate_only:
                from .innovation_structure.modeling_handoff import load_handoff, validate_handoff, execute_handoff, HandoffBlocked
                if not args.modeling_handoff:
                    raise ConfigurationError("MODELING_HANDOFF_FILE_REQUIRED")
                if args.problem or args.insight or args.insight_text:
                    raise ConfigurationError("AMBIGUOUS_HANDOFF_AND_INLINE_MODEL_INPUT")
                try:
                    supplied = load_handoff(args.modeling_handoff)
                    payload = (validate_handoff(supplied, project=project) if args.handoff_validate_only
                               else execute_handoff(supplied, project=project, run_id=args.run_id))
                except (ValueError, OSError, HandoffBlocked) as exc:
                    raise ConfigurationError(str(exc)) from exc
                print(json.dumps(payload, ensure_ascii=False, indent=2))
                return 0 if payload.get("HANDOFF_READY") else int(WorkflowExitCode.VALIDATION_GATE_FAILURE)
            from .innovation_structure.pipeline import PROFILE_NAME, solve_innovation_structure

            if args.profile != PROFILE_NAME:
                raise ConfigurationError("UNKNOWN_SOLVE_PROFILE")
            problem_text = ""
            if args.problem:
                problem_path = Path(args.problem)
                if not problem_path.is_file():
                    raise ConfigurationError(f"PROBLEM_FILE_NOT_FOUND: {args.problem}")
                problem_text = problem_path.read_text(encoding="utf-8")
            insight_text = args.insight_text or ""
            source = ""
            if not insight_text and args.insight:
                insight_path = Path(args.insight)
                if not insight_path.is_file():
                    raise ConfigurationError(f"INSIGHT_FILE_NOT_FOUND: {args.insight}")
                insight_text = insight_path.read_text(encoding="utf-8")
                source = str(insight_path.resolve())
            payload = solve_innovation_structure(
                project=project,
                problem=problem_text,
                insight=insight_text,
                run_id=args.run_id,
                insight_source=source,
                insight_origin=args.insight_origin,
            )
        elif args.domain == "competition":
            from .topic_selection import select_topics

            if args.action != "select-topic":
                raise ConfigurationError(
                    f"Unsupported competition action: {args.action}"
                )
            payload = select_topics(
                project=project,
                problem_root=args.problems.resolve(),
                group=args.group,
                profile_path=args.profile.resolve(),
                selection_mode=args.selection_mode,
            )
        elif args.domain == "paper":
            from .paper_strategy.pipeline import (
                audit_paper,
                defense_paper,
                enhance_paper,
                import_nature_revision,
                prepare_nature_handoff,
                prepare_paper,
            )

            if args.action == "abstract":
                from .paper_strategy.abstract_narrative import prepare_abstract, submit_candidate, consume_review, export_abstract
                if args.stage == "prepare":
                    if not args.writer or not args.reviewer:
                        raise ConfigurationError("ABSTRACT_PREPARE_REQUIRES_WRITER_AND_REVIEWER")
                    payload = prepare_abstract(project, args.materials or project / "paper" / "abstract-materials.json", args.writer, args.reviewer)
                elif args.stage == "candidate":
                    if not args.run or not args.response or not args.actor:
                        raise ConfigurationError("ABSTRACT_CANDIDATE_REQUIRES_RUN_RESPONSE_AND_ACTOR")
                    payload = submit_candidate(args.run, args.response, args.actor)
                elif args.stage == "review":
                    if not args.run or not args.response or not args.actor:
                        raise ConfigurationError("ABSTRACT_REVIEW_REQUIRES_RUN_RESPONSE_AND_ACTOR")
                    payload = consume_review(args.run, args.response, args.actor)
                else:
                    if not args.run or not args.renderer or not args.python:
                        raise ConfigurationError("ABSTRACT_EXPORT_REQUIRES_RUN_RENDERER_AND_PYTHON")
                    payload = export_abstract(args.run, args.renderer, args.python)
            elif args.action == "prepare":
                paper_summary = prepare_paper(
                    project=project,
                    question_id=args.question,
                    mode=args.mode,
                )
                payload = paper_summary.to_dict()
            elif args.action == "enhance":
                payload = enhance_paper(
                    project=project,
                    question_id=args.question,
                ).to_dict()
            elif args.action == "nature-handoff":
                payload = prepare_nature_handoff(
                    project=project,
                    question_id=args.question,
                    skill_name=args.skill,
                ).to_dict()
            elif args.action == "import-nature-result":
                payload = import_nature_revision(
                    project=project,
                    handoff_id=args.handoff,
                    result_path=args.result,
                ).to_dict()
            elif args.action == "audit":
                summaries = [
                    item.to_dict()
                    for item in audit_paper(
                        project=project,
                        question_id=args.question,
                        level=args.level,
                    )
                ]
                payload = {
                    "status": (
                        "completed"
                        if summaries and all(item.get("status") == "reviewed" for item in summaries)
                        else "blocked"
                    ),
                    "workflow": "paper_strategy",
                    "summaries": summaries,
                }
            elif args.action == "defense":
                payload = {
                    "status": "completed",
                    "workflow": "paper_strategy",
                    "summaries": [item.to_dict() for item in defense_paper(project=project)],
                }
            elif args.action == "build":
                from .paper_agent.pipeline import build_paper

                approvals = parse_approval_tokens(args.approve)
                try:
                    payload = build_paper(
                        project=project,
                        problem=args.problem,
                        insight=args.insight,
                        insight_text=args.insight_text,
                        approvals=approvals,
                        run_id=args.run_id,
                        existing_paper=args.existing_paper,
                        pack=args.pack,
                        resume=args.resume,
                    )
                except (ValueError, OSError) as exc:
                    if not args.resume:
                        raise
                    raise ConfigurationError(str(exc)) from exc
            elif args.action == "summary-table":
                from .paper_agent.fidelity import render_ablation_table, summarize_claim_tiers
                from .paper_agent.project_pack import load_project_pack
                from .paper_agent.section_contracts import build_question_spine

                pack_payload = load_project_pack(args.pack)
                payload = {
                    "status": "completed",
                    "workflow": "paper_summary_table",
                    "ablation_table": render_ablation_table(pack_payload, question_id=args.question),
                    "claim_tiers": summarize_claim_tiers(pack_payload),
                    "question_spine": build_question_spine(pack_payload),
                }
                if args.output:
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            elif args.action == "residual-diagnosis":
                import csv as _csv
                from .paper_agent.fidelity import diagnose_baseline_dominance

                with args.csv.resolve().open("r", encoding="utf-8-sig", newline="") as handle:
                    rows = list(_csv.DictReader(handle))
                payload = {
                    "status": "completed",
                    "workflow": "paper_residual_diagnosis",
                    **diagnose_baseline_dominance(
                        rows,
                        y_col=args.y_col,
                        baseline_abs_err_col=args.baseline_err_col,
                        candidate_abs_err_col=args.candidate_err_col,
                        baseline_pred_col=args.baseline_pred_col,
                        candidate_pred_col=args.candidate_pred_col,
                        series_id_col=args.series_id_col,
                        baseline_name=args.baseline_name,
                        candidate_name=args.candidate_name,
                    ),
                }
                if args.output:
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            elif args.action == "realize-sections":
                from .paper_agent.fidelity import apply_section_realizations
                from .paper_agent.project_pack import load_project_pack

                pack_payload = load_project_pack(args.pack)
                sections_path = args.sections.resolve()
                sections_payload = json.loads(sections_path.read_text(encoding="utf-8"))
                real_map = None
                boundary_map = None
                if args.realizations:
                    raw_real = json.loads(args.realizations.resolve().read_text(encoding="utf-8"))
                    if "realizations" in raw_real or "boundary_realizations" in raw_real:
                        real_map = raw_real.get("realizations")
                        boundary_map = raw_real.get("boundary_realizations")
                    else:
                        real_map = raw_real
                res = apply_section_realizations(
                    pack_payload,
                    sections_payload,
                    real_map,
                    boundary_realizations=boundary_map,
                )
                if res["status"] == "BLOCKED":
                    raise ConfigurationError(f"REALIZATION_BLOCKED: {json.dumps(res['findings'], ensure_ascii=False)}")
                target_out = (args.output or sections_path).resolve()
                target_out.parent.mkdir(parents=True, exist_ok=True)
                target_out.write_text(json.dumps(sections_payload, ensure_ascii=False, indent=2), encoding="utf-8")
                payload = {
                    "status": "completed",
                    "workflow": "paper_realize_sections",
                    "output_sections": str(target_out),
                    **res,
                }
            elif args.action == "model-strategy":
                from .paper_agent.fidelity import profile_project_datasets, recommend_modeling_strategy

                prob_text = args.problem.resolve().read_text(encoding="utf-8")
                strat = recommend_modeling_strategy(
                    prob_text,
                    data_profiles=profile_project_datasets(project),
                    top_k=args.top_k,
                )
                payload = {
                    "status": "completed",
                    "workflow": "paper_model_strategy",
                    **strat,
                }
                if args.output:
                    args.output.parent.mkdir(parents=True, exist_ok=True)
                    args.output.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
            elif args.action == "init-pack":
                from .paper_agent.fidelity import refresh_pack_receipts, scaffold_paper_pack
                from .paper_agent.project_pack import load_project_pack

                if args.refresh:
                    pack_obj = load_project_pack(args.refresh)
                    sync_res = refresh_pack_receipts(pack_obj, author_response=args.author_response)
                    out_path = (args.output or args.refresh).resolve()
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(json.dumps(pack_obj, ensure_ascii=False, indent=2), encoding="utf-8")
                    payload = {
                        "status": "completed",
                        "workflow": "paper_init_pack_refresh",
                        "output_pack": str(out_path),
                        **sync_res,
                    }
                else:
                    pack_obj = scaffold_paper_pack(
                        project,
                        problem_file=args.problem,
                        title=args.title,
                        user_insight=args.insight,
                        author_response=args.author_response,
                        results_file=args.results,
                        figures_dir=args.figures_dir,
                    )
                    out_path = (args.output or (project / "inputs" / "project-pack.json")).resolve()
                    out_path.parent.mkdir(parents=True, exist_ok=True)
                    out_path.write_text(json.dumps(pack_obj, ensure_ascii=False, indent=2), encoding="utf-8")
                    payload = {
                        "status": "completed",
                        "workflow": "paper_init_pack_scaffold",
                        "output_pack": str(out_path),
                        "title": pack_obj.get("title"),
                        "question_count": len((pack_obj.get("modeling_strategy") or {}).get("questions") or []),
                        "experiment_count": len(pack_obj.get("experiment_records") or []),
                        "figure_count": len(pack_obj.get("figures") or []),
                    }
            elif args.action == "visual-audit":
                from . import paper_visual_audit as _pva

                raw_pdf = args.pdf or args.pdf_pos
                if raw_pdf is None:
                    raise ConfigurationError("paper visual-audit requires a PDF path (positional or --pdf).")
                cols, rows = _pva._parse_grid(args.grid)
                pages = _pva._parse_pages_spec(args.pages) if args.pages else None
                pdf_path = raw_pdf.resolve()
                out_dir = (
                    args.output_dir.resolve()
                    if args.output_dir is not None
                    else (pdf_path.parent / f"{pdf_path.stem}-visual-audit")
                )
                visual_audit_fn = getattr(_pva, "run_visual_audit", _pva.audit_pdf_visual)
                va_kwargs: dict[str, Any] = {
                    "dpi": args.dpi,
                    "cols": cols,
                    "rows": rows,
                    "max_pages": args.max_pages,
                    "max_body_pages": args.max_body_pages,
                    "pages": pages,
                    "min_margin_mm": args.min_margin_mm,
                    "strict": bool(args.strict),
                    "require_embedded_standard_14": bool(args.require_embedded_fonts),
                    "truncate_at_max_pages": bool(args.truncate_at_max_pages),
                }
                if args.workers is not None:
                    va_kwargs["workers"] = args.workers
                va_result = dict(visual_audit_fn(pdf_path, out_dir, **va_kwargs))
                if args.html is not None:
                    from .report_renderer import build_dashboard_from_visual_report, write_html_report

                    html_target = (
                        (out_dir / "qimen-report.html")
                        if args.html == "__AUTO__"
                        else Path(args.html).resolve()
                    )
                    written_html = write_html_report(
                        build_dashboard_from_visual_report(va_result),
                        html_target,
                        allowed_preview_roots=(out_dir.resolve(),),
                    )
                    va_result["html_report_path"] = str(written_html)
                payload = {
                    "workflow": "paper_visual_audit",
                    **va_result,
                }
            elif args.action == "check":
                from .paper_check import run_paper_check

                raw_tex = args.tex or args.tex_pos
                if raw_tex is None:
                    raise ConfigurationError("paper check requires a TeX path (positional or --tex).")
                tex_path = raw_tex.resolve()
                if not tex_path.is_file():
                    raise ConfigurationError(f"TEX_FILE_NOT_FOUND: {tex_path}")
                pdf_path = args.pdf.resolve() if args.pdf is not None else None
                try:
                    result = dict(
                        run_paper_check(
                            tex_path,
                            pdf=pdf_path,
                            contest=args.contest,
                        )
                    )
                except FileNotFoundError as exc:
                    raise ConfigurationError(str(exc)) from exc
                status = str(result.get("status") or "PASS").upper()
                if args.strict and status == "WARN":
                    status = "FAIL"
                result["status"] = status
                payload = {
                    "workflow": "paper_check",
                    "strict": bool(args.strict),
                    **result,
                }
            elif args.action == "lint":
                raw_source = args.file or args.source_pos
                if raw_source is None:
                    raise ConfigurationError("paper lint requires a file path (positional or --file/--tex).")
                lint_result = _run_language_lint_file(raw_source, strict=bool(args.strict))
                payload = {
                    "workflow": "paper_lint",
                    **lint_result,
                }
            elif args.action == "deai":
                from .paper_strategy.deai_audit import run_paper_deai

                raw_source = args.file or args.source_pos
                if raw_source is None:
                    raise ConfigurationError("paper deai requires a file path (positional or --file/--tex).")
                try:
                    deai_result = run_paper_deai(
                        raw_source,
                        verify_against=args.verify_against,
                        language=str(args.language),
                        profile=str(args.profile),
                        max_risk_score=(float(args.max_risk) if args.max_risk is not None else None),
                        emit_brief=args.emit_brief,
                        output_json=args.output,
                        strict=bool(args.strict),
                    )
                except (FileNotFoundError, ValueError) as exc:
                    raise ConfigurationError(str(exc)) from exc
                payload = {
                    "workflow": "paper_deai",
                    **deai_result,
                }
            elif args.action == "qa":
                from .paper_check import run_paper_check

                raw_tex = args.tex or args.tex_pos
                if raw_tex is None and args.pdf is None:
                    raise ConfigurationError(
                        "paper qa requires at least a TeX path (positional or --tex) or a PDF path (--pdf)."
                    )
                tex_path = raw_tex.resolve() if raw_tex is not None else None
                if tex_path is not None and not tex_path.is_file():
                    raise ConfigurationError(f"TEX_FILE_NOT_FOUND: {tex_path}")

                explicit_pdf = args.pdf.resolve() if args.pdf is not None else None
                if explicit_pdf is not None and not explicit_pdf.is_file():
                    raise ConfigurationError(f"PDF_FILE_NOT_FOUND: {explicit_pdf}")

                resolved_pdf: Path | None = explicit_pdf
                if resolved_pdf is None and tex_path is not None:
                    sibling_pdf = tex_path.with_suffix(".pdf")
                    if sibling_pdf.is_file():
                        resolved_pdf = sibling_pdf

                from .core.io import atomic_write_json as write_qa, file_hash as qa_hash
                from .delivery_check import source_hashes

                qa_root = project
                if args.project == Path(".") and (resolved_pdf or tex_path):
                    parent = (resolved_pdf or tex_path).parent
                    if not parent.is_relative_to(project) or parent.name == "paper":
                        qa_root = parent.parent if parent.name == "paper" else parent
                qa_path = qa_root / "outputs" / "paper-qa.json"
                write_qa(qa_path, {"workflow": "paper_qa", "status": "INCOMPLETE"})
                qa_sources = source_hashes(tex_path, resolved_pdf)
                qa_pdf_hash = qa_hash(resolved_pdf) if resolved_pdf else None

                if tex_path is not None:
                    check_kwargs: dict[str, Any] = {
                        "pdf": resolved_pdf,
                        "contest": args.contest,
                    }
                    if args.max_body_pages is not None:
                        try:
                            sig = inspect.signature(run_paper_check)
                            if "max_body_pages" in sig.parameters or any(
                                p.kind == inspect.Parameter.VAR_KEYWORD
                                for p in sig.parameters.values()
                            ):
                                check_kwargs["max_body_pages"] = args.max_body_pages
                        except (TypeError, ValueError):
                            pass
                    try:
                        check_result: dict[str, Any] = dict(
                            run_paper_check(tex_path, **check_kwargs)
                        )
                    except FileNotFoundError as exc:
                        raise ConfigurationError(str(exc)) from exc
                    lint_result = _run_language_lint_file(
                        tex_path,
                        strict=bool(args.strict),
                    )
                else:
                    check_result = {"status": "skipped", "reason": "no_tex_provided"}
                    lint_result = {"status": "skipped", "reason": "no_tex_provided"}

                qa_visual_out_dir: Path | None = None
                if args.skip_visual:
                    visual_result: dict[str, Any] = {"status": "skipped", "reason": "skip_visual_flag"}
                elif resolved_pdf is not None:
                    from . import paper_visual_audit as _pva

                    qa_visual_out_dir = (
                        args.output_dir.resolve()
                        if args.output_dir is not None
                        else (resolved_pdf.parent / f"{resolved_pdf.stem}-visual-audit")
                    )
                    visual_audit_fn = getattr(_pva, "run_visual_audit", _pva.audit_pdf_visual)
                    visual_result = dict(
                        visual_audit_fn(
                            resolved_pdf,
                            qa_visual_out_dir,
                            dpi=args.dpi,
                            max_pages=args.max_pages,
                            max_body_pages=args.max_body_pages,
                            min_margin_mm=args.min_margin_mm,
                            strict=bool(args.strict),
                            require_embedded_standard_14=bool(args.require_embedded_fonts),
                        )
                    )
                else:
                    visual_result = {"status": "skipped", "reason": "pdf_not_found"}

                stage_statuses = [
                    str(stage.get("status") or "").upper()
                    for stage in (check_result, lint_result, visual_result)
                    if str(stage.get("status") or "").lower() != "skipped"
                ]
                if not stage_statuses:
                    overall_status = "FAIL" if args.strict else "WARN"
                elif any(s == "FAIL" for s in stage_statuses) or (
                    args.strict and any(s == "WARN" for s in stage_statuses)
                ):
                    overall_status = "FAIL"
                elif any(s == "WARN" for s in stage_statuses):
                    overall_status = "WARN"
                else:
                    overall_status = "PASS"

                payload = {
                    "workflow": "paper_qa",
                    "status": overall_status,
                    "strict": bool(args.strict),
                    "tex": str(tex_path) if tex_path is not None else None,
                    "pdf": str(resolved_pdf) if resolved_pdf is not None else None,
                    "contest": args.contest or check_result.get("contest"),
                    "stage_summary": {
                        "paper_check": check_result.get("status"),
                        "language_lint": lint_result.get("status"),
                        "visual_audit": visual_result.get("status"),
                    },
                    "stages": {
                        "paper_check": check_result,
                        "language_lint": lint_result,
                        "visual_audit": visual_result,
                    },
                }
                if not stage_statuses:
                    payload["warning"] = "No QA stages executed; all stages were skipped."
                payload["pdf_sha256"] = qa_pdf_hash
                payload["tex_sha256"] = qa_sources
                payload["settings"] = {
                    "max_pages": args.max_pages, "max_body_pages": args.max_body_pages,
                    "min_margin_mm": args.min_margin_mm, "dpi": args.dpi,
                    "require_embedded_fonts": args.require_embedded_fonts,
                }
                write_qa(qa_path, payload)
                if args.html is not None:
                    from .html_report import build_audit_dashboard_data
                    from .report_renderer import write_html_report

                    project_dir = args.project.resolve()
                    if not project_dir.is_dir():
                        project_dir = (
                            resolved_pdf.parent
                            if resolved_pdf is not None
                            else (tex_path.parent if tex_path is not None else Path.cwd())
                        )
                    if args.html == "__AUTO__":
                        base_out = (
                            qa_visual_out_dir
                            if qa_visual_out_dir is not None
                            else (
                                args.output_dir.resolve()
                                if args.output_dir is not None
                                else (
                                    tex_path.parent
                                    if tex_path is not None
                                    else (project_dir / "outputs")
                                )
                            )
                        )
                        html_target = base_out / "qimen-report.html"
                    else:
                        html_target = Path(args.html).resolve()
                    dash = build_audit_dashboard_data(
                        project_dir,
                        pdf=(resolved_pdf if (resolved_pdf is not None and resolved_pdf.is_file()) else None),
                        strict=bool(args.strict),
                        allow_disk_fallback=False,
                        visual_data_override=(
                            visual_result
                            if str(visual_result.get("status") or "").lower() != "skipped"
                            else None
                        ),
                        paper_check_override=(
                            check_result
                            if str(check_result.get("status") or "").lower() != "skipped"
                            else None
                        ),
                        language_lint_override=(
                            lint_result
                            if str(lint_result.get("status") or "").lower() != "skipped"
                            else None
                        ),
                    )
                    preview_roots = (
                        (qa_visual_out_dir.resolve(), project_dir.resolve())
                        if qa_visual_out_dir is not None
                        else (project_dir.resolve(),)
                    )
                    written_html = write_html_report(
                        dash,
                        html_target,
                        allowed_preview_roots=preview_roots,
                    )
                    payload["html_report_path"] = str(written_html)
            elif args.action == "export-typst":
                from .paper_agent._typeset_docx import export_markdown_bundle

                raw_md = args.markdown or args.markdown_pos
                if raw_md is None:
                    raise ConfigurationError("paper export-typst requires a Markdown path (positional or --markdown).")
                payload = {
                    "status": "completed",
                    "workflow": "paper_export_typst",
                    **export_markdown_bundle(
                        raw_md.resolve(),
                        output_dir=args.output_dir.resolve() if args.output_dir else None,
                        contest=args.contest,
                        team_number=args.team_number,
                        problem_code=args.problem_code,
                        language=args.language,
                        contest_year=args.contest_year,
                        compile_pdf=bool(args.compile_pdf),
                        build_docx=False,
                        engine=args.engine,
                        typst_bin=args.typst_bin,
                    ),
                }
            elif args.action == "to-conference":
                from .conference.converter import convert_to_ieee_conference

                raw_src = args.source or args.source_pos
                if raw_src is None:
                    raise ConfigurationError("paper to-conference requires a source path (positional or --source).")
                payload = {
                    "workflow": "paper_to_conference",
                    **convert_to_ieee_conference(
                        source=raw_src.resolve(),
                        output_dir=args.output.resolve() if args.output else None,
                        title=args.title,
                        results_path=args.results.resolve() if args.results else None,
                        figures_dir=args.figures_dir.resolve() if args.figures_dir else None,
                        compile_pdf=bool(args.compile),
                        overwrite=bool(args.overwrite),
                    ),
                }
            else:
                raise ConfigurationError(f"Unsupported paper action: {args.action}")
        elif args.domain == "prediction":
            assert config_path is not None
            try:
                from .prediction.config import load_prediction_config
                from .prediction.pipeline import run_prediction_pipeline
            except ModuleNotFoundError as exc:
                if exc.name in {"numpy", "pandas", "matplotlib", "sklearn"}:
                    raise ConfigurationError(
                        "Prediction dependencies are missing; install the "
                        "'prediction' extra."
                    ) from exc
                raise
            config, validator = _load_config(
                load_prediction_config,
                config_path,
                bundle_resource("schemas", "prediction-config.schema.json"),
            )
            if args.agent:
                from .prediction.agent import run_prediction_agent
                payload = run_prediction_agent(project=project, config_path=config_path,
                                               run_id=args.run_id, resume=args.resume,
                                               max_invocations=args.max_invocations,
                                               max_wall_seconds=args.max_wall_seconds)
            else:
                if args.resume or args.run_id or args.max_wall_seconds is not None:
                    raise ConfigurationError("Prediction recovery and budget options require --agent.")
                summary = run_prediction_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
                payload = {
                    "status": "succeeded",
                    "workflow": "prediction",
                    "experiment_id": summary.experiment_id,
                    "question_id": summary.question_id,
                    "selected_model": summary.selected_model,
                    "project_state": summary.project_state,
                    "manifest": str(summary.manifest_path),
                    "paper_paths": [str(path) for path in summary.paper_paths],
                    "warning_count": summary.warning_count,
                    "config_validator": validator,
                }
        elif args.domain == "optimization":
            assert config_path is not None
            try:
                from .optimization.config import load_optimization_config
                from .optimization.pipeline import run_optimization_pipeline
            except ModuleNotFoundError as exc:
                if exc.name in {"numpy", "scipy", "matplotlib"}:
                    raise ConfigurationError(
                        "Optimization dependencies are missing; install the "
                        "'optimization' extra."
                    ) from exc
                raise
            config, validator = _load_config(
                load_optimization_config,
                config_path,
                bundle_resource("schemas", "optimization-config.schema.json"),
            )
            if args.agent:
                from .optimization.agent import run_optimization_agent
                payload = run_optimization_agent(project=project, config_path=config_path,
                                                 run_id=args.run_id, resume=args.resume,
                                                 max_invocations=args.max_invocations,
                                                 max_wall_seconds=args.max_wall_seconds)
            else:
                if args.resume or args.run_id or args.max_wall_seconds is not None:
                    raise ConfigurationError("Optimization recovery and budget options require --agent.")
                optimization_summary = run_optimization_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
                payload = {
                    "status": "succeeded",
                    "workflow": "optimization",
                    "experiment_id": optimization_summary.experiment_id,
                    "question_id": optimization_summary.question_id,
                    "selected_model": optimization_summary.selected_model,
                    "solution_status": optimization_summary.solution_status,
                    "solver_used": optimization_summary.solver_used,
                    "proven_optimal": optimization_summary.proven_optimal,
                    "project_state": optimization_summary.project_state,
                    "manifest": str(optimization_summary.manifest_path),
                    "paper_paths": [
                        str(path) for path in optimization_summary.paper_paths
                    ],
                    "warning_count": optimization_summary.warning_count,
                    "config_validator": validator,
                }
        elif args.domain == "evaluation":
            assert config_path is not None
            try:
                from .evaluation.config import load_evaluation_config
                from .evaluation.pipeline import run_evaluation_pipeline
            except ModuleNotFoundError as exc:
                if exc.name in {"numpy", "pandas", "matplotlib", "scipy"}:
                    raise ConfigurationError(
                        "Evaluation dependencies are missing; install the "
                        "'evaluation' extra."
                    ) from exc
                raise
            config, validator = _load_config(
                load_evaluation_config,
                config_path,
                bundle_resource("schemas", "evaluation-config.schema.json"),
            )
            evaluation_summary = run_evaluation_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            payload = {
                "status": "succeeded",
                "workflow": "evaluation",
                "experiment_id": evaluation_summary.experiment_id,
                "question_id": evaluation_summary.question_id,
                "selected_weight_method": (
                    evaluation_summary.selected_weight_method
                ),
                "selected_evaluation_method": (
                    evaluation_summary.selected_evaluation_method
                ),
                "normalization_method": evaluation_summary.normalization_method,
                "weight_sum": evaluation_summary.weight_sum,
                "ahp_consistency_ratio": (
                    evaluation_summary.ahp_consistency_ratio
                ),
                "top_objects": list(evaluation_summary.top_objects),
                "rank_stability": evaluation_summary.rank_stability,
                "project_state": evaluation_summary.project_state,
                "manifest": str(evaluation_summary.manifest_path),
                "paper_paths": [
                    str(path) for path in evaluation_summary.paper_paths
                ],
                "warning_count": evaluation_summary.warning_count,
                "unresolved_warning_count": (
                    evaluation_summary.unresolved_warning_count
                ),
                "config_validator": validator,
            }
        elif args.domain == "statistics":
            assert config_path is not None
            try:
                from .statistics.config import load_statistics_config
                from .statistics.pipeline import run_statistics_pipeline
            except ModuleNotFoundError as exc:
                if exc.name in {
                    "numpy",
                    "pandas",
                    "matplotlib",
                    "scipy",
                    "sklearn",
                    "statsmodels",
                }:
                    raise ConfigurationError(
                        "Statistics dependencies are missing; install the "
                        "'statistics' extra."
                    ) from exc
                raise
            config, validator = _load_config(
                load_statistics_config,
                config_path,
                bundle_resource("schemas", "statistics-config.schema.json"),
            )
            statistics_summary = run_statistics_pipeline(
                project=project,
                config=config,
                config_path=config_path,
            )
            payload = {
                "status": "succeeded",
                "workflow": "statistics",
                "experiment_id": statistics_summary.experiment_id,
                "question_id": statistics_summary.question_id,
                "selected_model": getattr(
                    statistics_summary,
                    "selected_model",
                    getattr(statistics_summary, "model_type", None),
                ),
                "sample_size": getattr(statistics_summary, "sample_size", None),
                "project_state": statistics_summary.project_state,
                "manifest": str(statistics_summary.manifest_path),
                "paper_paths": [
                    str(path) for path in statistics_summary.paper_paths
                ],
                "warning_count": statistics_summary.warning_count,
                "unresolved_warning_count": getattr(
                    statistics_summary,
                    "unresolved_warning_count",
                    0,
                ),
                "config_validator": validator,
            }
        else:
            print("[ERROR] Unsupported command.")
            return 2
    except Exception as exc:
        exit_code = exit_code_for_exception(exc)
        print(f"[ERROR:{int(exit_code)}] {type(exc).__name__}: {exc}")
        if exit_code == WorkflowExitCode.INTERNAL_ERROR:
            log_path = _write_internal_error_log(args.project.resolve(), exc)
            if log_path is not None:
                print(f"[DEBUG] Internal traceback: {log_path}")
        return int(exit_code)
    out_text = json.dumps(payload, ensure_ascii=False, indent=2)
    try:
        print(out_text)
    except UnicodeEncodeError:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
            print(out_text)
        else:
            print(json.dumps(payload, ensure_ascii=True, indent=2))
    if (
        args.domain == "paper"
        and args.action == "import-nature-result"
        and payload.get("status") == "rejected"
    ):
        return int(WorkflowExitCode.VALIDATION_GATE_FAILURE)
    if (
        args.domain == "paper"
        and args.action in {"enhance", "audit"}
        and payload.get("status") in {"blocked", "author_input_required"}
    ):
        return int(WorkflowExitCode.VALIDATION_GATE_FAILURE)
    if args.domain == "paper" and args.action == "abstract" and payload.get("status") == "REJECTED":
        return int(WorkflowExitCode.VALIDATION_GATE_FAILURE)
    if args.domain == "paper" and args.action == "build" and payload.get("state") != "COMPLETED":
        return int(WorkflowExitCode.DOMAIN_FAILURE)
    if (
        args.domain == "paper"
        and args.action in {"visual-audit", "check", "lint", "deai", "qa"}
        and payload.get("status") == "FAIL"
    ):
        return 1
    if args.domain == "modeling" and payload.get("state") != "COMPLETED":
        return 1
    if args.domain in {"prediction", "optimization"} and args.agent and payload.get("state") != "COMPLETED":
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
