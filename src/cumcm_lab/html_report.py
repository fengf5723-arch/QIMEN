"""Unified QIMEN HTML audit dashboard builder and ``qimen report`` CLI."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Sequence

from .core.io import file_hash, utc_now
from .experiments.sidecar_manifest import collect_sidecar_manifest
from .figures.audit import audit_figures_dir
from .paper_visual_audit import DEFAULT_MIN_MARGIN_MM, audit_pdf_visual
from .report_renderer import render_html_report, write_html_report

_UNVERIFIED_Q = frozenset({"not_run", "pending", "planned", "designed_not_run", "skipped", "failed", "infeasible", "unbounded", "error", "rejected", "cancelled", "unverified", "unsupported", "unvalidated", "draft", "incomplete"})
_VERIFIED_Q = frozenset({"validated", "completed", "verified", "passed", "pass"})


def _load_opt_json(path: Path | None) -> dict[str, Any] | None:
    if not path or not path.is_file():
        return None
    try:
        obj = json.loads(path.read_text(encoding="utf-8"))
        return obj if isinstance(obj, dict) else None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError):
        return None


def _load_req_json(path: Path, label: str) -> dict[str, Any]:
    res = Path(path).resolve()
    if not res.is_file():
        raise FileNotFoundError(f"Explicit {label} file not found: {res}")
    try:
        obj = json.loads(res.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Explicit {label} file is unreadable or invalid JSON ({res}): {exc}") from exc
    if not isinstance(obj, dict):
        raise ValueError(f"Explicit {label} JSON must be an object: {res}")
    return obj


def _discover_latest_visual(project: Path) -> Path | None:
    root, cands = project.resolve(), []
    for pat_base, pat in ((root / "outputs", "*/visual-audit-report.json"), (root / "paper", "*/visual-audit-report.json"), (root, "*-visual-audit/visual-audit-report.json")):
        if not pat_base.is_dir():
            continue
        for m in pat_base.glob(pat):
            if m.parent.name.lower() in {"history", "delivery"}:
                continue
            r = m.resolve()
            if r.is_file() and r.is_relative_to(root) and r not in cands:
                cands.append(r)
    return max(cands, key=lambda p: (p.stat().st_mtime, p.as_posix()), default=None)


def _discover_pdf(project: Path) -> Path | None:
    root, cands = project.resolve(), []
    for base, glob_pat in ((root / "paper", "**/*.pdf"), (root / "outputs", "**/*.pdf"), (root, "*.pdf")):
        if not base.is_dir():
            continue
        for p in base.glob(glob_pat):
            try:
                r = p.resolve()
            except OSError:
                continue
            if not r.is_file() or not r.is_relative_to(root):
                continue
            parts = {x.lower() for x in r.relative_to(root).parts[:-1]}
            if (parts & {"figures", "figure", "history", "delivery", "visual-audit"}) or any(x.endswith("-visual-audit") for x in parts):
                continue
            sl = r.stem.lower()
            if not (sl.endswith("ai") or "control" in sl or sl.startswith("fig")):
                cands.append(r)
        if cands and base != root:
            break
    return max(cands, key=lambda p: (p.stat().st_mtime, p.as_posix()), default=None)


def _has_verified_questions(manifest: dict[str, Any] | None) -> bool:
    if not isinstance(manifest, dict) or not isinstance(qs := manifest.get("questions"), dict):
        return False
    for rec in qs.values():
        if not isinstance(rec, dict):
            continue
        if any(str(rec.get(k) or "").strip().lower() in _UNVERIFIED_Q for k in ("status", "validation_status", "verification_status")):
            continue
        if str(rec.get("status") or "").strip().lower() in _VERIFIED_Q or (isinstance(rec.get("selected_model"), str) and rec["selected_model"].strip()) or any(isinstance(rec.get(f), (dict, list)) and bool(rec.get(f)) for f in ("metrics", "key_results")):
            return True
    return False


def _fnd(source: str, code: str, severity: str, message: str, page: int | None = None) -> dict[str, Any]:
    return {"source": source, "code": code, "severity": severity, "page": page, "message": message}


def _is_failed(obj: dict[str, Any] | None) -> bool:
    return isinstance(obj, dict) and str(obj.get("status") or "").strip().upper() in {"FAIL", "FAILED"}


def build_audit_dashboard_data(
    project: Path, *, pdf: Path | None = None, visual_report_path: Path | None = None, manifest_path: Path | None = None,
    delivery_manifest_path: Path | None = None, figure_audit_path: Path | None = None, paper_check_path: Path | None = None,
    run_checks: bool = False, strict: bool = False, dpi: int = 120, min_margin_mm: float = DEFAULT_MIN_MARGIN_MM,
    visual_data_override: dict[str, Any] | None = None, paper_check_override: dict[str, Any] | None = None,
    language_lint_override: dict[str, Any] | None = None, allow_disk_fallback: bool = True,
) -> dict[str, Any]:
    proot = Path(project).resolve()
    if not proot.is_dir():
        raise FileNotFoundError(f"Project directory does not exist: {proot}")
    rpdf: Path | None = None
    if pdf is not None:
        cp = Path(pdf)
        rpdf = cp.resolve() if cp.is_absolute() else (proot / cp).resolve()
        if not rpdf.is_file():
            raise FileNotFoundError(f"PDF file not found: {rpdf}")

    vdata: dict[str, Any] | None = None
    if visual_data_override is not None:
        vdata = dict(visual_data_override)
    elif visual_report_path is not None:
        vdata = _load_req_json(visual_report_path, "visual_report")
    elif run_checks or (rpdf is not None and allow_disk_fallback):
        if tpdf := (rpdf or _discover_pdf(proot)):
            rpdf = tpdf
            vdata = audit_pdf_visual(tpdf, proot / "outputs" / "visual-audit", dpi=dpi, min_margin_mm=min_margin_mm, strict=strict)
    elif allow_disk_fallback:
        vdata = _load_opt_json(_discover_latest_visual(proot))
    if rpdf is None and isinstance(vdata, dict) and vdata.get("pdf_path"):
        rpdf = Path(str(vdata["pdf_path"]))

    mpath = Path(manifest_path).resolve() if manifest_path is not None else (proot / "outputs" / "results-manifest.json" if allow_disk_fallback else None)
    mobj = _load_req_json(mpath, "manifest") if manifest_path is not None else (_load_opt_json(mpath) if allow_disk_fallback else None)
    sc: dict[str, Any] = {"present": False, "verified": None, "tables": [], "figures": [], "scripts": [], "drifted": [], "missing": [], "added": []}
    sc_fnds: list[dict[str, Any]] = []
    if isinstance(mobj, dict) and isinstance(sc_obj := mobj.get("sidecar_artifacts"), dict):
        sc.update(collected_at=sc_obj.get("collected_at"), tables=list(sc_obj.get("tables") or ()), figures=list(sc_obj.get("figures") or ()), scripts=list(sc_obj.get("scripts") or ()))
        try:
            ver = collect_sidecar_manifest(proot, output=mpath, verify=True)
            sc["verified"], sc["present"] = bool(ver.get("verified")), ver.get("error_code") != "EMPTY_SIDECAR_MANIFEST"
            sc["drifted"], sc["missing"], sc["added"] = list(ver.get("drifted") or ()), list(ver.get("missing") or ()), list(ver.get("added") or ())
            if not sc["present"]:
                sc_fnds.append(_fnd("sidecar", "EMPTY_SIDECAR_MANIFEST", "warning", "冻结清单没有可核验的表格、图件或脚本，不能作为交卷依据。"))
            for code, items, label in (("SIDECAR_ARTIFACT_DRIFT", sc["drifted"], "冻结产物哈希漂移（已被修改）"), ("SIDECAR_ARTIFACT_MISSING", sc["missing"], "冻结产物缺失"), ("SIDECAR_ARTIFACT_ADDED", sc["added"], "冻结后新增未登记产物")):
                sc_fnds.extend(_fnd("sidecar", code, "error", f"{label}：{rel}") for rel in items)
        except Exception as exc:
            sc_fnds.append(_fnd("sidecar", "SIDECAR_VERIFICATION_ERROR", "error", f"账本校验失败：{exc}"))
        for tbl in sc["tables"]:
            if isinstance(tbl, dict):
                tp = str(tbl.get("path") or "<table?>")
                if tbl.get("parse_error"):
                    sc_fnds.append(_fnd("sidecar", "SIDECAR_TABLE_QUALITY_WARNING", "warning", f"{tp}: 解析失败: {tbl['parse_error']}"))
                sc_fnds.extend(_fnd("sidecar", "SIDECAR_TABLE_QUALITY_WARNING", "warning", f"{tp}: {msg}") for msg in (tbl.get("data_quality_warnings") or ()))

    has_sc_err = bool(sc["drifted"] or sc["missing"] or sc["added"] or any(f["severity"] == "error" for f in sc_fnds) or (sc["present"] and sc["verified"] is not True))
    has_vq = _has_verified_questions(mobj)
    content_verified = bool(isinstance(mobj, dict) and not has_sc_err and ((sc["present"] is True and sc["verified"] is True) or has_vq))

    fdir = next((proot / r for r in ("figures", "outputs/figures", "paper/figures") if (proot / r).is_dir()), None)
    fig_data = _load_req_json(figure_audit_path, "figure_audit") if figure_audit_path else (audit_figures_dir(fdir) if (run_checks and fdir) else (_load_opt_json(proot / "outputs" / "figure-audit.json") if allow_disk_fallback else None))
    dlv_data = _load_req_json(delivery_manifest_path, "delivery_manifest") if delivery_manifest_path else (_load_opt_json(proot / "outputs/delivery/delivery-manifest.json") if allow_disk_fallback else None)
    pc_data = dict(paper_check_override) if paper_check_override is not None else (_load_req_json(paper_check_path, "paper_check") if paper_check_path else (_load_opt_json(proot / "outputs/paper-check.json") if allow_disk_fallback else None))
    ll_data = dict(language_lint_override) if language_lint_override is not None else None
    qa_data = _load_opt_json(proot / "outputs/paper-qa.json") if allow_disk_fallback else None
    if qa_data and isinstance(stages := qa_data.get("stages"), dict):
        pc_data = pc_data or (stages["paper_check"] if isinstance(stages.get("paper_check"), dict) else None)
        ll_data = ll_data or (stages["language_lint"] if isinstance(stages.get("language_lint"), dict) else None)
        if vdata is None and isinstance(qva := stages.get("visual_audit"), dict) and str(qva.get("status") or "").strip().lower() != "skipped":
            vdata = qva
            if rpdf is None and vdata.get("pdf_path"):
                rpdf = Path(str(vdata["pdf_path"]))

    ev_srcs = [k for k, cond in (("visual-audit", vdata is not None), ("sidecar", sc["present"]), ("results-manifest", not sc["present"] and has_vq), ("figure-audit", fig_data is not None), ("delivery", dlv_data is not None), ("paper-check", pc_data is not None), ("language-lint", ll_data is not None)) if cond]
    findings: list[dict[str, Any]] = []
    source_failed = has_dlv_prob = False
    if qa_data and qa_data.get("status") != "PASS":
        findings.append(_fnd("paper-qa", "PAPER_QA_FAILED", "error", "最新一次论文综合质检未通过或未完成。"))
    if allow_disk_fallback and dlv_data and dlv_data.get("status") == "PASS":
        from .delivery_pack import delivery_problems
        try:
            probs = delivery_problems(proot, dlv_data, qa_data)
        except (OSError, TypeError, ValueError) as exc:
            probs = [("DELIVERY_INVALID", f"无法核验交付文件 {exc}")]
        has_dlv_prob = bool(probs)
        findings.extend(_fnd("delivery", c, "error", m) for c, m in probs)

    def _merge_sub(obj: dict[str, Any] | None, src: str, def_code: str, fail_code: str, fail_msg: str, *, with_path: bool = False) -> None:
        nonlocal source_failed
        if not isinstance(obj, dict):
            return
        before = len(findings)
        for it in obj.get("findings") or obj.get("issues") or ():
            if isinstance(it, dict):
                pref = f"{it['path']}: " if (with_path and it.get("path")) else ""
                sev = str(it.get("severity") or "warning").lower()
                findings.append(_fnd(src, str(it.get("code") or it.get("rule_id") or def_code), "error" if sev in {"error", "fail", "high"} else "warning", f"{pref}{it.get('message') or it.get('detail') or it}", it.get("page") if src == "visual-audit" else None))
            elif it:
                findings.append(_fnd(src, def_code, "warning", str(it)))
        if _is_failed(obj):
            source_failed = True
            if not any(f["severity"] == "error" for f in findings[before:]):
                findings.append(_fnd(src, fail_code, "error", fail_msg))

    _merge_sub(vdata, "visual-audit", "VISUAL_ISSUE", "VISUAL_AUDIT_FAILED", "Visual audit report recorded status=FAIL.")
    findings.extend(sc_fnds)
    _merge_sub(fig_data, "figure-audit", "FIGURE_ISSUE", "FIGURE_AUDIT_FAILED", "Figure audit report recorded status=FAIL.", with_path=True)
    _merge_sub(dlv_data, "delivery", "DELIVERY_ISSUE", "DELIVERY_PACK_FAILED", "Delivery manifest recorded status=FAIL.")
    if isinstance(pc_data, dict):
        before = len(findings)
        for ch in pc_data.get("checks") or ():
            if isinstance(ch, dict) and str(ch.get("status") or "").lower() in {"failed", "fail"}:
                findings.extend(_fnd("paper-check", str(ch.get("name") or "PAPER_CHECK"), "error", str(e)) for e in (ch.get("errors") or ()))
        findings.extend(_fnd("paper-check", "PAPER_CHECK_ERROR", "error", str(e)) for e in (pc_data.get("errors") or ()))
        findings.extend(_fnd("paper-check", "PAPER_CHECK_WARNING", "warning", str(w)) for w in (pc_data.get("warnings") or ()))
        if _is_failed(pc_data):
            source_failed = True
            if not any(f["severity"] == "error" for f in findings[before:]):
                findings.append(_fnd("paper-check", "PAPER_CHECK_FAILED", "error", "Paper check report recorded status=FAIL."))
    _merge_sub(ll_data, "language-lint", "LANGUAGE_LINT", "LANGUAGE_LINT_FAILED", "Language lint stage recorded status=FAIL.")
    if not ev_srcs:
        findings.append(_fnd("report", "NO_AUDIT_EVIDENCE", "error" if strict else "warning", "未检测到任何 QIMEN 审查或数据冻结证据，不能判定可交卷；请先运行检查或附加 --run。"))

    files_verified = False
    if allow_disk_fallback and ev_srcs:
        paper = next((d for d in (dlv_data or {}).get("deliverables", []) if isinstance(d, dict) and d.get("role") == "paper_pdf"), {})
        vis = vdata or {}
        exp_sha = vis.get("pdf_sha256")
        packed = (proot / p if not (p := Path(str(paper["path"]))).is_absolute() else p) if paper.get("path") else None
        if vis.get("status") == "PASS" and (dlv_data or {}).get("status") == "PASS" and exp_sha and paper.get("sha256") and vis.get("page_count") and vis.get("page_count") == paper.get("page_count"):
            if bool(rpdf and rpdf.is_file() and packed and packed.is_file() and exp_sha == paper["sha256"] == file_hash(rpdf) == file_hash(packed)):
                files_verified = not has_dlv_prob
            else:
                findings.append(_fnd("delivery", "DELIVERY_PDF_MISMATCH", "error", "质检与打包的 PDF 不一致或文件已缺失，请重新核对。"))
        elif not source_failed:
            findings.append(_fnd("report", "INCOMPLETE_DELIVERY", "warning", "尚缺同一份 PDF 的版面质检或打包通过记录，暂不能确认交卷。"))

    if files_verified and not content_verified:
        findings.append(_fnd("report", "CONTENT_VERIFICATION_PENDING", "warning", "文件与版面检查通过，但缺少结果清单（results-manifest.json）或逐问实验核对记录；请核对每问作答与实验数据后再确认交卷。"))

    findings.sort(key=lambda f: (0 if f["severity"] == "error" else 1, f["page"] if isinstance(f.get("page"), int) else 999999, str(f.get("code") or "")))
    pages = list((vdata or {}).get("pages") or ())
    ec, wc = sum(1 for f in findings if f["severity"] == "error"), sum(1 for f in findings if f["severity"] == "warning")
    status = "FAIL" if (source_failed or ec > 0 or (strict and wc > 0)) else ("WARN" if wc > 0 else "PASS")
    sub_ready = bool(files_verified and content_verified and status == "PASS")
    rstate = "BLOCKED" if status == "FAIL" else ("READY" if sub_ready else ("FILES_PASSED_CONTENT_PENDING" if files_verified and not content_verified else "INCOMPLETE"))
    return {
        "schema_version": 1, "status": status, "submission_ready": sub_ready, "files_verified": files_verified,
        "content_verified": content_verified, "readiness_state": rstate, "project_name": proot.name, "project_root": str(proot),
        "pdf_name": rpdf.name if rpdf else "未指定 PDF", "generated_at": utc_now(), "strict": bool(strict),
        "summary": {
            "page_count": int((vdata or {}).get("page_count") or len(pages)),
            "ok_pages": sum(1 for p in pages if isinstance(p, dict) and p.get("status") == "OK"),
            "warn_pages": sum(1 for p in pages if isinstance(p, dict) and p.get("status") == "WARN"),
            "fail_pages": sum(1 for p in pages if isinstance(p, dict) and p.get("status") == "FAIL"),
            "error_count": ec, "warning_count": wc,
        },
        "findings": findings, "visual_audit": vdata, "sidecar": sc, "figure_audit": fig_data, "delivery": dlv_data, "paper_check": pc_data,
    }


def generate_html_report(
    project: Path, output_path: Path | None = None, *, pdf: Path | None = None, run_checks: bool = False,
    strict: bool = False, dpi: int = 120, min_margin_mm: float = DEFAULT_MIN_MARGIN_MM, embed_images: bool = True, max_page_width: int = 920,
) -> dict[str, Any]:
    proot = Path(project).resolve()
    data = build_audit_dashboard_data(proot, pdf=pdf, run_checks=run_checks, strict=strict, dpi=dpi, min_margin_mm=min_margin_mm)
    target = (proot / "outputs" / "qimen-report.html").resolve() if output_path is None else (Path(output_path).resolve() if Path(output_path).is_absolute() else (proot / output_path).resolve())
    written = write_html_report(data, target, embed_images=embed_images, max_page_width=max_page_width, allowed_preview_roots=(proot,))
    return {
        "status": data["status"], "submission_ready": data["submission_ready"], "files_verified": data["files_verified"],
        "content_verified": data["content_verified"], "readiness_state": data["readiness_state"],
        "html_path": str(written), "size_bytes": int(written.stat().st_size), "project_name": data["project_name"], "pdf_name": data["pdf_name"], **data["summary"],
    }


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="qimen report", description="Generate a self-contained offline interactive HTML paper audit dashboard.")
    p.add_argument("project_pos", nargs="?", type=Path, default=None, metavar="PROJECT")
    p.add_argument("--project", dest="project_opt", type=Path, default=None)
    p.add_argument("--pdf", type=Path, default=None)
    p.add_argument("--out", "--output", dest="output", type=Path, default=None)
    p.add_argument("--run", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.add_argument("--dpi", type=int, default=120)
    p.add_argument("--no-embed-images", action="store_true")
    p.add_argument("--json", action="store_true", dest="as_json")
    try:
        args = p.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2
    if args.project_pos and args.project_opt and args.project_pos.resolve() != args.project_opt.resolve():
        print("Conflicting project arguments: pass either PROJECT or --project.", file=sys.stderr)
        return 2
    proj = args.project_opt or args.project_pos or Path(".")
    if not proj.is_dir():
        print(f"Project directory does not exist: {proj}", file=sys.stderr)
        return 2
    try:
        res = generate_html_report(proj, output_path=args.output, pdf=args.pdf, run_checks=bool(args.run), strict=bool(args.strict), dpi=int(args.dpi), embed_images=not bool(args.no_embed_images))
    except (FileNotFoundError, ValueError, ImportError, OSError, RuntimeError) as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 2
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # type: ignore[attr-defined]
    except Exception:
        pass
    print(json.dumps(res, ensure_ascii=False, indent=2) if args.as_json else f"[{res['status']}] HTML Report: {res['html_path']} ({res['size_bytes']/1024:.1f} KB, {res['page_count']} page(s), {res['error_count']} error(s), {res['warning_count']} warning(s))")
    return 1 if res["status"] == "FAIL" else 0


__all__ = ["build_audit_dashboard_data", "generate_html_report", "main", "render_html_report"]

if __name__ == "__main__":
    raise SystemExit(main())
