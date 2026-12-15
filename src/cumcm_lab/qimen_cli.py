"""Unified QIMEN 2.0.0 CLI entrypoint with lazy imports and automatic trace logging."""
from __future__ import annotations

import argparse, importlib, json, os, sys
from pathlib import Path
from typing import Any, Sequence

from . import __version__
from .runtime.origin import inspect_runtime_origin
from .runtime.resources import locate_bundle_root

_ENGINES = ("prediction", "optimization", "evaluation", "statistics", "mechanistic")
_TOP_COMMANDS = ("doctor", "smoke", "manifest", "figure", "paper", "delivery", "report", "timeline", "trace", "conference", *_ENGINES)
_TRACE_MAP = {
    **{(e, "run"): ("qimen-experiment", "end") for e in _ENGINES},
    ("figure", "render"): ("qimen-figure", "end"), ("figure", "audit"): ("qimen-figure", "end"),
    ("manifest", "collect"): ("qimen-experiment", "end"), ("paper", "deai"): ("qimen-trust", "end"),
    ("paper", "check"): ("qimen-review", "end"), ("paper", "lint"): ("qimen-review", "end"),
    ("paper", "visual-audit"): ("qimen-review", "end"), ("paper", "qa"): ("qimen-review", "end"),
    ("paper", "export-typst"): ("qimen-typesetter", "end"), ("paper", "export-docx"): ("qimen-typesetter", "end"),
    ("paper", "export-latex"): ("qimen-typesetter", "end"), ("paper", "to-conference"): ("qimen-delivery", "end"),
    ("delivery", "pack"): ("qimen-delivery", "end"),
}
_HELP_ZH = (
    "命令分组速览 (QIMEN 2.0.0):\n"
    "  ① 五步查账封卷门禁: doctor | smoke | manifest collect --verify | figure list/render/audit\n"
    "     paper deai/check/lint/visual-audit/qa (排版: export-typst/export-docx/export-latex/to-conference)\n"
    "     delivery pack | report (支持 contest-profile.json / --contest-config 动态赛规)\n"
    "  ② 五大科学计算引擎: prediction | optimization | evaluation | statistics | mechanistic\n"
    "  ③ 进度与会议扩展:   timeline | trace | conference (毕业论文独立入口: thesis)"
)
_HELP_ASCII = (
    "Command Groups (QIMEN 2.0.0):\n"
    "  [1] 5-Step QA & Delivery: doctor | smoke | manifest collect --verify | figure list/render/audit\n"
    "      paper deai/check/lint/visual-audit/qa (export-typst/export-docx/export-latex/to-conference)\n"
    "      delivery pack | report (dynamic contest-profile.json / --contest-config)\n"
    "  [2] 5 Scientific Engines: prediction | optimization | evaluation | statistics | mechanistic\n"
    "  [3] Timeline & Extensions: timeline | trace | conference (thesis CLI: thesis)"
)


def _print_json(payload: Any) -> None:
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception: pass
    try: print(json.dumps(payload, ensure_ascii=False, indent=2))
    except UnicodeEncodeError: print(json.dumps(payload, ensure_ascii=True, indent=2))


def _parser() -> argparse.ArgumentParser:
    root = argparse.ArgumentParser(prog="qimen")
    sub = root.add_subparsers(dest="domain", required=True).add_parser("paper").add_subparsers(dest="action", required=True)
    deai = sub.add_parser("deai")
    deai.add_argument("source", type=Path); deai.add_argument("--verify-against", type=Path, default=None)
    deai.add_argument("--language", default="auto"); deai.add_argument("--profile", choices=("competition", "thesis"), default="competition")
    deai.add_argument("--max-risk", type=float, default=None); deai.add_argument("--emit-brief", type=Path, default=None)
    deai.add_argument("--output", "--out", dest="output", type=Path, default=None); deai.add_argument("--strict", action="store_true")
    lint = sub.add_parser("lint")
    lint.add_argument("files", nargs="+", type=Path); lint.add_argument("--ledger", type=Path, default=None); lint.add_argument("--strict", action="store_true")
    qa = sub.add_parser("qa")
    qa.add_argument("--project", type=Path, default=None); qa.add_argument("--tex", type=Path, default=None); qa.add_argument("--pdf", type=Path, default=None)
    qa.add_argument("--contest", default=None); qa.add_argument("--contest-config", type=Path, default=None)
    qa.add_argument("--out", "--output-dir", dest="out", type=Path, default=None); qa.add_argument("--dpi", type=int, default=150)
    qa.add_argument("--max-pages", type=int, default=None); qa.add_argument("--max-body-pages", type=int, default=None)
    qa.add_argument("--min-margin-mm", type=float, default=12.0); qa.add_argument("--workers", type=int, default=None)
    qa.add_argument("--skip-visual", action="store_true"); qa.add_argument("--strict", action="store_true")
    qa.add_argument("--html", nargs="?", const="__AUTO__", default=None)
    return root


