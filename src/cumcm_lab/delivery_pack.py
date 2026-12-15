"""Official competition delivery packager, AI declaration generator, and manifest freezer."""
from __future__ import annotations

import argparse, hashlib, json, os, re, shutil, sys, tempfile, zipfile
from pathlib import Path
from typing import Any

from .contest_profiles import DELIVERY_SUPPORTED_CONTESTS, ContestProfile, format_official_filenames, get_contest_profile, resolve_contest_profile
from .core.io import atomic_write_json as _core_atomic_write_json, file_hash as _sha256_file, utc_now as _utc_now_iso
from .core.optional_deps import load_pymupdf as _core_load_pymupdf
from .delivery_check import _normalize_contest, qa_problem
from .experiments.sidecar_manifest import _extract_recorded_hashes, is_default_sidecar_entry

SUPPORTED_CONTESTS: tuple[str, ...] = DELIVERY_SUPPORTED_CONTESTS
_ZIP_PREFIXES = ("src/", "code/", "scripts/", "outputs/tables/", "figures/", "outputs/figures/", "paper/figures/")
EXCLUDED_DIR_NAMES: frozenset[str] = frozenset({"__pycache__", ".venv", "venv", ".git", ".hg", ".svn", ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".ipynb_checkpoints", "delivery"})
EXCLUDED_SUFFIXES: frozenset[str] = frozenset({".xlsb", ".xlsx", ".xls", ".npz", ".npy", ".aux", ".log", ".out", ".toc", ".fdb_latexmk", ".fls", ".bbl", ".blg", ".pyc", ".pyo", ".pdf", ".zip", ".tmp", ".bak", ".swp", ".nav", ".snm", ".vrb", ".lof", ".lot", ".idx", ".ilg", ".ind", ".bcf"})
EXCLUDED_COMPOUND_SUFFIXES: tuple[str, ...] = (".synctex.gz", ".run.xml")
_PAPER_EXTS = frozenset({".tex", ".bib", ".cls", ".sty"})


class DeliveryPackError(Exception):
    """Base error for delivery pack assembly failures."""


class OutputDirectoryNotEmptyError(DeliveryPackError, FileExistsError):
    """Raised when an existing output directory is non-empty and overwrite=False."""


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent); tp = Path(tmp)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh: fh.write(content)
        tp.replace(path)
    except Exception:
        tp.unlink(missing_ok=True); raise


