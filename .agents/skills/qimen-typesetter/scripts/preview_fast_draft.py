"""Compile an immutable Fast Draft snapshot; no installation or stage transition."""
from __future__ import annotations
import argparse
import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import uuid


def _pin_qimen_src() -> None:
    """Put the bundle's src/ on sys.path, like checks/run_stage_gate.py does.

    Prefer the bundle containing this file; use a configured root only as a fallback.
    """
    configured = os.environ.get("QIMEN_BUNDLE_ROOT") or os.environ.get("CUMCM_BUNDLE_ROOT")
    candidates = list(Path(__file__).resolve().parents)
    if configured:
        candidates.append(Path(configured).expanduser())
    for candidate in candidates:
        src = candidate / "src"
        marker = candidate / ".agents" / "skills" / "qimen-router" / "SKILL.md"
        if (candidate / "pyproject.toml").is_file() and marker.is_file() and src.is_dir():
            src_s = str(src.resolve())
            if src_s in sys.path:
                sys.path.remove(src_s)
            sys.path.insert(0, src_s)
            os.environ["QIMEN_BUNDLE_ROOT"] = str(candidate.resolve())
            os.environ["CUMCM_BUNDLE_ROOT"] = str(candidate.resolve())
            return


def _fast_draft():
    """Import the Fast Draft module lazily so that --help works without the bundle."""
    _pin_qimen_src()
    from cumcm_lab.paper_strategy import fast_draft
    return fast_draft


def preview(project: Path, draft_id: str, revision: int, runtime: Path | None = None) -> dict:
    fd = _fast_draft()
    index, texts = fd.load_revision(project, draft_id, revision)
    # Safety vocabulary applies even when scientific completeness does not.
    for text in texts.values():
        errors = [e for e in fd.text_findings(text) if e.startswith(("UNSUPPORTED_", "RAW_TEX"))]
        if errors:
            raise ValueError("PREVIEW_UNSUPPORTED_CONTENT:" + str(errors))
    for block in index["blocks"].values():
        if any(c in block["title"] for c in "\\{}%^"):
            raise ValueError("UNSAFE_TITLE")
        for binding in block["number_bindings"].values():
            import re
            if not re.fullmatch(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", binding["display_value"]):
                raise ValueError("UNSAFE_NUMBER_DISPLAY")
    if runtime is None:
        path = Path(__file__).parent / "latex/latex_runtime.py"
        spec = importlib.util.spec_from_file_location("qimen_preview_runtime", path)
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)
        toolchain = module.discover(project)
        runtime = toolchain.xelatex if toolchain else None
    if runtime is None or not runtime.is_file():
        raise ValueError("PREVIEW_TOOL_UNAVAILABLE")
    folder = fd.draft_root(project, draft_id) / "previews" / f"r{revision:04d}" / uuid.uuid4().hex
    folder.mkdir(parents=True, exist_ok=False)
    source = fd.draft_root(project, draft_id) / "revisions" / f"r{revision:04d}" / "assembled.tex"
    source_ref = fd.stamp(project, source)
    for resource in index["resources"].values():
        fd.verify_ref(project, {k: resource[k] for k in ("path", "sha256", "size_bytes")})
        path = fd.safe(project, resource["path"])
        if resource["role"] != "figure":
            if fd.text_findings(path.read_text(encoding="utf-8")):
                raise ValueError("UNSUPPORTED_RESOURCE_CONTENT")
        elif path.suffix.lower() not in {".png", ".jpg", ".jpeg", ".pdf"}:
            raise ValueError("UNSUPPORTED_FIGURE_FORMAT")
        fd.exclusive(folder / "resources" / (resource["sha256"] + path.suffix.lower()), path.read_bytes())
    tex = source.read_text(encoding="utf-8").replace(r"\begin{document}",
        r"\usepackage{fancyhdr}" + "\n" + r"\pagestyle{fancy}\fancyhf{}\fancyhead[C]{DRAFT / NOT FOR SUBMISSION}\fancyfoot[C]{\thepage}" + "\n" + r"\begin{document}")
    fd.exclusive(folder / "preview.tex", tex.encode())
    start = fd.record_event(project, draft_id, "preview_started", revision=revision)
    env = {**os.environ, "openin_any": "p", "openout_any": "p", "MKTEXPK": "0", "MKTEXTFM": "0"}
    command = [str(runtime), "-no-shell-escape", "-interaction=nonstopmode", "-halt-on-error", "-recorder", "preview.tex"]
    version = subprocess.run([str(runtime), '--version'], capture_output=True, timeout=30)
    if b'miktex' in (version.stdout + version.stderr).lower():
        command.insert(1, '--disable-installer')
    log = []
    passed = True
    for _ in range(2):
        proc = subprocess.run(command, cwd=folder, capture_output=True, env=env, timeout=180)
        log.append(proc.stdout + proc.stderr)
        if proc.returncode:
            passed = False
            break
    fd.exclusive(folder / "compile.log", b"\n".join(log))
    pdf = folder / "preview.pdf"
    if not passed or not pdf.is_file():
        fd.exclusive(folder / "preview-report.json", fd.encoded({"passed": False, "command": command, "revision": revision,
                                                                 "milestone": index["milestone"], "milestone_authority": "paper-draft-index",
                                                                 "preview_status": "PREVIEW_FAILED", "submission_ready": False}))
        raise ValueError("PREVIEW_COMPILE_FAILED:" + str(folder))
    # PyMuPDF is optional; use the already provisioned Poppler tools otherwise.
    pdfinfo = shutil.which("pdfinfo")
    pdftotext = shutil.which("pdftotext")
    if not pdfinfo or not pdftotext:
        raise ValueError("PREVIEW_PDF_INSPECTOR_UNAVAILABLE")
    info = subprocess.run([pdfinfo, str(pdf)], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    text = subprocess.run([pdftotext, "-layout", str(pdf), "-"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
    pages = [p for p in text.stdout.split("\f") if p.strip()]
    if info.returncode or text.returncode or not pages or any("DRAFT / NOT FOR SUBMISSION" not in p for p in pages):
        raise ValueError("PREVIEW_MARKER_OR_PDF_INVALID")
    fd.verify_ref(project, source_ref)
    fd.load_revision(project, draft_id, revision)
    report = {"passed": True, "draft_id": draft_id, "revision": revision, "source": source_ref,
              "pdf": fd.stamp(project, pdf), "pages": len(pages), "marker_every_page": True,
              "command": command, "pdfinfo": info.stdout, "started_at": start["timestamp_utc"],
              "completed_at": fd.now(),
              # One milestone authority: the immutable draft index owns the content
              # stage. This report owns preview completion only and records the
              # index milestone it actually compiled, so the two views agree.
              "milestone": index["milestone"], "milestone_authority": "paper-draft-index",
              "preview_status": "COMPLETE_PREVIEW_DRAFT", "submission_ready": False,
              "page_visual_qa": "REQUIRED_SEPARATELY"}
    fd.exclusive(folder / "preview-report.json", fd.encoded(report))
    fd.record_event(project, draft_id, "preview_passed", revision=revision, report=fd.stamp(project, folder / "preview-report.json"))
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--draft", required=True)
    parser.add_argument("--revision", type=int, required=True)
    parser.add_argument("--xelatex", type=Path)
    args = parser.parse_args()
    try:
        result = preview(args.project.resolve(), args.draft, args.revision, args.xelatex)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, OSError, subprocess.SubprocessError) as exc:
        print(json.dumps({"passed": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
