"""Official competition delivery packager, AI declaration generator, and manifest freezer."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .core.io import atomic_write_json as _core_atomic_write_json, file_hash as _core_file_hash
from .core.optional_deps import load_pymupdf as _core_load_pymupdf
from .delivery_check import _normalize_contest, qa_problem
from .experiments.sidecar_manifest import _extract_recorded_hashes, is_default_sidecar_entry

SUPPORTED_CONTESTS: tuple[str, ...] = ("apmcm", "cumcm", "mcm-icm", "mathorcup")
_ZIP_COLLECTED_PREFIXES: tuple[str, ...] = (
    "src/", "code/", "scripts/", "outputs/tables/", "figures/", "outputs/figures/", "paper/figures/",
)

EXCLUDED_DIR_NAMES: frozenset[str] = frozenset({
    "__pycache__", ".venv", "venv", ".git", ".hg", ".svn",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "node_modules", ".ipynb_checkpoints", "delivery",
})
EXCLUDED_SUFFIXES: frozenset[str] = frozenset({
    ".xlsb", ".xlsx", ".xls", ".npz", ".npy", ".aux", ".log", ".out", ".toc",
    ".fdb_latexmk", ".fls", ".bbl", ".blg", ".pyc", ".pyo", ".pdf", ".zip",
    ".tmp", ".bak", ".swp", ".nav", ".snm", ".vrb", ".lof", ".lot", ".idx", ".ilg", ".ind", ".bcf",
})
EXCLUDED_COMPOUND_SUFFIXES: tuple[str, ...] = (".synctex.gz", ".run.xml")
_PAPER_SOURCE_EXTENSIONS: frozenset[str] = frozenset({".tex", ".bib", ".cls", ".sty"})


class DeliveryPackError(Exception):
    """Base error for delivery pack assembly failures."""


class OutputDirectoryNotEmptyError(DeliveryPackError, FileExistsError):
    """Raised when an existing output directory is non-empty and overwrite=False."""


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sha256_file(path: Path, chunk_size: int = 1024 * 1024) -> str:
    return _core_file_hash(path, chunk_size=chunk_size)


def _atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    temporary = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        temporary.replace(path)
    except Exception:
        temporary.unlink(missing_ok=True)
        raise


def _atomic_write_json(path: Path, payload: Any) -> None:
    _core_atomic_write_json(path, payload, sort_keys=False, allow_nan=False)


def _zip_and_hash_entries(
    dest_zip: Path,
    support_entries: list[tuple[Path, str]],
    *,
    chunk_size: int = 1024 * 1024,
) -> dict[str, str]:
    """Stream each support file into ``dest_zip`` once while computing its exact SHA-256."""
    dest_zip.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{dest_zip.name}.", suffix=".tmp", dir=dest_zip.parent)
    os.close(fd)
    tmp_zip = Path(tmp_name)
    zipped_hashes: dict[str, str] = {}
    try:
        with zipfile.ZipFile(tmp_zip, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
            for src_path, arcname in support_entries:
                zinfo = zipfile.ZipInfo.from_file(src_path, arcname=arcname)
                zinfo.compress_type = zipfile.ZIP_DEFLATED
                hasher = hashlib.sha256()
                with src_path.open("rb") as src_handle, zf.open(zinfo, "w") as dst_handle:
                    while chunk := src_handle.read(chunk_size):
                        hasher.update(chunk)
                        dst_handle.write(chunk)
                zipped_hashes[arcname] = hasher.hexdigest()
        os.replace(tmp_zip, dest_zip)
    except Exception:
        tmp_zip.unlink(missing_ok=True)
        raise
    return zipped_hashes


def _try_load_pymupdf() -> Any | None:
    return _core_load_pymupdf(required=False)


def _safe_resolve(entry: str) -> Path | None:
    try:
        return Path(entry).resolve()
    except OSError:
        return None


def _count_pdf_pages(pdf_path: Path) -> int | None:
    """Only count pages a PDF reader can open, not page markers in raw bytes."""
    pymupdf = _try_load_pymupdf()
    if pymupdf is None:
        return None
    try:
        with pdf_path.open("rb") as stream:
            if stream.read(5) != b"%PDF-":
                return None
        with pymupdf.open(pdf_path, filetype="pdf") as doc:
            if not doc.is_pdf or doc.needs_pass or doc.page_count < 1:
                return None
            for page in doc:
                _ = page.rect
            return int(doc.page_count)
    except (OSError, RuntimeError, ValueError):
        return None


def _official_filenames(contest: str, problem_code: str, team_number: str) -> dict[str, str]:
    contest_norm = _normalize_contest(contest)
    problem = re.sub(r"[^A-Za-z0-9]", "", problem_code).upper() or "A"
    team = re.sub(r"[^A-Za-z0-9_-]", "", team_number.strip()) or "0000"
    if contest_norm == "apmcm":
        stem = f"{problem}apmcm{team}"
        return {"paper_pdf": f"{stem}.pdf", "support_zip": f"{stem}fj.zip", "ai_pdf": f"{stem}ai.pdf"}
    if contest_norm == "mcm-icm":
        return {"paper_pdf": f"{team}.pdf", "support_zip": f"{team}_support.zip", "ai_pdf": f"{team}_ai.pdf"}
    stem = f"{team}_{problem}"
    return {"paper_pdf": f"{stem}.pdf", "support_zip": f"{stem}_support.zip", "ai_pdf": f"{stem}_ai.pdf"}


def _resolve_input_path(project: Path, path: Path) -> Path:
    candidate = Path(path)
    if candidate.is_absolute():
        return candidate.resolve()
    under_project = (project / candidate).resolve()
    return under_project if under_project.exists() else candidate.resolve()


def _resolve_output_path(project: Path, path: Path) -> Path:
    candidate = Path(path)
    return candidate.resolve() if candidate.is_absolute() else (project / candidate).resolve()


def _is_excluded_path(rel_parts: tuple[str, ...], filename: str) -> bool:
    for part in rel_parts[:-1]:
        low_part = part.lower()
        if low_part in EXCLUDED_DIR_NAMES or low_part.startswith("."):
            return True
    low_name = filename.lower()
    if low_name.startswith("."):
        return True
    if any(low_name.endswith(suffix) for suffix in EXCLUDED_COMPOUND_SUFFIXES):
        return True
    return Path(low_name).suffix in EXCLUDED_SUFFIXES


def _discover_paper_pdf(project: Path, nested_out_dir: Path | None) -> Path | None:
    candidates: list[Path] = []
    for search_dir in (project / "paper", project / "outputs"):
        if not search_dir.is_dir():
            continue
        for path in search_dir.rglob("*.pdf"):
            try:
                resolved = path.resolve()
            except OSError:
                continue
            if not resolved.is_file() or not resolved.is_relative_to(project):
                continue
            if nested_out_dir is not None and resolved.is_relative_to(nested_out_dir):
                continue
            low_parts = [p.lower() for p in resolved.relative_to(project).parts[:-1]]
            if any(p in {"figures", "figure", "history", "delivery"} for p in low_parts):
                continue
            candidates.append(resolved)
    if not candidates:
        return None
    primary = [
        p for p in candidates
        if not p.stem.lower().endswith("ai")
        and "control" not in p.stem.lower()
        and not p.stem.lower().startswith("fig")
    ]
    if not primary:
        return None
    primary.sort(key=lambda item: (item.stat().st_mtime, item.as_posix()), reverse=True)
    return primary[0]


def _discover_paper_tex(project: Path, paper_pdf: Path, explicit_tex: Path | None) -> Path | None:
    if explicit_tex is not None:
        return _resolve_input_path(project, explicit_tex)
    sibling = paper_pdf.with_suffix(".tex")
    if sibling.is_file():
        return sibling.resolve()
    for candidate in (paper_pdf.parent / "main.tex", project / "paper" / "main.tex"):
        if candidate.is_file():
            return candidate.resolve()
    paper_dir = project / "paper"
    if paper_dir.is_dir():
        tex_files = [
            p.resolve() for p in sorted(paper_dir.glob("*.tex"))
            if p.is_file() and not p.stem.lower().endswith("ai")
        ]
        if len(tex_files) == 1:
            return tex_files[0]
    return None


def _collect_support_files(
    project: Path, nested_out_dir: Path | None, paper_tex: Path | None,
) -> tuple[list[tuple[Path, str]], list[str]]:
    """Collect clean source/table/figure/TeX files for support ZIP and log excluded paths."""
    included: dict[str, Path] = {}
    excluded: set[str] = set()

    def _in_nested_out(path: Path) -> bool:
        return nested_out_dir is not None and path.is_relative_to(nested_out_dir)

    def _walk_tree(root: Path, *, allowed_exts: frozenset[str] | None = None) -> None:
        if not root.is_dir():
            return
        for current, dirs, filenames in os.walk(root):
            current_path = Path(current).resolve()
            if _in_nested_out(current_path):
                dirs[:] = []
                continue
            kept_dirs: list[str] = []
            raw_data_root = (project / "data").resolve()
            for d in sorted(dirs):
                raw_dir = current_path / d
                dir_path = raw_dir.resolve()
                if not dir_path.is_relative_to(project) or dir_path.is_relative_to(raw_data_root):
                    rel_raw = raw_dir.relative_to(project).as_posix() if raw_dir.is_relative_to(project) else d
                    excluded.add(rel_raw + "/")
                    continue
                rel_dir = dir_path.relative_to(project).as_posix()
                if _in_nested_out(dir_path) or d.lower() in EXCLUDED_DIR_NAMES or d.startswith("."):
                    excluded.add(rel_dir + "/")
                    continue
                kept_dirs.append(d)
            dirs[:] = kept_dirs

            for filename in sorted(filenames):
                raw_file = current_path / filename
                file_path = raw_file.resolve()
                if not file_path.is_relative_to(project) or file_path.is_relative_to(raw_data_root):
                    rel_raw = raw_file.relative_to(project).as_posix() if raw_file.is_relative_to(project) else filename
                    excluded.add(rel_raw)
                    continue
                if _in_nested_out(file_path):
                    continue
                rel = file_path.relative_to(project)
                rel_posix = rel.as_posix()
                if _is_excluded_path(rel.parts, filename):
                    excluded.add(rel_posix)
                    continue
                if allowed_exts is not None and file_path.suffix.lower() not in allowed_exts:
                    continue
                included[rel_posix] = file_path

    for tree_rel in ("src", "code", "scripts", "outputs/tables", "figures", "outputs/figures", "paper/figures"):
        _walk_tree(project / tree_rel)
    _walk_tree(project / "paper", allowed_exts=_PAPER_SOURCE_EXTENSIONS)

    raw_dir = project / "data"
    if raw_dir.is_dir():
        for path in sorted(raw_dir.rglob("*")):
            if not path.is_file():
                continue
            try:
                resolved_raw = path.resolve()
            except OSError:
                continue
            if resolved_raw.is_relative_to(project):
                excluded.add(resolved_raw.relative_to(project).as_posix())
            elif path.is_relative_to(project):
                excluded.add(path.relative_to(project).as_posix())
            else:
                excluded.add(path.name)

    for top_file in sorted(project.iterdir()):
        if not (top_file.is_file() and top_file.suffix.lower() in _PAPER_SOURCE_EXTENSIONS):
            continue
        try:
            resolved_top = top_file.resolve()
        except OSError:
            continue
        if not resolved_top.is_relative_to(project):
            excluded.add(top_file.relative_to(project).as_posix() if top_file.is_relative_to(project) else top_file.name)
            continue
        included[resolved_top.relative_to(project).as_posix()] = resolved_top

    if paper_tex is not None and paper_tex.is_file():
        resolved_tex = paper_tex.resolve()
        if resolved_tex.is_relative_to(project):
            rel = resolved_tex.relative_to(project)
            if not _is_excluded_path(rel.parts, resolved_tex.name):
                included[rel.as_posix()] = resolved_tex

    entries = sorted(((path, arc) for arc, path in included.items()), key=lambda item: item[1])
    return entries, sorted(excluded)


def _copy_if_needed(source: Path, destination: Path) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    if source.resolve() != destination.resolve():
        shutil.copy2(source, destination)


def _escape_latex(text: str) -> str:
    replacements = {
        "\\": r"\textbackslash{}", "&": r"\&", "%": r"\%", "$": r"\$",
        "#": r"\#", "_": r"\_", "{": r"\{", "}": r"\}",
        "~": r"\textasciitilde{}", "^": r"\textasciicircum{}",
    }
    return "".join(replacements.get(ch, ch) for ch in str(text))


def render_ai_declaration_tex(
    *, contest: str = "apmcm", problem_code: str = "A", team_number: str = "0000",
    contest_year: str = "2026", tools: list[dict[str, str]] | None = None, statement: str | None = None,
) -> str:
    """Render a standalone, anonymous LaTeX source for the official AI Usage Declaration PDF."""
    contest_norm = _normalize_contest(contest)
    contest_label = {"apmcm": "APMCM", "cumcm": "CUMCM", "mcm-icm": "MCM/ICM", "mathorcup": "MathorCup"}.get(contest_norm, contest_norm.upper())
    problem = _escape_latex(re.sub(r"[^A-Za-z0-9]", "", problem_code).upper() or "A")
    team = _escape_latex(team_number.strip() or "0000")
    year = _escape_latex(contest_year.strip() or "2026")

    tool_rows = tools or [{
        "tool": "Large Language Model Assistant",
        "version": "Specify exact model/version",
        "purpose": "Code refactoring, LaTeX formatting checks, and language polishing",
        "verification": "All equations, scripts, and reported numbers were independently executed and verified by the team",
    }]
    rows_tex: list[str] = []
    for item in tool_rows:
        t_name = _escape_latex(item.get("tool") or item.get("name") or "Unspecified Tool")
        t_ver = _escape_latex(item.get("version") or item.get("provider") or "-")
        t_use = _escape_latex(item.get("purpose") or item.get("scope") or "-")
        t_verif = _escape_latex(item.get("verification") or "Independently checked against team scripts and outputs")
        rows_tex.append(f"{t_name} & {t_ver} & {t_use} & {t_verif} \\\\")

    body_statement = _escape_latex(
        statement or (
            "We hereby declare that all AI tools used during the preparation of this paper are "
            "truthfully listed above. No fabricated data, unverified citations, or unexecuted "
            "numerical outputs were included. Every mathematical derivation, script, figure, and "
            "numerical claim in the final submission was independently reviewed and verified by our team."
        )
    )
    title_line = "{\\Large\\bfseries " + f"{year} {contest_label} AI Usage Declaration" + r"}\\[0.5em]"
    meta_line = (
        "{\\normalsize Problem Choice: \\textbf{" + problem
        + r"} \quad|\quad Team Control Number: \textbf{" + team + "}}"
    )
    rows_block = "\n".join(rows_tex)
    return (
        "\\documentclass[11pt,a4paper]{article}\n"
        "\\usepackage[margin=2.5cm]{geometry}\n"
        "\\usepackage[T1]{fontenc}\n"
        "\\usepackage[utf8]{inputenc}\n"
        "\\usepackage{booktabs,tabularx,array}\n"
        "\\setlength{\\parindent}{0pt}\\setlength{\\parskip}{0.6em}\n"
        "\\begin{document}\n"
        f"\\begin{{center}}\n{title_line}\n{meta_line}\n\\end{{center}}\n"
        "\\vspace{0.8em}\n"
        "\\section*{1. Summary of AI Tools Used}\n"
        "\\begin{table}[h!]\\centering\\renewcommand{\\arraystretch}{1.25}\n"
        "\\begin{tabularx}{\\textwidth}{>{\\raggedright\\arraybackslash}p{3.0cm} >{\\raggedright\\arraybackslash}p{2.6cm} >{\\raggedright\\arraybackslash}X >{\\raggedright\\arraybackslash}X}\n"
        "\\toprule\n"
        "\\textbf{Tool / Model} & \\textbf{Version} & \\textbf{Purpose \\& Scope} & \\textbf{Human Verification} \\\\\n"
        f"\\midrule\n{rows_block}\n\\bottomrule\n"
        "\\end{tabularx}\\end{table}\n"
        f"\\section*{{2. Integrity Statement}}\n{body_statement}\n"
        "\\vspace{1.2em}\n"
        "\\noindent\\textit{Note: This declaration intentionally omits personal names, affiliations, and institutional identifiers to comply with anonymous review rules.}\n"
        "\\end{document}\n"
    )


def _render_delivery_manifest_md(payload: dict[str, Any]) -> str:
    lines: list[str] = [
        "# Delivery Manifest", "",
        f"- **Status**: `{payload['status']}`",
        f"- **Contest**: `{payload['contest']}` | **Problem**: `{payload['problem_code']}` | **Team**: `{payload['team_number']}`",
        f"- **Generated (UTC)**: `{payload['generated_at']}`",
        f"- **Actual Paper Page Count**: `{payload['paper_page_count']}`", "",
        "## Final Deliverables", "",
        "| Role | Filename | Size (bytes) | Pages / Entries | SHA-256 |",
        "| --- | --- | ---: | ---: | --- |",
    ]
    for item in payload["deliverables"]:
        extra = (
            f"{item['page_count']} pages" if item.get("page_count") is not None
            else (f"{item['entry_count']} files" if item.get("entry_count") is not None else "-")
        )
        lines.append(
            f"| `{item['role']}` | `{item['filename']}` | {item['size_bytes']} | {extra} | `{item['sha256']}` |"
        )
    if payload["findings"]:
        lines.extend(["", "## Findings", ""])
        for finding in payload["findings"]:
            lines.append(f"- **[{finding['severity'].upper()}]** `{finding['code']}`: {finding['message']}")

    lines.extend(["", "## Frozen Source & Table SHA-256 (`src/` + `outputs/tables/`)", "", "| Path | SHA-256 |", "| --- | --- |"])
    if payload["freeze_sha256"]:
        for rel_path, digest in payload["freeze_sha256"].items():
            lines.append(f"| `{rel_path}` | `{digest}` |")
    else:
        lines.append("| _(none)_ | - |")

    lines.extend([
        "", "## Support ZIP Exclusion Policy", "",
        "- **Excluded Patterns**: " + ", ".join(f"`{pat}`" for pat in payload["excluded_patterns"]),
        f"- **Skipped Files / Dirs Logged**: {len(payload['excluded_files'])}",
        "", "## Support ZIP Contents", "",
    ])
    lines.extend([f"- `{entry}`" for entry in payload["zip_contents"]] or ["- _(empty)_"])
    lines.append("")
    return "\n".join(lines)


def _build_payload(
    *,
    status: str,
    project_root: Path,
    out_dir: Path,
    contest_norm: str,
    problem: str,
    team: str,
    page_count: int | None,
    resolved_pdf: Path,
    resolved_tex: Path | None,
    deliverables: list[dict[str, Any]],
    freeze_sha256: dict[str, str],
    excluded_files: list[str],
    zip_contents: list[str],
    findings: list[dict[str, str]],
    manifest_json_path: Path | None,
    manifest_md_path: Path | None,
    sidecar_verification: dict[str, Any] | None = None,
) -> dict[str, Any]:
    error_count = sum(1 for item in findings if item["severity"] == "error")
    warning_count = sum(1 for item in findings if item["severity"] == "warning")
    excluded_patterns = sorted(
        list(EXCLUDED_SUFFIXES) + list(EXCLUDED_COMPOUND_SUFFIXES) + [f"{d}/" for d in EXCLUDED_DIR_NAMES]
    )
    payload: dict[str, Any] = {
        "schema_version": 1, "status": status, "generated_at": _utc_now_iso(),
        "project": str(project_root), "output_dir": str(out_dir),
        "contest": contest_norm, "problem_code": problem, "team_number": team,
        "paper_page_count": page_count, "paper_source_pdf": str(resolved_pdf),
        "paper_source_tex": str(resolved_tex) if resolved_tex is not None else None,
        "deliverables": deliverables, "freeze_sha256": freeze_sha256,
        "excluded_patterns": excluded_patterns, "excluded_files": excluded_files,
        "zip_contents": zip_contents, "findings": findings,
        "error_count": error_count, "warning_count": warning_count,
        "manifest_json": str(manifest_json_path) if manifest_json_path is not None else None,
        "manifest_md": str(manifest_md_path) if manifest_md_path is not None else None,
    }
    if sidecar_verification is not None:
        payload["sidecar_verification"] = sidecar_verification
    return payload


def _ensure_output_dir_writable(out_dir: Path, *, overwrite: bool) -> None:
    """Refuse non-directory targets and (unless overwrite=True) non-empty output directories."""
    if out_dir.is_symlink() and not out_dir.is_dir():
        raise DeliveryPackError(f"Output path is a symlink to non-directory or broken target: {out_dir}")
    if out_dir.exists():
        if not out_dir.is_dir():
            raise DeliveryPackError(f"Output path exists and is not a directory: {out_dir}")
        if not overwrite:
            try:
                with os.scandir(out_dir) as entries:
                    has_entries = next(entries, None) is not None
            except OSError as exc:
                raise DeliveryPackError(f"Cannot inspect output directory {out_dir}: {exc}") from exc
            if has_entries:
                raise OutputDirectoryNotEmptyError(
                    f"Output directory is not empty: {out_dir} (pass --overwrite to allow overwriting)"
                )


def _verify_strict_sidecar(project_root: Path) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Verify frozen sidecar artifact SHA-256 hashes when sidecar_artifacts is present."""
    manifest_path = project_root / "outputs" / "results-manifest.json"
    if not manifest_path.exists() and not manifest_path.is_symlink():
        return None, []
    if manifest_path.is_symlink() and not manifest_path.exists():
        return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": f"Sidecar manifest is a broken symlink: {manifest_path}"}]
    if manifest_path.is_dir() or not manifest_path.is_file():
        return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": f"Sidecar manifest path is not a regular file: {manifest_path}"}]

    try:
        manifest_obj = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": f"Cannot parse sidecar manifest {manifest_path.name}: {exc}"}]

    if not isinstance(manifest_obj, dict):
        return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": f"Sidecar manifest must be a JSON object, got {type(manifest_obj).__name__}."}]
    if "sidecar_artifacts" not in manifest_obj:
        return None, []
    if not isinstance(manifest_obj.get("sidecar_artifacts"), dict):
        return None, [{"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": "Manifest 'sidecar_artifacts' field must be a JSON object."}]

    try:
        from .experiments.sidecar_manifest import collect_sidecar_manifest

        verification = collect_sidecar_manifest(project_root, verify=True)
    except Exception as exc:
        return None, [{"code": "SIDECAR_VERIFICATION_ERROR", "severity": "error", "message": f"Sidecar SHA-256 verification failed: {exc}"}]

    if not isinstance(verification, dict):
        return None, [{"code": "SIDECAR_VERIFICATION_ERROR", "severity": "error", "message": "Sidecar verification returned an invalid response."}]
    if verification.get("error_code") == "EMPTY_SIDECAR_MANIFEST":
        return verification, [{"code": "EMPTY_SIDECAR_MANIFEST", "severity": "error",
                               "message": "The sidecar manifest contains no verifiable files."}]
    if verification.get("verified") is True:
        quality_warnings: list[dict[str, str]] = []
        sidecar_obj = manifest_obj.get("sidecar_artifacts")
        if isinstance(sidecar_obj, dict):
            for table in sidecar_obj.get("tables") or ():
                if not isinstance(table, dict):
                    continue
                t_path = str(table.get("path") or "<table?>")
                for msg in table.get("data_quality_warnings") or ():
                    quality_warnings.append({
                        "code": "SIDECAR_TABLE_QUALITY_WARNING",
                        "severity": "warning",
                        "message": f"{t_path}: {msg}",
                    })
                if table.get("parse_error"):
                    quality_warnings.append({
                        "code": "SIDECAR_TABLE_QUALITY_WARNING",
                        "severity": "warning",
                        "message": f"{t_path}: Parse error: {table['parse_error']}",
                    })
        verification = dict(verification)
        verification["_verified_freeze_sha256"] = _extract_recorded_hashes(manifest_obj)
        return verification, quality_warnings

    sidecar_findings: list[dict[str, str]] = []
    if verification.get("error"):
        sidecar_findings.append({"code": "SIDECAR_MANIFEST_UNREADABLE", "severity": "error", "message": f"Sidecar manifest verification error: {verification['error']}"})
        return verification, sidecar_findings

    drift_details = {
        item["path"]: item
        for item in verification.get("drift_details", [])
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    for rel_path in verification.get("drifted", []):
        detail = drift_details.get(rel_path)
        suffix = (
            f" (expected {str(detail['expected_sha256'])[:12]}..., actual {str(detail['actual_sha256'])[:12]}...)"
            if detail and detail.get("expected_sha256") and detail.get("actual_sha256")
            else ""
        )
        sidecar_findings.append({"code": "SIDECAR_ARTIFACT_DRIFT", "severity": "error", "message": f"Frozen sidecar artifact drifted (SHA-256 mismatch): {rel_path}{suffix}"})
    for rel_path in verification.get("missing", []):
        sidecar_findings.append({"code": "SIDECAR_ARTIFACT_MISSING", "severity": "error", "message": f"Frozen sidecar artifact is missing from project: {rel_path}"})
    for rel_path in verification.get("added", []):
        sidecar_findings.append({"code": "SIDECAR_ARTIFACT_ADDED", "severity": "error", "message": f"Untracked artifact added after sidecar freeze: {rel_path}"})
    if not sidecar_findings:
        sidecar_findings.append({"code": "SIDECAR_VERIFICATION_FAILED", "severity": "error", "message": "Sidecar SHA-256 verification failed."})
    return verification, sidecar_findings


def build_delivery_pack(
    project: Path, *, contest: str = "apmcm", problem_code: str = "A", team_number: str = "0000",
    paper_pdf: Path | None = None, paper_tex: Path | None = None, ai_pdf: Path | None = None,
    control_sheet: Path | None = None, output_dir: Path | None = None, strict: bool = False,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Assemble an official contest delivery directory with clean ZIP, SHA-256 hashes, and synced manifests."""
    project_root = Path(project).resolve()
    if not project_root.is_dir():
        raise FileNotFoundError(f"Project directory does not exist: {project_root}")

    out_dir = _resolve_output_path(project_root, output_dir) if output_dir is not None else (project_root / "outputs" / "delivery").resolve()
    if out_dir == project_root:
        raise ValueError(f"Output directory cannot be the project root itself: {out_dir}")
    _ensure_output_dir_writable(out_dir, overwrite=overwrite)

    nested_out_dir = out_dir if out_dir.is_relative_to(project_root) else None
    contest_norm = _normalize_contest(contest)
    problem = re.sub(r"[^A-Za-z0-9]", "", problem_code).upper() or "A"
    team = re.sub(r"[^A-Za-z0-9_-]", "", team_number.strip()) or "0000"
    names = _official_filenames(contest_norm, problem, team)

    resolved_pdf = _resolve_input_path(project_root, paper_pdf) if paper_pdf is not None else _discover_paper_pdf(project_root, nested_out_dir)
    if resolved_pdf is None or not resolved_pdf.is_file():
        raise FileNotFoundError(f"Paper PDF not found (checked --paper-pdf and {project_root}/paper, {project_root}/outputs).")

    resolved_ai: Path | None = None
    if ai_pdf is not None:
        resolved_ai = _resolve_input_path(project_root, ai_pdf)
        if not resolved_ai.is_file():
            raise FileNotFoundError(f"AI declaration PDF does not exist: {resolved_ai}")

    resolved_ctrl: Path | None = None
    if control_sheet is not None:
        resolved_ctrl = _resolve_input_path(project_root, control_sheet)
        if not resolved_ctrl.is_file():
            raise FileNotFoundError(f"Control sheet does not exist: {resolved_ctrl}")

    resolved_tex = _discover_paper_tex(project_root, resolved_pdf, paper_tex)
    findings: list[dict[str, str]] = []
    if resolved_tex is not None and resolved_tex.is_file():
        from .paper_check import collect_tex_dependencies

        tex_deps = collect_tex_dependencies(resolved_tex, exclude={resolved_pdf.resolve()})
        if not tex_deps:
            tex_deps = {resolved_tex}
        pdf_mtime = resolved_pdf.stat().st_mtime
        newest_dep = max(tex_deps, key=lambda item: item.stat().st_mtime)
        delta_s = newest_dep.stat().st_mtime - pdf_mtime
        if delta_s > 1.0:
            dep_label = (
                newest_dep.relative_to(project_root).as_posix()
                if newest_dep.is_relative_to(project_root)
                else newest_dep.name
            )
            source_desc = (
                f"TeX source ({resolved_tex.name})"
                if newest_dep.resolve() == resolved_tex.resolve()
                else f"TeX dependency ({dep_label}, included by {resolved_tex.name})"
            )
            findings.append({
                "code": "STALE_PDF_OLDER_THAN_TEX",
                "severity": "error" if strict else "warning",
                "message": (
                    f"Paper PDF ({resolved_pdf.name}) is older than {source_desc} "
                    f"by {delta_s:.1f}s; recompile PDF before delivery."
                ),
            })

    page_count = None
    sidecar_verification: dict[str, Any] | None = None
    verified_sidecar_hashes: dict[str, str] | None = None
    qa_path = project_root / "outputs/paper-qa.json"
    qa_hash = _sha256_file(qa_path) if qa_path.is_file() else None
    if qa_hash:
        try:
            qa = json.loads(qa_path.read_text(encoding="utf-8"))
            issue = qa_problem(qa if isinstance(qa, dict) else {}, resolved_pdf, resolved_tex, contest_norm)
        except (OSError, ValueError) as exc:
            issue = f"论文质检记录无法核验 {exc}"
        if issue:
            findings.append({"code": "PAPER_QA_INVALID", "severity": "error" if strict else "warning", "message": issue})
    results_path = project_root / "outputs/results-manifest.json"
    results_hash = _sha256_file(results_path) if results_path.is_file() else None
    if strict:
        sidecar_verification, sidecar_findings = _verify_strict_sidecar(project_root)
        if isinstance(sidecar_verification, dict) and "_verified_freeze_sha256" in sidecar_verification:
            verified_sidecar_hashes = dict(sidecar_verification.pop("_verified_freeze_sha256"))
        findings.extend(sidecar_findings)

    error_count = sum(1 for item in findings if item["severity"] == "error")
    if error_count > 0:
        return _build_payload(
            status="FAIL", project_root=project_root, out_dir=out_dir, contest_norm=contest_norm,
            problem=problem, team=team, page_count=page_count, resolved_pdf=resolved_pdf,
            resolved_tex=resolved_tex, deliverables=[], freeze_sha256={}, excluded_files=[],
            zip_contents=[], findings=findings, manifest_json_path=None, manifest_md_path=None,
            sidecar_verification=sidecar_verification,
        )

    out_dir_existed = out_dir.exists()
    out_dir.mkdir(parents=True, exist_ok=True)

    def _deliverable_entry(
        role: str,
        staged_path: Path,
        *,
        final_path: Path | None = None,
        pages: int | None = None,
        entries: int | None = None,
    ) -> dict[str, Any]:
        target_path = final_path if final_path is not None else staged_path
        item: dict[str, Any] = {
            "role": role,
            "filename": target_path.name,
            "path": str(target_path),
            "size_bytes": int(staged_path.stat().st_size),
            "sha256": _sha256_file(staged_path),
        }
        if pages is not None or role in {"paper_pdf", "ai_pdf", "control_sheet"}:
            item["page_count"] = pages
        if entries is not None:
            item["entry_count"] = entries
        return item

    staged_temp_files: list[Path] = []
    pending_commits: list[tuple[Path, Path]] = []

    def _new_stage_path(final_dest: Path) -> Path:
        fd, tmp_name = tempfile.mkstemp(
            prefix=f".{final_dest.name}.stage.",
            suffix=".tmp",
            dir=out_dir,
        )
        os.close(fd)
        staged = Path(tmp_name)
        staged_temp_files.append(staged)
        return staged

    def _stage_copy(source: Path, final_dest: Path) -> Path:
        if source.resolve() == final_dest.resolve():
            return source
        staged = _new_stage_path(final_dest)
        _copy_if_needed(source, staged)
        pending_commits.append((staged, final_dest))
        return staged

    def _cleanup_staged() -> None:
        for staged_path in staged_temp_files:
            staged_path.unlink(missing_ok=True)
        if not out_dir_existed:
            try:
                out_dir.rmdir()
            except OSError:
                pass

    support_entries, excluded_files = _collect_support_files(project_root, nested_out_dir, resolved_tex)
    dest_zip = out_dir / names["support_zip"]
    staged_zip = _new_stage_path(dest_zip)
    pending_commits.append((staged_zip, dest_zip))
    try:
        zipped_hashes = _zip_and_hash_entries(staged_zip, support_entries)
        zip_contents = [arcname for _, arcname in support_entries]

        if strict and verified_sidecar_hashes is not None:
            toctou_errors: list[dict[str, str]] = []
            for arcname, actual_hash in sorted(zipped_hashes.items()):
                expected_hash = verified_sidecar_hashes.get(arcname)
                if expected_hash is not None and actual_hash != expected_hash:
                    toctou_errors.append({
                        "code": "SIDECAR_TOCTOU_DRIFT",
                        "severity": "error",
                        "message": (
                            f"Artifact mutated during delivery packaging (TOCTOU drift): {arcname} "
                            f"(verified {expected_hash[:12]}..., zipped {actual_hash[:12]}...)"
                        ),
                    })
                elif expected_hash is None and is_default_sidecar_entry(arcname):
                    toctou_errors.append({
                        "code": "SIDECAR_TOCTOU_ADDED",
                        "severity": "error",
                        "message": (
                            f"Untracked sidecar artifact appeared during delivery packaging (TOCTOU): {arcname}"
                        ),
                    })
            for expected_arc in sorted(verified_sidecar_hashes):
                if expected_arc in zipped_hashes:
                    continue
                if (
                    expected_arc.startswith(_ZIP_COLLECTED_PREFIXES)
                    and is_default_sidecar_entry(expected_arc)
                    and Path(expected_arc).suffix.lower() not in EXCLUDED_SUFFIXES
                ):
                    toctou_errors.append({
                        "code": "SIDECAR_TOCTOU_MISSING",
                        "severity": "error",
                        "message": (
                            f"Frozen sidecar artifact disappeared before ZIP packaging (TOCTOU): {expected_arc}"
                        ),
                    })
                elif is_default_sidecar_entry(expected_arc):
                    cand = (project_root / expected_arc).resolve()
                    if not cand.is_relative_to(project_root) or not cand.is_file():
                        toctou_errors.append({
                            "code": "SIDECAR_TOCTOU_MISSING",
                            "severity": "error",
                            "message": (
                                f"Frozen sidecar artifact disappeared before delivery packaging (TOCTOU): {expected_arc}"
                            ),
                        })
            if toctou_errors:
                _cleanup_staged()
                findings.extend(toctou_errors)
                return _build_payload(
                    status="FAIL", project_root=project_root, out_dir=out_dir, contest_norm=contest_norm,
                    problem=problem, team=team, page_count=page_count, resolved_pdf=resolved_pdf,
                    resolved_tex=resolved_tex, deliverables=[], freeze_sha256={}, excluded_files=excluded_files,
                    zip_contents=[], findings=findings, manifest_json_path=None, manifest_md_path=None,
                    sidecar_verification=sidecar_verification,
                )

        dest_pdf = out_dir / names["paper_pdf"]
        staged_pdf = _stage_copy(resolved_pdf, dest_pdf)
        page_count = _count_pdf_pages(staged_pdf)

        deliverables: list[dict[str, Any]] = [
            _deliverable_entry("paper_pdf", staged_pdf, final_path=dest_pdf, pages=page_count),
            _deliverable_entry("support_zip", staged_zip, final_path=dest_zip, entries=len(zip_contents)),
        ]

        if resolved_ai is not None:
            dest_ai = out_dir / names["ai_pdf"]
            staged_ai = _stage_copy(resolved_ai, dest_ai)
            deliverables.append(
                _deliverable_entry("ai_pdf", staged_ai, final_path=dest_ai, pages=_count_pdf_pages(staged_ai))
            )

        if resolved_ctrl is not None:
            used_names = {item["filename"] for item in deliverables}
            ctrl_name = resolved_ctrl.name if resolved_ctrl.name not in used_names else f"control_{resolved_ctrl.name}"
            dest_ctrl = out_dir / ctrl_name
            staged_ctrl = _stage_copy(resolved_ctrl, dest_ctrl)
            ctrl_pages = _count_pdf_pages(staged_ctrl) if dest_ctrl.suffix.lower() == ".pdf" else None
            deliverables.append(
                _deliverable_entry("control_sheet", staged_ctrl, final_path=dest_ctrl, pages=ctrl_pages)
            )

        for item in deliverables:
            if item["role"] == "support_zip":
                continue
            if item["role"] == "control_sheet" and Path(item["filename"]).suffix.lower() != ".pdf":
                continue
            if not item.get("page_count"):
                findings.append({
                    "code": "INVALID_PDF" if _try_load_pymupdf() is not None else "PDF_PARSER_MISSING",
                    "severity": "error",
                    "message": f"{item['role']} ({item['filename']}): cannot verify a readable PDF with at least one page. Check the file and PyMuPDF installation.",
                })
        if any(item["severity"] == "error" for item in findings):
            _cleanup_staged()
            return _build_payload(
                status="FAIL", project_root=project_root, out_dir=out_dir, contest_norm=contest_norm,
                problem=problem, team=team, page_count=page_count, resolved_pdf=resolved_pdf,
                resolved_tex=resolved_tex, deliverables=[], freeze_sha256={}, excluded_files=excluded_files,
                zip_contents=[], findings=findings, manifest_json_path=None, manifest_md_path=None,
                sidecar_verification=sidecar_verification,
            )

        freeze_sha256 = dict(zipped_hashes)
        warning_count = sum(1 for item in findings if item["severity"] == "warning")
        status = "WARN" if warning_count > 0 else "PASS"

        manifest_json_path = out_dir / "delivery-manifest.json"
        manifest_md_path = out_dir / "DELIVERY_MANIFEST.md"
        payload = _build_payload(
            status=status, project_root=project_root, out_dir=out_dir, contest_norm=contest_norm,
            problem=problem, team=team, page_count=page_count, resolved_pdf=resolved_pdf,
            resolved_tex=resolved_tex, deliverables=deliverables, freeze_sha256=freeze_sha256,
            excluded_files=excluded_files, zip_contents=zip_contents, findings=findings,
            manifest_json_path=manifest_json_path, manifest_md_path=manifest_md_path,
            sidecar_verification=sidecar_verification,
        )
        payload["qa_sha256"] = qa_hash
        payload["results_sha256"] = results_hash
        manifest_md_text = _render_delivery_manifest_md(payload)

        for staged_path, final_dest in pending_commits:
            os.replace(staged_path, final_dest)
        _atomic_write_json(manifest_json_path, payload)
        _atomic_write_text(manifest_md_path, manifest_md_text)
        return payload
    except Exception:
        _cleanup_staged()
        raise


def delivery_problems(root: Path, delivery: dict[str, Any], qa: dict | None) -> list[tuple[str, str]]:
    errors = []
    pdf = Path(str(delivery.get("paper_source_pdf") or ""))
    tex = Path(delivery["paper_source_tex"]) if delivery.get("paper_source_tex") else None
    if not qa:
        errors.append(("PAPER_QA_MISSING", "缺少综合质检记录，请先执行 paper qa。"))
    else:
        problem = qa_problem(qa, pdf, tex, str(delivery.get("contest", "")))
        if problem:
            errors.append(("PAPER_QA_INVALID", problem))
        elif not tex or not qa.get("contest"):
            errors.append(("PAPER_QA_INCOMPLETE", "仅凭版面检查不能确认可交卷，请补做带赛事参数的正文及语言检查。"))
        elif delivery.get("qa_sha256") != _sha256_file(root / "outputs/paper-qa.json"):
            errors.append(("PAPER_QA_CHANGED", "打包时的质检记录与当前记录不一致，请重新打包。"))
    roles = set()
    for item in delivery.get("deliverables") or []:
        if not isinstance(item, dict):
            errors.append(("DELIVERY_INVALID", "交付清单格式不正确。"))
            continue
        roles.add(item.get("role"))
        path = root / str(item.get("path") or "")
        if not path.is_file() or not item.get("sha256") or _sha256_file(path) != item["sha256"]:
            errors.append(("DELIVERY_FILE_MISMATCH", f"交付文件缺失或已变化，需重新打包 {path.name}。"))
    if not {"paper_pdf", "support_zip"} <= roles:
        errors.append(("DELIVERY_INCOMPLETE", "清单缺少论文或支撑材料压缩包。"))
    out = Path(delivery["output_dir"]) if delivery.get("output_dir") else root / "outputs/delivery"
    entries, _ = _collect_support_files(root, out, tex)
    current = {arc: _sha256_file(path) for path, arc in entries}
    manifest = root / "outputs/results-manifest.json"
    if (current != delivery.get("freeze_sha256")
            or (_sha256_file(manifest) if manifest.is_file() else None) != delivery.get("results_sha256")):
        errors.append(("SUPPORT_OUTDATED", "支撑材料或结果清单与打包时不一致，请核对正文并重新打包。"))
    return errors


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="qimen delivery", description="Build clean official contest delivery packs.")
    subparsers = parser.add_subparsers(dest="action", required=True)
    pack = subparsers.add_parser("pack", help="Package final PDF, clean support ZIP, and synced delivery manifests.")
    pack.add_argument("project_pos", nargs="?", type=Path, default=None, metavar="PROJECT", help="Project directory")
    pack.add_argument("--project", dest="project_opt", type=Path, default=None, help="Project directory")
    pack.add_argument("--contest", choices=list(SUPPORTED_CONTESTS), default="apmcm", help="Contest naming rule")
    pack.add_argument("--problem-code", default="A", help="Problem choice letter/code")
    pack.add_argument("--team-number", default="0000", help="Official team control number")
    pack.add_argument("--contest-year", default="2026", help="Contest year for AI declaration TeX")
    pack.add_argument("--paper-pdf", type=Path, default=None, help="Explicit final paper PDF path")
    pack.add_argument("--paper-tex", type=Path, default=None, help="Explicit paper TeX source for freshness check")
    pack.add_argument("--ai-pdf", type=Path, default=None, help="Optional compiled AI Usage Declaration PDF")
    pack.add_argument("--control-sheet", type=Path, default=None, help="Optional signed control sheet copy")
    pack.add_argument("--output-dir", "--out", dest="output_dir", type=Path, default=None, help="Output directory")
    pack.add_argument("--overwrite", action="store_true", help="Allow overwriting an existing non-empty output directory")
    pack.add_argument("--strict", action="store_true", help="Fail closed on stale PDF warnings and sidecar SHA-256 drift")
    pack.add_argument("--emit-ai-tex", type=Path, default=None, help="Write standalone AI declaration .tex file")
    pack.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output")
    return parser


def _print_utf8(text: str) -> None:
    try:
        sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[attr-defined]
    except (AttributeError, ValueError, OSError):
        pass
    print(text)


def _emit_cli_error(exc: Exception, *, as_json: bool, error_code: str = "DELIVERY_PACK_FAILED") -> None:
    if as_json:
        payload = {
            "status": "FAIL",
            "error_code": error_code,
            "error": str(exc),
            "findings": [{"code": error_code, "severity": "error", "message": str(exc)}],
            "error_count": 1,
            "warning_count": 0,
        }
        _print_utf8(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(f"Delivery pack failed: {exc}", file=sys.stderr)


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    try:
        args = parser.parse_args(argv)
    except SystemExit as exc:
        return int(exc.code) if isinstance(exc.code, int) else 2

    if args.project_pos is not None and args.project_opt is not None:
        if args.project_pos.resolve() != args.project_opt.resolve():
            print("Conflicting project arguments: specify either positional PROJECT or --project.", file=sys.stderr)
            return 2
    project = args.project_opt if args.project_opt is not None else args.project_pos
    if project is None:
        print("Missing required argument: --project <dir>", file=sys.stderr)
        return 2
    if not project.is_dir():
        _emit_cli_error(FileNotFoundError(f"Project directory does not exist: {project}"), as_json=bool(args.as_json), error_code="PROJECT_NOT_FOUND")
        return 2

    ai_tex_content: str | None = None
    if args.emit_ai_tex is not None:
        ai_tex_content = render_ai_declaration_tex(
            contest=args.contest, problem_code=args.problem_code,
            team_number=args.team_number, contest_year=args.contest_year,
        )

    try:
        result = build_delivery_pack(
            project, contest=args.contest, problem_code=args.problem_code, team_number=args.team_number,
            paper_pdf=args.paper_pdf, paper_tex=args.paper_tex, ai_pdf=args.ai_pdf,
            control_sheet=args.control_sheet, output_dir=args.output_dir,
            strict=bool(args.strict), overwrite=bool(args.overwrite),
        )
    except OutputDirectoryNotEmptyError as exc:
        _emit_cli_error(exc, as_json=bool(args.as_json), error_code="OUTPUT_DIR_NOT_EMPTY")
        return 1
    except DeliveryPackError as exc:
        _emit_cli_error(exc, as_json=bool(args.as_json), error_code="DELIVERY_PACK_ERROR")
        return 1
    except FileNotFoundError as exc:
        if (
            ai_tex_content is not None
            and args.paper_pdf is None
            and args.ai_pdf is None
            and args.control_sheet is None
            and "Paper PDF not found" in str(exc)
        ):
            if args.strict:
                _, sidecar_findings = _verify_strict_sidecar(project.resolve())
                if sidecar_findings:
                    err_msg = "; ".join(item["message"] for item in sidecar_findings)
                    _emit_cli_error(DeliveryPackError(err_msg), as_json=bool(args.as_json), error_code=sidecar_findings[0]["code"])
                    return 1
            ai_tex_path = _resolve_output_path(project.resolve(), args.emit_ai_tex)
            _atomic_write_text(ai_tex_path, ai_tex_content)
            payload = {
                "status": "EMITTED_AI_TEX", "ai_tex_path": str(ai_tex_path),
                "contest": _normalize_contest(args.contest),
                "problem_code": args.problem_code, "team_number": args.team_number,
            }
            _print_utf8(json.dumps(payload, ensure_ascii=False, indent=2) if args.as_json else f"[EMITTED_AI_TEX] {ai_tex_path}")
            return 0
        _emit_cli_error(exc, as_json=bool(args.as_json), error_code="FILE_NOT_FOUND")
        return 1
    except Exception as exc:
        _emit_cli_error(exc, as_json=bool(args.as_json), error_code="DELIVERY_PACK_FAILED")
        return 1

    if ai_tex_content is not None and result["status"] != "FAIL":
        ai_tex_path = _resolve_output_path(project.resolve(), args.emit_ai_tex)
        _atomic_write_text(ai_tex_path, ai_tex_content)
        result["ai_tex_path"] = str(ai_tex_path)

    if args.as_json:
        _print_utf8(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_utf8(
            f"[{result['status']}] delivery={result['output_dir']} pages={result['paper_page_count']} "
            f"deliverables={len(result['deliverables'])} zip_files={len(result['zip_contents'])}"
        )
        for finding in result["findings"]:
            _print_utf8(f"  [{finding['severity'].upper()}] {finding['code']}: {finding['message']}")
    return 1 if result["status"] == "FAIL" else 0


if __name__ == "__main__":
    raise SystemExit(main())
