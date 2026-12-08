"""CLI for converting competition papers into IEEE English conference drafts."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence


def _print_human_convert(result: dict[str, Any]) -> None:
    lang = result.get("language_audit") or {}
    comp = result.get("compilation") or {}
    print(f"Status: {result.get('status')}")
    print(f"Source mode: {result.get('source_mode')}")
    print(f"Output directory: {result.get('output_dir')}")
    print(f"LaTeX manuscript: {result.get('main_tex')}")
    print(f"BibTeX database: {result.get('references_bib')}")
    print(f"Audit ledger: {result.get('audit_json')} | {result.get('audit_md')}")
    print(
        f"Claims: {len(result.get('claim_evidence') or [])} "
        f"(all verified: {result.get('all_claims_verified')}) | "
        f"Figures: {len(result.get('figure_ledger') or [])} | "
        f"CJK leaks: {lang.get('cjk_count', 0)}"
    )
    print(f"Warnings: {len(result.get('warnings') or [])}")
    print(f"Compilation: {comp.get('status', 'COMPILE_SKIPPED')}")
    print(f"Submission TODOs: {len(result.get('submission_todos') or [])}")


def _print_human_audit(result: dict[str, Any]) -> None:
    lang = result.get("language_audit") or {}
    figs = result.get("figure_links") or {}
    print(f"Audit status: {result.get('status')}")
    print(f"Conference directory: {result.get('conference_dir')}")
    print(f"TeX file synced (hash): {result.get('tex_file_synced')}")
    print(
        f"All claims verified: {result.get('all_claims_verified')} "
        f"(unverified claims: {result.get('unverified_claims_count', 0)}, "
        f"figure manifest mismatches: {len(result.get('figure_manifest_mismatches') or [])})"
    )
    print(
        f"BibTeX database: present={result.get('references_bib_present')}, "
        f"synced={result.get('references_bib_synced')}, "
        f"unresolved citations={len(result.get('unresolved_citations') or [])}"
    )
    print(
        f"Figure links: {figs.get('valid', 0)}/{figs.get('total', 0)} valid "
        f"(missing: {len(figs.get('missing') or [])})"
    )
    print(
        f"CJK count: {lang.get('cjk_count', 0)} | "
        f"Unresolved template tokens: {len(lang.get('unresolved_template_tokens') or [])} | "
        f"Ungrounded slogans: {len(lang.get('ungrounded_slogans') or [])}"
    )
    print(f"Remaining author TODOs: {len(lang.get('template_placeholders') or [])}")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="conference",
        description="Convert a QIMEN competition project or Markdown paper into an IEEE conference LaTeX package.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    conv = sub.add_parser("convert", help="Convert competition manuscript/project to IEEE LaTeX")
    conv.add_argument(
        "source_pos",
        nargs="?",
        type=Path,
        default=None,
        metavar="source",
        help="QIMEN project directory or standalone .md file (positional alias for --source)",
    )
    conv.add_argument(
        "--source",
        dest="source_opt",
        type=Path,
        default=None,
        metavar="SOURCE",
        help="QIMEN project directory or standalone .md file",
    )
    conv.add_argument(
        "--output", "--out", "-o",
        dest="output",
        type=Path,
        default=None,
        help="Fresh external output directory (aliases: --output, --out, -o)",
    )
    conv.add_argument("--title", type=str, default=None, help="Optional paper title override")
    conv.add_argument(
        "--results", "--manifest",
        dest="results",
        type=Path,
        default=None,
        help="Optional results-manifest.json path (aliases: --results, --manifest)",
    )
    conv.add_argument("--figures-dir", type=Path, default=None, help="Optional figures directory")
    conv.add_argument("--compile", action="store_true", help="Compile main.tex if a LaTeX compiler is available")
    conv.add_argument("--overwrite", action="store_true", help="Allow writing into an existing non-empty output directory")
    conv.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    aud = sub.add_parser("audit", help="Re-audit a generated IEEE conference output directory")
    aud.add_argument(
        "conference_dir_pos",
        nargs="?",
        type=Path,
        default=None,
        metavar="conference_dir",
        help="Conference output directory (positional alias for --dir)",
    )
    aud.add_argument(
        "--dir",
        dest="conference_dir_opt",
        type=Path,
        default=None,
        metavar="DIR",
        help="Conference output directory",
    )
    aud.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from .converter import audit_conference_dir, convert_to_ieee_conference

    try:
        if args.command == "convert":
            if (
                args.source_pos is not None
                and args.source_opt is not None
                and args.source_pos.expanduser().resolve() != args.source_opt.expanduser().resolve()
            ):
                raise ValueError("CONFLICTING_SOURCE_ARGS: specify either positional 'source' or '--source', not two different paths.")
            source = args.source_opt if args.source_opt is not None else args.source_pos
            if source is None:
                parser.error("the following arguments are required: source (or --source)")
            result = convert_to_ieee_conference(
                source=source,
                output_dir=args.output,
                title=args.title,
                results_path=args.results,
                figures_dir=args.figures_dir,
                compile_pdf=bool(args.compile),
                overwrite=bool(args.overwrite),
            )
            if args.as_json:
                print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
            else:
                _print_human_convert(result)
            return 0

        if (
            args.conference_dir_pos is not None
            and args.conference_dir_opt is not None
            and args.conference_dir_pos.expanduser().resolve() != args.conference_dir_opt.expanduser().resolve()
        ):
            raise ValueError("CONFLICTING_DIR_ARGS: specify either positional 'conference_dir' or '--dir', not two different paths.")
        conference_dir = args.conference_dir_opt if args.conference_dir_opt is not None else args.conference_dir_pos
        if conference_dir is None:
            parser.error("the following arguments are required: conference_dir (or --dir)")
        result = audit_conference_dir(conference_dir)
        if args.as_json:
            print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        else:
            _print_human_audit(result)
        return 1 if result.get("status") == "AUDIT_ISSUES_FOUND" else 0
    except (ValueError, FileExistsError, FileNotFoundError, OSError, KeyError) as exc:
        if getattr(args, "as_json", False):
            print(json.dumps({"status": "ERROR", "detail": str(exc)}, ensure_ascii=False))
        else:
            print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