def _run_paper_qa(args: argparse.Namespace) -> int:
    from .contest_profiles import resolve_contest_profile
    from .core.io import atomic_write_json, file_hash
    from .delivery_check import source_hashes
    from .paper_check import run_paper_check
    from .paper_strategy.language_lint import lint_language
    from .paper_visual_audit import audit_pdf_visual

    proj = args.project.resolve() if args.project else None
    tex = args.tex.resolve() if args.tex else None
    pdf = args.pdf.resolve() if args.pdf else (tex.with_suffix(".pdf") if tex and tex.with_suffix(".pdf").is_file() else None)
    base_dir = proj or (tex.parent if tex else (pdf.parent if pdf else Path.cwd()))
    prof = resolve_contest_profile(args.contest, project_root=base_dir, config_path=args.contest_config, max_body_pages=args.max_body_pages, max_total_pages=args.max_pages)
    stages: dict[str, dict[str, Any]] = {"paper_check": {"status": "skipped"}, "language_lint": {"status": "skipped"}, "visual_audit": {"status": "skipped"}}
    if tex and tex.is_file():
        stages["paper_check"] = run_paper_check(tex, pdf=pdf, contest=args.contest, contest_config=args.contest_config, max_body_pages=args.max_body_pages, max_total_pages=args.max_pages)
        issues = lint_language(tex.read_text(encoding="utf-8", errors="replace"))
        stages["language_lint"] = {"status": "FAIL" if (issues and args.strict) else ("WARN" if issues else "PASS"), "finding_count": len(issues), "findings": issues}
    if not args.skip_visual and pdf and pdf.is_file():
        va_out = args.out.resolve() if args.out else ((proj / "outputs/visual-audit") if proj else (pdf.parent / f"{pdf.stem}-visual-audit"))
        stages["visual_audit"] = audit_pdf_visual(
            pdf, va_out, dpi=args.dpi,
            max_pages=args.max_pages if args.max_pages is not None else (prof.default_max_total_pages if prof else None),
            max_body_pages=args.max_body_pages if args.max_body_pages is not None else (prof.default_max_body_pages if prof else None),
            min_margin_mm=args.min_margin_mm, strict=bool(args.strict), workers=args.workers,
        )
    summary = {k: str(v.get("status", "skipped")) for k, v in stages.items()}
    executed = [s for s in summary.values() if s.lower() != "skipped"]
    warn_msg = "No QA stages executed; all stages were skipped." if not executed else None
    status = ("FAIL" if args.strict else "WARN") if not executed else ("FAIL" if (any(s == "FAIL" for s in executed) or (args.strict and any(s == "WARN" for s in executed))) else ("WARN" if any(s == "WARN" for s in executed) else "PASS"))
    contest_out = (stages["paper_check"].get("contest") if summary["paper_check"] != "skipped" else None) or (prof.contest_id if prof else args.contest)
    payload: dict[str, Any] = {
        "workflow": "paper_qa", "status": status, "contest": contest_out, "tex": str(tex) if tex else None, "pdf": str(pdf) if pdf else None,
        "pdf_sha256": file_hash(pdf) if (pdf and pdf.is_file()) else None, "tex_sha256": source_hashes(tex, pdf) if (tex and tex.is_file()) else {},
        "stage_summary": summary, "stages": stages, **({"warning": warn_msg} if warn_msg else {}),
    }
    if proj and proj.is_dir(): atomic_write_json(proj / "outputs/paper-qa.json", payload, sort_keys=False)
    if args.html is not None:
        from .html_report import build_audit_dashboard_data
        from .report_renderer import write_html_report
        dash = build_audit_dashboard_data(
            base_dir, pdf=pdf, strict=bool(args.strict), allow_disk_fallback=False,
            visual_data_override=stages["visual_audit"] if summary["visual_audit"] != "skipped" else None,
            paper_check_override=stages["paper_check"] if summary["paper_check"] != "skipped" else None,
            language_lint_override=stages["language_lint"] if summary["language_lint"] != "skipped" else None,
        )
        ht = (base_dir / "outputs/qimen-report.html") if args.html == "__AUTO__" else Path(args.html)
        payload["html_report_path"] = str(write_html_report(dash, ht, allowed_preview_roots=tuple(r for r in (base_dir, args.out.resolve() if args.out else None) if r)))
    _print_json(payload)
    return 1 if status == "FAIL" else 0


