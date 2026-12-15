"""CLI for converting competition papers into IEEE English conference drafts."""
from __future__ import annotations

import argparse, json, sys
from pathlib import Path
from typing import Any, Sequence


def _print_convert(r: dict[str, Any]) -> None:
    lang, comp = r.get("language_audit") or {}, r.get("compilation") or {}
    print(f"Status: {r.get('status')} | Mode: {r.get('source_mode')} | Dir: {r.get('output_dir')}\n"
          f"TeX: {r.get('main_tex')} | Bib: {r.get('references_bib')} | Audit: {r.get('audit_json')}\n"
          f"Claims: {len(r.get('claim_evidence') or [])} (verified={r.get('all_claims_verified')}) | "
          f"Figures: {len(r.get('figure_ledger') or [])} | CJK: {lang.get('cjk_count', 0)} | Compile: {comp.get('status', 'COMPILE_SKIPPED')}")


def _print_audit(r: dict[str, Any]) -> None:
    lang, figs = r.get("language_audit") or {}, r.get("figure_links") or {}
    print(f"Audit status: {r.get('status')} | Dir: {r.get('conference_dir')}\n"
          f"TeX synced: {r.get('tex_file_synced')} | Claims verified: {r.get('all_claims_verified')} (unverified={r.get('unverified_claims_count', 0)})\n"
          f"Bib: present={r.get('references_bib_present')}, synced={r.get('references_bib_synced')}, unresolved={len(r.get('unresolved_citations') or [])}\n"
          f"Figures: {figs.get('valid', 0)}/{figs.get('total', 0)} valid | CJK: {lang.get('cjk_count', 0)} | TODOs: {len(lang.get('template_placeholders') or [])}")


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="conference", description="Convert competition papers (.md/.tex) into IEEEtran LaTeX packages.")
    sub = p.add_subparsers(dest="command", required=True)
    conv = sub.add_parser("convert", help="Convert competition manuscript/project to IEEE LaTeX")
    conv.add_argument("source_pos", nargs="?", type=Path, default=None, metavar="source")
    conv.add_argument("--source", dest="source_opt", type=Path, default=None)
    conv.add_argument("--output", "--out", "-o", dest="output", type=Path, default=None)
    conv.add_argument("--title", type=str, default=None)
    conv.add_argument("--results", "--manifest", dest="results", type=Path, default=None)
    conv.add_argument("--figures-dir", type=Path, default=None)
    conv.add_argument("--compile", action="store_true")
    conv.add_argument("--overwrite", action="store_true")
    conv.add_argument("--json", action="store_true", dest="as_json")
    aud = sub.add_parser("audit", help="Re-audit a generated IEEE conference output directory")
    aud.add_argument("conference_dir_pos", nargs="?", type=Path, default=None, metavar="conference_dir")
    aud.add_argument("--dir", dest="conference_dir_opt", type=Path, default=None)
    aud.add_argument("--json", action="store_true", dest="as_json")
    return p


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    from .converter import audit_conference_dir, convert_to_ieee_conference
    try:
        if args.command == "convert":
            if args.source_pos and args.source_opt and args.source_pos.expanduser().resolve() != args.source_opt.expanduser().resolve():
                raise ValueError("CONFLICTING_SOURCE_ARGS: specify either positional 'source' or '--source'.")
            source = args.source_opt or args.source_pos
            if source is None:
                parser.error("the following arguments are required: source (or --source)")
            res = convert_to_ieee_conference(source=source, output_dir=args.output, title=args.title, results_path=args.results,
                                             figures_dir=args.figures_dir, compile_pdf=bool(args.compile), overwrite=bool(args.overwrite))
            print(json.dumps(res, ensure_ascii=False, indent=2, default=str)) if args.as_json else _print_convert(res)
            return 0
        if args.conference_dir_pos and args.conference_dir_opt and args.conference_dir_pos.expanduser().resolve() != args.conference_dir_opt.expanduser().resolve():
            raise ValueError("CONFLICTING_DIR_ARGS: specify either positional 'conference_dir' or '--dir'.")
        cdir = args.conference_dir_opt or args.conference_dir_pos
        if cdir is None:
            parser.error("the following arguments are required: conference_dir (or --dir)")
        res = audit_conference_dir(cdir)
        print(json.dumps(res, ensure_ascii=False, indent=2, default=str)) if args.as_json else _print_audit(res)
        return 1 if res.get("status") == "AUDIT_ISSUES_FOUND" else 0
    except (ValueError, FileExistsError, FileNotFoundError, OSError, KeyError) as exc:
        print(json.dumps({"status": "ERROR", "detail": str(exc)}, ensure_ascii=False)) if getattr(args, "as_json", False) else print(f"[ERROR] {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