def _zip_and_hash(dest_zip: Path, entries: list[tuple[Path, str]]) -> dict[str, str]:
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=f".{dest_zip.name}.", suffix=".tmp", dir=dest_zip.parent)
    os.close(fd); tz, hashes = Path(tmp), {}
    try:
        with zipfile.ZipFile(tz, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for src, arc in entries:
                zi = zipfile.ZipInfo.from_file(src, arcname=arc); zi.compress_type = zipfile.ZIP_DEFLATED; h = hashlib.sha256()
                with src.open("rb") as sf, zf.open(zi, "w") as df:
                    while chunk := sf.read(1024 * 1024): h.update(chunk); df.write(chunk)
                hashes[arc] = h.hexdigest()
        os.replace(tz, dest_zip)
    except Exception:
        tz.unlink(missing_ok=True); raise
    return hashes


def _count_pdf_pages(pdf_path: Path) -> int | None:
    if (pymupdf := _core_load_pymupdf(required=False)) is None: return None
    try:
        with pdf_path.open("rb") as fh:
            if fh.read(5) != b"%PDF-": return None
        with pymupdf.open(pdf_path, filetype="pdf") as doc:
            if not doc.is_pdf or doc.needs_pass or doc.page_count < 1: return None
            for pg in doc: _ = pg.rect
            return int(doc.page_count)
    except (OSError, RuntimeError, ValueError):
        return None


def _official_filenames(contest: str, problem_code: str, team_number: str, *, profile: ContestProfile | None = None) -> dict[str, str]:
    return format_official_filenames(contest, problem_code, team_number, profile=profile)


def _resolve_in(project: Path, path: Path) -> Path:
    c = Path(path); return c.resolve() if c.is_absolute() else ((project / c).resolve() if (project / c).exists() else c.resolve())


def _resolve_out(project: Path, path: Path) -> Path:
    c = Path(path); return c.resolve() if c.is_absolute() else (project / c).resolve()


def _is_excluded(rel_parts: tuple[str, ...], name: str) -> bool:
    low = name.lower()
    return any(p.lower() in EXCLUDED_DIR_NAMES or p.startswith(".") for p in rel_parts[:-1]) or low.startswith(".") or any(low.endswith(s) for s in EXCLUDED_COMPOUND_SUFFIXES) or Path(low).suffix in EXCLUDED_SUFFIXES


def _discover_paper_pdf(project: Path, nested_out: Path | None) -> Path | None:
    cands = []
    for base in (project / "paper", project / "outputs"):
        if not base.is_dir(): continue
        for p in base.rglob("*.pdf"):
            try: r = p.resolve()
            except OSError: continue
            if not r.is_file() or not r.is_relative_to(project) or (nested_out and r.is_relative_to(nested_out)): continue
            if any(x.lower() in {"figures", "figure", "history", "delivery"} for x in r.relative_to(project).parts[:-1]): continue
            sl = r.stem.lower()
            if not (sl.endswith("ai") or "control" in sl or sl.startswith("fig")): cands.append(r)
    return max(cands, key=lambda i: (i.stat().st_mtime, i.as_posix()), default=None)


def _discover_paper_tex(project: Path, pdf: Path, explicit: Path | None) -> Path | None:
    if explicit is not None: return _resolve_in(project, explicit)
    for c in (pdf.with_suffix(".tex"), pdf.parent / "main.tex", project / "paper/main.tex"):
        if c.is_file(): return c.resolve()
    if (pdir := project / "paper").is_dir() and len(texs := [p.resolve() for p in sorted(pdir.glob("*.tex")) if p.is_file() and not p.stem.lower().endswith("ai")]) == 1:
        return texs[0]
    return None


def _collect_support_files(project: Path, nested_out: Path | None, paper_tex: Path | None) -> tuple[list[tuple[Path, str]], list[str]]:
    inc, exc, raw_root = {}, set(), (project / "data").resolve()
    in_out = lambda p: nested_out is not None and p.is_relative_to(nested_out)

    def _walk(root: Path, *, exts: frozenset[str] | None = None) -> None:
        if not root.is_dir(): return
        for cur, dirs, fns in os.walk(root):
            cp = Path(cur).resolve()
            if in_out(cp): dirs[:] = []; continue
            kept = []
            for d in sorted(dirs):
                rd, dp = cp / d, (cp / d).resolve()
                if not dp.is_relative_to(project) or dp.is_relative_to(raw_root): exc.add((rd.relative_to(project).as_posix() if rd.is_relative_to(project) else d) + "/")
                elif in_out(dp) or d.lower() in EXCLUDED_DIR_NAMES or d.startswith("."): exc.add(dp.relative_to(project).as_posix() + "/")
                else: kept.append(d)
            dirs[:] = kept
            for fn in sorted(fns):
                rf, fp = cp / fn, (cp / fn).resolve()
                if not fp.is_relative_to(project) or fp.is_relative_to(raw_root): exc.add(rf.relative_to(project).as_posix() if rf.is_relative_to(project) else fn); continue
                if in_out(fp): continue
                rel = fp.relative_to(project)
                if _is_excluded(rel.parts, fn): exc.add(rel.as_posix())
                elif exts is None or fp.suffix.lower() in exts: inc[rel.as_posix()] = fp

    for tr in ("src", "code", "scripts", "outputs/tables", "figures", "outputs/figures", "paper/figures"): _walk(project / tr)
    _walk(project / "paper", exts=_PAPER_EXTS)
    if raw_root.is_dir():
        for p in sorted(raw_root.rglob("*")):
            if p.is_file():
                try: rp = p.resolve(); exc.add(rp.relative_to(project).as_posix() if rp.is_relative_to(project) else p.name)
                except OSError: pass
    for tf in sorted(project.iterdir()):
        if tf.is_file() and tf.suffix.lower() in _PAPER_EXTS:
            try:
                rt = tf.resolve()
                if rt.is_relative_to(project): inc[rt.relative_to(project).as_posix()] = rt
                else: exc.add(tf.name)
            except OSError: pass
    if paper_tex and paper_tex.is_file() and (rtex := paper_tex.resolve()).is_relative_to(project) and not _is_excluded(rtex.relative_to(project).parts, rtex.name):
        inc[rtex.relative_to(project).as_posix()] = rtex
    return sorted(((p, a) for a, p in inc.items()), key=lambda x: x[1]), sorted(exc)


def _escape_latex(text: str) -> str:
    rep = {"\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$", "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}", "~": r"\textasciitilde{}", "^": r"\textasciicircum{}"}
    return "".join(rep.get(c, c) for c in str(text))


def render_ai_declaration_tex(*, contest: str = "apmcm", problem_code: str = "A", team_number: str = "0000", contest_year: str = "2026", tools: list[dict[str, str]] | None = None, statement: str | None = None, profile: ContestProfile | None = None) -> str:
    cn = _normalize_contest(contest); prof = profile or get_contest_profile(cn); label = prof.display_name if prof else cn.upper()
    prob, team, yr = _escape_latex(re.sub(r"[^A-Za-z0-9]", "", problem_code).upper() or "A"), _escape_latex(team_number.strip() or "0000"), _escape_latex(contest_year.strip() or "2026")
    rows = tools or [{"tool": "LLM Assistant", "version": "Specify version", "purpose": "Refactoring, checks, and polishing", "verification": "Independently verified by team"}]
    rtex = "\n".join(f"{_escape_latex(i.get('tool') or i.get('name') or 'Unspecified')} & {_escape_latex(i.get('version') or i.get('provider') or '-')} & {_escape_latex(i.get('purpose') or i.get('scope') or '-')} & {_escape_latex(i.get('verification') or 'Verified')} \\\\" for i in rows)
    stmt = _escape_latex(statement or "We declare all AI tools used are truthfully listed above; all derivations, code, figures, and numbers were independently verified by our team.")
    return f"\\documentclass[11pt,a4paper]{{article}}\n\\usepackage[margin=2.5cm]{{geometry}}\n\\usepackage[T1]{{fontenc}}\n\\usepackage[utf8]{{inputenc}}\n\\usepackage{{booktabs,tabularx,array}}\n\\begin{{document}}\n\\begin{{center}}\n{{\\Large\\bfseries {yr} {label} AI Usage Declaration}}\\\\[0.5em]\n{{\\normalsize Problem Choice: \\textbf{{{prob}}} \\quad|\\quad Team Control Number: \\textbf{{{team}}}}}\n\\end{{center}}\n\\section*{{1. Summary of AI Tools Used}}\n\\begin{{tabularx}}{{\\textwidth}}{{p{{3.0cm}} p{{2.6cm}} X X}}\n\\toprule\n\\textbf{{Tool / Model}} & \\textbf{{Version}} & \\textbf{{Purpose \\& Scope}} & \\textbf{{Human Verification}} \\\\\n\\midrule\n{rtex}\n\\bottomrule\n\\end{{tabularx}}\n\\section*{{2. Integrity Statement}}\n{stmt}\n\\end{{document}}\n"


def _render_manifest_md(p: dict[str, Any]) -> str:
    lines = ["# Delivery Manifest", "", f"- **Status**: `{p['status']}` | **Contest**: `{p['contest']}` | **Problem**: `{p['problem_code']}` | **Team**: `{p['team_number']}` | **Pages**: `{p['paper_page_count']}`", "", "## Final Deliverables", "", "| Role | Filename | Size | Pages/Entries | SHA-256 |", "| --- | --- | ---: | ---: | --- |"]
    for d in p["deliverables"]:
        extra = f"{d['page_count']} pages" if d.get("page_count") is not None else (f"{d['entry_count']} files" if d.get("entry_count") is not None else "-")
        lines.append(f"| `{d['role']}` | `{d['filename']}` | {d['size_bytes']} | {extra} | `{d['sha256']}` |")
    if p["findings"]: lines.extend(["", "## Findings", *(f"- **[{f['severity'].upper()}]** `{f['code']}`: {f['message']}" for f in p["findings"])])
    lines.extend(["", "## Frozen SHA-256", *([f"- `{k}`: `{v}`" for k, v in p["freeze_sha256"].items()] or ["- _(none)_"]), ""])
    return "\n".join(lines)


def _ensure_out_writable(out_dir: Path, *, overwrite: bool) -> None:
    if out_dir.is_symlink() and not out_dir.is_dir(): raise DeliveryPackError(f"Broken symlink: {out_dir}")
    if out_dir.exists():
        if not out_dir.is_dir(): raise DeliveryPackError(f"Output path is not a directory: {out_dir}")
        if not overwrite:
            try:
                with os.scandir(out_dir) as it: has_any = next(it, None) is not None
            except OSError as exc: raise DeliveryPackError(f"Cannot inspect {out_dir}: {exc}") from exc
            if has_any: raise OutputDirectoryNotEmptyError(f"Output directory is not empty: {out_dir} (pass --overwrite)")


def _verify_strict_sidecar(project_root: Path) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    mp = project_root / "outputs/results-manifest.json"
    if not mp.exists() and not mp.is_symlink(): return None, []
    if (mp.is_symlink() and not mp.exists()) or mp.is_dir() or not mp.is_file():
        return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": f"Sidecar manifest unreadable: {mp}"}]
    try: mobj = json.loads(mp.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": f"Cannot parse {mp.name}: {exc}"}]
    if not isinstance(mobj, dict): return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": "Sidecar manifest must be a JSON object."}]
    if "sidecar_artifacts" not in mobj: return None, []
    if not isinstance(mobj.get("sidecar_artifacts"), dict): return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": "'sidecar_artifacts' must be a JSON object."}]
    try:
        from .experiments.sidecar_manifest import collect_sidecar_manifest
        ver = collect_sidecar_manifest(project_root, verify=True)
    except Exception as exc:
        return None, [{"code": "SIDECAR_VERIFICATION_ERROR", "severity": "error", "message": f"Sidecar verification failed: {exc}"}]
    if not isinstance(ver, dict): return None, [{"code": "SIDECAR_VERIFICATION_ERROR", "severity": "error", "message": "Invalid verification response."}]
    if ver.get("error_code") == "EMPTY_SIDECAR_MANIFEST": return ver, [{"code": "EMPTY_SIDECAR_MANIFEST", "severity": "error", "message": "Empty sidecar manifest."}]
    if ver.get("verified") is True:
        warns = [{"code": "SIDECAR_TABLE_QUALITY_WARNING", "severity": "warning", "message": f"{t.get('path', '<table?>')}: {msg}"} for t in (mobj["sidecar_artifacts"].get("tables") or ()) if isinstance(t, dict) for msg in (*t.get("data_quality_warnings", ()), *([f"Parse error: {t['parse_error']}"] if t.get("parse_error") else ()))]
        return {**ver, "_verified_freeze_sha256": _extract_recorded_hashes(mobj)}, warns
    if ver.get("error"): return ver, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": str(ver["error"])}]
    fnds = [{"code": "SIDECAR_ARTIFACT_DRIFT", "severity": "error", "message": f"Frozen artifact drifted: {r}"} for r in ver.get("drifted", [])]
    fnds.extend({"code": "SIDECAR_ARTIFACT_MISSING", "severity": "error", "message": f"Frozen artifact missing: {r}"} for r in ver.get("missing", []))
    fnds.extend({"code": "SIDECAR_ARTIFACT_ADDED", "severity": "error", "message": f"Untracked artifact added: {r}"} for r in ver.get("added", []))
    return ver, fnds or [{"code": "SIDECAR_VERIFICATION_FAILED", "severity": "error", "message": "Sidecar verification failed."}]


def _mk_payload(status: str, proot: Path, odir: Path, cn: str, prob: str, team: str, pcnt: int | None, rpdf: Path, rtex: Path | None, delivs: list[dict[str, Any]], freeze: dict[str, str], exc: list[str], zc: list[str], fnds: list[dict[str, str]], mj: Path | None, mm: Path | None, scv: dict[str, Any] | None = None) -> dict[str, Any]:
    out: dict[str, Any] = {
        "schema_version": 1, "status": status, "generated_at": _utc_now_iso(), "project": str(proot), "output_dir": str(odir),
        "contest": cn, "problem_code": prob, "team_number": team, "paper_page_count": pcnt, "paper_source_pdf": str(rpdf),
        "paper_source_tex": str(rtex) if rtex else None, "deliverables": delivs, "freeze_sha256": freeze,
        "excluded_patterns": sorted([*EXCLUDED_SUFFIXES, *EXCLUDED_COMPOUND_SUFFIXES, *(f"{d}/" for d in EXCLUDED_DIR_NAMES)]),
        "excluded_files": exc, "zip_contents": zc, "findings": fnds,
        "error_count": sum(1 for i in fnds if i["severity"] == "error"), "warning_count": sum(1 for i in fnds if i["severity"] == "warning"),
        "manifest_json": str(mj) if mj else None, "manifest_md": str(mm) if mm else None,
    }
    if scv is not None: out["sidecar_verification"] = scv
    return out


def build_delivery_pack(
    project: Path, *, contest: str | None = None, problem_code: str = "A", team_number: str = "0000",
    paper_pdf: Path | None = None, paper_tex: Path | None = None, ai_pdf: Path | None = None,
    control_sheet: Path | None = None, output_dir: Path | None = None, strict: bool = False,
    overwrite: bool = False, contest_config: Path | str | None = None,
) -> dict[str, Any]:
    proot = Path(project).resolve()
    if not proot.is_dir(): raise FileNotFoundError(f"Project directory does not exist: {proot}")
    odir = _resolve_out(proot, output_dir) if output_dir is not None else (proot / "outputs/delivery").resolve()
    if odir == proot: raise ValueError(f"Output directory cannot be project root: {odir}")
    _ensure_out_writable(odir, overwrite=overwrite)
    nested_out = odir if odir.is_relative_to(proot) else None
    prof = resolve_contest_profile(contest, project_root=proot, config_path=contest_config)
    if prof is None and contest is None:
        prof = resolve_contest_profile("apmcm", project_root=proot, config_path=contest_config)
    cn, prob, team = (prof.contest_id if prof else _normalize_contest(contest or "apmcm")), (re.sub(r"[^A-Za-z0-9]", "", problem_code).upper() or "A"), (re.sub(r"[^A-Za-z0-9_-]", "", team_number.strip()) or "0000")
    names = _official_filenames(cn, prob, team, profile=prof)
    rpdf = _resolve_in(proot, paper_pdf) if paper_pdf is not None else _discover_paper_pdf(proot, nested_out)
    if rpdf is None or not rpdf.is_file(): raise FileNotFoundError(f"Paper PDF not found in {proot}.")
    rai = _resolve_in(proot, ai_pdf) if ai_pdf is not None else None
    if rai is not None and not rai.is_file(): raise FileNotFoundError(f"AI PDF not found: {rai}")
    rctrl = _resolve_in(proot, control_sheet) if control_sheet is not None else None
    if rctrl is not None and not rctrl.is_file(): raise FileNotFoundError(f"Control sheet not found: {rctrl}")
    rtex, findings = _discover_paper_tex(proot, rpdf, paper_tex), []
    if rtex and rtex.is_file():
        from .paper_check import collect_tex_dependencies
        newest = max(collect_tex_dependencies(rtex, exclude={rpdf.resolve()}) or {rtex}, key=lambda i: i.stat().st_mtime)
        if (delta := newest.stat().st_mtime - rpdf.stat().st_mtime) > 1.0:
            findings.append({"code": "STALE_PDF_OLDER_THAN_TEX", "severity": "error" if strict else "warning", "message": f"Paper PDF ({rpdf.name}) is older than {newest.name} by {delta:.1f}s."})
    qa_path = proot / "outputs/paper-qa.json"; qa_hash = _sha256_file(qa_path) if qa_path.is_file() else None
    if qa_hash:
        try: issue = qa_problem(q if isinstance(q := json.loads(qa_path.read_text(encoding="utf-8")), dict) else {}, rpdf, rtex, cn)
        except (OSError, ValueError) as exc: issue = f"论文质检记录无法核验 {exc}"
        if issue: findings.append({"code": "PAPER_QA_INVALID", "severity": "error" if strict else "warning", "message": issue})
    res_path = proot / "outputs/results-manifest.json"; res_hash = _sha256_file(res_path) if res_path.is_file() else None
    scv, verified_sc = None, None
    if strict:
        scv, sc_f = _verify_strict_sidecar(proot)
        if isinstance(scv, dict) and "_verified_freeze_sha256" in scv: verified_sc = dict(scv.pop("_verified_freeze_sha256"))
        findings.extend(sc_f)
    if any(i["severity"] == "error" for i in findings):
        return _mk_payload("FAIL", proot, odir, cn, prob, team, None, rpdf, rtex, [], {}, [], [], findings, None, None, scv)

    existed = odir.exists(); odir.mkdir(parents=True, exist_ok=True); staged, commits = [], []
    def _stage(dest: Path) -> Path:
        fd, tmp = tempfile.mkstemp(prefix=f".{dest.name}.stage.", suffix=".tmp", dir=odir); os.close(fd); p = Path(tmp); staged.append(p); return p
    def _stage_copy(src: Path, dest: Path) -> Path:
        if src.resolve() == dest.resolve(): return src
        sp = _stage(dest); shutil.copy2(src, sp); commits.append((sp, dest)); return sp
    def _cleanup() -> None:
        for sp in staged: sp.unlink(missing_ok=True)
        if not existed:
            try: odir.rmdir()
            except OSError: pass

    entries, exc_files = _collect_support_files(proot, nested_out, rtex)
    dzip = odir / names["support_zip"]; szip = _stage(dzip); commits.append((szip, dzip))
    try:
        zhashes = _zip_and_hash(szip, entries); zc = [a for _, a in entries]
        if strict and verified_sc is not None:
            toctou = []
            for arc, ah in sorted(zhashes.items()):
                if (eh := verified_sc.get(arc)) is not None and ah != eh: toctou.append({"code": "SIDECAR_TOCTOU_DRIFT", "severity": "error", "message": f"TOCTOU drift: {arc}"})
                elif eh is None and is_default_sidecar_entry(arc): toctou.append({"code": "SIDECAR_TOCTOU_ADDED", "severity": "error", "message": f"TOCTOU added: {arc}"})
            for earc in sorted(verified_sc):
                if earc not in zhashes and is_default_sidecar_entry(earc) and ((earc.startswith(_ZIP_PREFIXES) and Path(earc).suffix.lower() not in EXCLUDED_SUFFIXES) or not ((c := (proot / earc).resolve()).is_relative_to(proot) and c.is_file())):
                    toctou.append({"code": "SIDECAR_TOCTOU_MISSING", "severity": "error", "message": f"TOCTOU missing: {earc}"})
            if toctou:
                _cleanup(); findings.extend(toctou)
                return _mk_payload("FAIL", proot, odir, cn, prob, team, None, rpdf, rtex, [], {}, exc_files, [], findings, None, None, scv)
        def _entry(role: str, sp: Path, fp: Path, *, pages: int | None = None, ecnt: int | None = None) -> dict[str, Any]:
            return {"role": role, "filename": fp.name, "path": str(fp), "size_bytes": int(sp.stat().st_size), "sha256": _sha256_file(sp), **({"page_count": pages} if pages is not None or role in {"paper_pdf", "ai_pdf", "control_sheet"} else {}), **({"entry_count": ecnt} if ecnt is not None else {})}
        dpdf = odir / names["paper_pdf"]; spdf = _stage_copy(rpdf, dpdf); pcnt = _count_pdf_pages(spdf)
        delivs = [_entry("paper_pdf", spdf, dpdf, pages=pcnt), _entry("support_zip", szip, dzip, ecnt=len(zc))]
        if rai is not None:
            dai = odir / names["ai_pdf"]; sai = _stage_copy(rai, dai); delivs.append(_entry("ai_pdf", sai, dai, pages=_count_pdf_pages(sai)))
        if rctrl is not None:
            dctrl = odir / (rctrl.name if rctrl.name not in {d["filename"] for d in delivs} else f"control_{rctrl.name}")
            sctrl = _stage_copy(rctrl, dctrl); delivs.append(_entry("control_sheet", sctrl, dctrl, pages=_count_pdf_pages(sctrl) if dctrl.suffix.lower() == ".pdf" else None))
        for item in delivs:
            if item["role"] != "support_zip" and (item["role"] != "control_sheet" or Path(item["filename"]).suffix.lower() == ".pdf") and not item.get("page_count"):
                findings.append({"code": "INVALID_PDF" if _core_load_pymupdf(required=False) else "PDF_PARSER_MISSING", "severity": "error", "message": f"{item['role']} ({item['filename']}): unreadable PDF."})
        if any(i["severity"] == "error" for i in findings):
            _cleanup(); return _mk_payload("FAIL", proot, odir, cn, prob, team, pcnt, rpdf, rtex, [], {}, exc_files, [], findings, None, None, scv)
        mj, mm = odir / "delivery-manifest.json", odir / "DELIVERY_MANIFEST.md"
        payload = _mk_payload("WARN" if any(i["severity"] == "warning" for i in findings) else "PASS", proot, odir, cn, prob, team, pcnt, rpdf, rtex, delivs, dict(zhashes), exc_files, zc, findings, mj, mm, scv)
        payload["qa_sha256"], payload["results_sha256"] = qa_hash, res_hash
        md_txt = _render_manifest_md(payload)
        for sp, fd in commits: os.replace(sp, fd)
        _core_atomic_write_json(mj, payload, sort_keys=False, allow_nan=False); _atomic_write_text(mm, md_txt)
        return payload
    except Exception:
        _cleanup(); raise


def delivery_problems(root: Path, delivery: dict[str, Any], qa: dict | None) -> list[tuple[str, str]]:
    errors, pdf = [], Path(str(delivery.get("paper_source_pdf") or ""))
    tex = Path(delivery["paper_source_tex"]) if delivery.get("paper_source_tex") else None
    if not qa: errors.append(("PAPER_QA_MISSING", "缺少综合质检记录，请先执行 paper qa。"))
    elif prob := qa_problem(qa, pdf, tex, str(delivery.get("contest", ""))): errors.append(("PAPER_QA_INVALID", prob))
    elif not tex or not qa.get("contest"): errors.append(("PAPER_QA_INCOMPLETE", "请补做带赛事参数的正文及语言检查。"))
    elif delivery.get("qa_sha256") != _sha256_file(root / "outputs/paper-qa.json"): errors.append(("PAPER_QA_CHANGED", "质检记录已变化，请重新打包。"))
    roles = set()
    for it in delivery.get("deliverables") or ():
        if not isinstance(it, dict): errors.append(("DELIVERY_INVALID", "交付清单格式不正确。")); continue
        roles.add(it.get("role")); p = root / str(it.get("path") or "")
        if not p.is_file() or not it.get("sha256") or _sha256_file(p) != it["sha256"]: errors.append(("DELIVERY_FILE_MISMATCH", f"交付文件缺失或已变化：{p.name}。"))
    if not {"paper_pdf", "support_zip"} <= roles: errors.append(("DELIVERY_INCOMPLETE", "缺少论文或支撑材料压缩包。"))
    out = Path(delivery["output_dir"]) if delivery.get("output_dir") else root / "outputs/delivery"
    man = root / "outputs/results-manifest.json"
    if {a: _sha256_file(p) for p, a in _collect_support_files(root, out, tex)[0]} != delivery.get("freeze_sha256") or (_sha256_file(man) if man.is_file() else None) != delivery.get("results_sha256"):
        errors.append(("SUPPORT_OUTDATED", "支撑材料或结果清单与打包时不一致，请重新打包。"))
    return errors


def _print_utf8(text: str) -> None:
    try: sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except Exception: pass
    print(text)


def _emit_err(exc: Exception, *, as_json: bool, code: str) -> None:
    if as_json: _print_utf8(json.dumps({"status": "FAIL", "error_code": code, "error": str(exc), "findings": [{"code": code, "severity": "error", "message": str(exc)}], "error_count": 1, "warning_count": 0}, ensure_ascii=False, indent=2))
    else: print(f"Delivery pack failed: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="qimen delivery"); sub = p.add_subparsers(dest="action", required=True)
    pk = sub.add_parser("pack")
    pk.add_argument("project_pos", nargs="?", type=Path, default=None); pk.add_argument("--project", dest="project_opt", type=Path, default=None)
    pk.add_argument("--contest", default=None); pk.add_argument("--contest-config", type=Path, default=None)
    pk.add_argument("--problem-code", default="A"); pk.add_argument("--team-number", default="0000"); pk.add_argument("--contest-year", default="2026")
    pk.add_argument("--paper-pdf", type=Path, default=None); pk.add_argument("--paper-tex", type=Path, default=None)
    pk.add_argument("--ai-pdf", type=Path, default=None); pk.add_argument("--control-sheet", type=Path, default=None)
    pk.add_argument("--output-dir", "--out", dest="output_dir", type=Path, default=None); pk.add_argument("--overwrite", action="store_true")
    pk.add_argument("--strict", action="store_true"); pk.add_argument("--emit-ai-tex", type=Path, default=None); pk.add_argument("--json", action="store_true", dest="as_json")
    try: args = p.parse_args(argv)
    except SystemExit as exc: return int(exc.code) if isinstance(exc.code, int) else 2
    if args.project_pos and args.project_opt and args.project_pos.resolve() != args.project_opt.resolve():
        print("Conflicting project arguments.", file=sys.stderr); return 2
    if (proj := args.project_opt or args.project_pos) is None: print("Missing --project <dir>", file=sys.stderr); return 2
    if not proj.is_dir(): _emit_err(FileNotFoundError(f"Project not found: {proj}"), as_json=bool(args.as_json), code="PROJECT_NOT_FOUND"); return 2
    prof = resolve_contest_profile(args.contest, project_root=proj.resolve(), config_path=args.contest_config)
    eff_contest = prof.contest_id if prof else (args.contest or "apmcm")
    ai_tex = render_ai_declaration_tex(contest=eff_contest, problem_code=args.problem_code, team_number=args.team_number, contest_year=args.contest_year, profile=prof) if args.emit_ai_tex else None
    try:
        res = build_delivery_pack(proj, contest=args.contest, contest_config=args.contest_config, problem_code=args.problem_code, team_number=args.team_number, paper_pdf=args.paper_pdf, paper_tex=args.paper_tex, ai_pdf=args.ai_pdf, control_sheet=args.control_sheet, output_dir=args.output_dir, strict=bool(args.strict), overwrite=bool(args.overwrite))
    except OutputDirectoryNotEmptyError as exc: _emit_err(exc, as_json=bool(args.as_json), code="OUTPUT_DIR_NOT_EMPTY"); return 1
    except DeliveryPackError as exc: _emit_err(exc, as_json=bool(args.as_json), code="DELIVERY_PACK_ERROR"); return 1
    except FileNotFoundError as exc:
        if ai_tex and not args.paper_pdf and not args.ai_pdf and not args.control_sheet and "Paper PDF not found" in str(exc):
            if args.strict and (sf := _verify_strict_sidecar(proj.resolve())[1]):
                _emit_err(DeliveryPackError("; ".join(i["message"] for i in sf)), as_json=bool(args.as_json), code=sf[0]["code"]); return 1
            ap = _resolve_out(proj.resolve(), args.emit_ai_tex); _atomic_write_text(ap, ai_tex)
            _print_utf8(json.dumps({"status": "EMITTED_AI_TEX", "ai_tex_path": str(ap), "contest": _normalize_contest(eff_contest), "problem_code": args.problem_code, "team_number": args.team_number}, ensure_ascii=False, indent=2) if args.as_json else f"[EMITTED_AI_TEX] {ap}")
            return 0
        _emit_err(exc, as_json=bool(args.as_json), code="FILE_NOT_FOUND"); return 1
    except Exception as exc: _emit_err(exc, as_json=bool(args.as_json), code="DELIVERY_PACK_FAILED"); return 1
    if ai_tex and res["status"] != "FAIL":
        ap = _resolve_out(proj.resolve(), args.emit_ai_tex); _atomic_write_text(ap, ai_tex); res["ai_tex_path"] = str(ap)
    if args.as_json: _print_utf8(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        _print_utf8(f"[{res['status']}] delivery={res['output_dir']} pages={res['paper_page_count']} deliverables={len(res['deliverables'])} zip_files={len(res['zip_contents'])}")
        for f in res["findings"]: _print_utf8(f"  [{f['severity'].upper()}] {f['code']}: {f['message']}")
    return 1 if res["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