def _dispatch_paper(argv: list[str]) -> int:
    if not argv or argv[0] in {"-h", "--help"}:
        print("usage: qimen paper {deai,check,lint,visual-audit,qa,export-typst,export-docx,export-latex,to-conference} [options]"); return 0
    act, rest = argv[0], argv[1:]
    if act == "check": return importlib.import_module("cumcm_lab.paper_check").main(rest)
    if act == "visual-audit": return importlib.import_module("cumcm_lab.paper_visual_audit").main(rest, default_json=True, workflow="paper_visual_audit")
    if act in {"export-typst", "export-docx", "export-latex"}: return getattr(importlib.import_module("cumcm_lab.paper_agent"), act.replace("-", "_") + "_main")(rest)
    if act == "to-conference": return importlib.import_module("cumcm_lab.conference.cli").main(rest)
    if act in {"deai", "lint", "qa"}:
        try: args = _parser().parse_args(["paper", act, *rest])
        except SystemExit as exc: return int(exc.code) if isinstance(exc.code, int) else 2
        if act == "deai":
            from .paper_strategy.deai_audit import run_paper_deai
            rep = run_paper_deai(args.source, verify_against=args.verify_against, language=args.language, profile=args.profile, max_risk_score=args.max_risk, emit_brief=args.emit_brief, output_json=args.output, strict=bool(args.strict))
            _print_json(rep); return 1 if rep["status"] == "FAIL" else 0
        if act == "lint":
            from .paper_strategy.language_lint import lint_language
            from .paper_strategy.number_lint import lint_text_numbers
            ledger = json.loads(args.ledger.read_text(encoding="utf-8")) if args.ledger else None
            docs = [{"path": str(fp), "language_findings": lint_language(txt := fp.read_text(encoding="utf-8", errors="replace")), **({"number_lint": lint_text_numbers(txt, ledger)} if ledger is not None else {})} for fp in args.files]
            n_err = sum(len(d["language_findings"]) + d.get("number_lint", {}).get("untraced_count", 0) for d in docs)
            st = "FAIL" if (n_err and args.strict) else ("WARN" if n_err else "PASS")
            _print_json({"status": st, "finding_count": n_err, "documents": docs}); return 1 if st == "FAIL" else 0
        return _run_paper_qa(args)
    print(f"Unknown paper action: {act}", file=sys.stderr); return 2


def _maybe_auto_trace(args: list[str], rc: int) -> None:
    if rc == 2 or os.environ.get("QIMEN_NO_AUTO_TRACE") == "1" or len(args) < 2 or "-h" in args or "--help" in args or (key := (args[0], args[1])) not in _TRACE_MAP:
        return
    pstr = next((args[i + 1] for i in range(2, len(args) - 1) if args[i] == "--project"), None) or next((t.split("=", 1)[1] for t in args[2:] if t.startswith("--project=")), None)
    if not pstr or not (proj := Path(pstr)).is_dir() or (proj / "thesis-project.json").exists() or not any((proj / m).exists() for m in ("qimen-trace.jsonl", "outputs", "paper", "src")):
        return
    skill, ev = _TRACE_MAP[key]
    from .qimen_timeline import record_cli_trace
    record_cli_trace(proj, skill=skill, event=("end" if rc != 0 else ev), status=("失败" if rc != 0 else "完成"), note=f"qimen {key[0]} {key[1]}")


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args == ["--version"]: print(f"QIMEN {__version__}"); return 0
    if not args or args[0] in {"-h", "--help"}:
        p = argparse.ArgumentParser(prog="qimen", description="QIMEN 2.0.0 mathematical modeling & QA CLI")
        p.add_argument("command", nargs="?", choices=_TOP_COMMANDS); p.add_argument("--version", action="store_true"); p.print_help(); print()
        try: _HELP_ZH.encode(getattr(sys.stdout, "encoding", None) or "utf-8"); print(_HELP_ZH)
        except UnicodeEncodeError: print(_HELP_ASCII)
        return 0
    try: origin = inspect_runtime_origin(locate_bundle_root())
    except Exception: origin = inspect_runtime_origin()
    if origin.get("contaminated"): print("ENVIRONMENT_CONTAMINATION_DETECTED\n" + str(origin.get("detail")), file=sys.stderr); return 2
    cmd, rest = args[0], args[1:]
    if cmd == "paper": rc = _dispatch_paper(rest)
    elif cmd == "figure":
        mod = importlib.import_module("cumcm_lab.figures")
        rc = mod.main(rest) if hasattr(mod, "main") else (importlib.import_module("cumcm_lab.figures.audit").main(rest[1:]) if rest[:1] == ["audit"] else 2)
    elif cmd in {"timeline", "trace"}: rc = importlib.import_module("cumcm_lab.qimen_timeline").main(args)
    elif cmd in _ENGINES: rc = importlib.import_module(f"cumcm_lab.{cmd}").main(rest)
    elif (mod_name := {"doctor": "cumcm_lab.qimen_doctor", "smoke": "cumcm_lab.qimen_smoke", "manifest": "cumcm_lab.experiments.sidecar_manifest", "delivery": "cumcm_lab.delivery_pack", "report": "cumcm_lab.html_report", "conference": "cumcm_lab.conference.cli"}.get(cmd)):
        rc = importlib.import_module(mod_name).main(rest)
    else:
        print(f"Unknown command: {cmd}. Run `qimen --help`.", file=sys.stderr); return 2
    _maybe_auto_trace(args, rc)
    return rc


if __name__ == "__main__":
    raise SystemExit(main())
