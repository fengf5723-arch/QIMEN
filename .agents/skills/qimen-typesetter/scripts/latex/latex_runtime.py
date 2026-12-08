#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright 2026 QIMEN Contributors
# SPDX-License-Identifier: Apache-2.0
"""Cross-platform local XeLaTeX / latexmk / Perl runtime discovery and compilation."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from typing import Any


SKILL_ROOT = Path(__file__).resolve().parents[2]
LATEX_BIN_ENV = "QIMEN_LATEX_BIN"
PERL_BIN_ENV = "QIMEN_PERL_BIN"

WINDOWS_PERL_PATHS: tuple[Path, ...] = (
    Path(r"C:\Program Files\Git\usr\bin\perl.exe"),
    Path(r"C:\Program Files\Git\bin\perl.exe"),
    Path(r"C:\msys64\usr\bin\perl.exe"),
    Path(r"C:\Strawberry\perl\bin\perl.exe"),
)


class LatexRuntimeError(RuntimeError):
    """Raised when a required local LaTeX toolchain cannot be discovered or run."""


@dataclass(frozen=True)
class Toolchain:
    """Resolved local TeX executables used for compilation."""

    source: str
    xelatex: Path
    latexmk: Path | None = None
    tlmgr: Path | None = None
    root: Path | None = None

    def as_dict(self) -> dict[str, str | None]:
        return {
            "source": self.source,
            "xelatex": str(self.xelatex),
            "latexmk": str(self.latexmk) if self.latexmk else None,
            "tlmgr": str(self.tlmgr) if self.tlmgr else None,
            "root": str(self.root) if self.root else None,
        }


def _exe_name(stem: str) -> str:
    return f"{stem}.exe" if os.name == "nt" else stem


def _run_version(executable: Path) -> tuple[bool, str]:
    try:
        proc = subprocess.run(
            [str(executable), "--version"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        return proc.returncode == 0, proc.stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return False, ""


def _locate_perl(search_path: str | None = None) -> Path | None:
    override = os.environ.get(PERL_BIN_ENV)
    if override:
        candidate = Path(override).expanduser()
        if candidate.is_dir():
            candidate = candidate / _exe_name("perl")
        if candidate.is_file():
            return candidate
    found = shutil.which("perl", path=search_path)
    if found:
        candidate = Path(found)
        if candidate.is_file():
            return candidate
    if os.name == "nt":
        for candidate in WINDOWS_PERL_PATHS:
            if candidate.is_file():
                return candidate
    return None


def ensure_perl_on_path(env: dict[str, str] | None = None) -> Path | None:
    """Ensure a local Perl binary is visible on ``PATH`` for this process only."""
    target = os.environ if env is None else env
    existing = shutil.which("perl", path=target.get("PATH"))
    if existing:
        return Path(existing)
    perl = _locate_perl(target.get("PATH"))
    if perl is None:
        return None
    bin_dir = str(perl.parent)
    current = target.get("PATH", "")
    parts = [segment for segment in current.split(os.pathsep) if segment]
    if bin_dir not in parts:
        target["PATH"] = bin_dir + (os.pathsep + current if current else "")
    return perl


def _candidate_tex_dirs() -> list[tuple[str, Path]]:
    dirs: list[tuple[str, Path]] = []
    override = os.environ.get(LATEX_BIN_ENV)
    if override:
        raw = Path(override).expanduser()
        dirs.append(("env", raw.parent if raw.is_file() else raw))
    if os.name == "nt":
        for base in (Path(r"C:\texlive"), Path(r"D:\texlive")):
            if base.is_dir():
                for year_dir in sorted(base.iterdir(), reverse=True):
                    win_bin = year_dir / "bin" / "windows"
                    if win_bin.is_dir():
                        dirs.append(("host", win_bin))
        for miktex in (
            Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "MiKTeX" / "miktex" / "bin" / "x64",
            Path(r"C:\Program Files\MiKTeX\miktex\bin\x64"),
        ):
            if miktex.is_dir():
                dirs.append(("host", miktex))
    else:
        for standard in (
            Path("/Library/TeX/texbin"),
            Path("/usr/local/bin"),
            Path("/usr/bin"),
        ):
            if standard.is_dir():
                dirs.append(("host", standard))
        tl_root = Path("/usr/local/texlive")
        if tl_root.is_dir():
            for bin_dir in sorted(tl_root.glob("*/bin/*"), reverse=True):
                if bin_dir.is_dir():
                    dirs.append(("host", bin_dir))
    return dirs


def _probe_in_dir(source: str, directory: Path) -> Toolchain | None:
    xelatex = directory / _exe_name("xelatex")
    if not xelatex.is_file():
        return None
    ok, _ = _run_version(xelatex)
    if not ok:
        return None
    latexmk = directory / _exe_name("latexmk")
    if not (latexmk.is_file() and _run_version(latexmk)[0]):
        found_mk = shutil.which("latexmk")
        latexmk = Path(found_mk) if (found_mk and _run_version(Path(found_mk))[0]) else None
    tlmgr = directory / _exe_name("tlmgr")
    if not tlmgr.is_file():
        found_tl = shutil.which("tlmgr")
        tlmgr = Path(found_tl) if found_tl else None
    return Toolchain(
        source=source,
        xelatex=xelatex.resolve(),
        latexmk=latexmk.resolve() if latexmk else None,
        tlmgr=tlmgr.resolve() if tlmgr else None,
        root=directory.resolve(),
    )


def discover(project: Path | None = None) -> Toolchain | None:
    """Discover an existing local XeLaTeX toolchain without network installs."""
    _ = project  # Retained for cross-caller signature stability.
    ensure_perl_on_path()

    override = os.environ.get(LATEX_BIN_ENV)
    if override:
        raw = Path(override).expanduser()
        target_dir = raw.parent if raw.is_file() else raw
        tc = _probe_in_dir("env", target_dir)
        if tc is not None:
            return tc

    xelatex_path = shutil.which("xelatex")
    if xelatex_path:
        xelatex = Path(xelatex_path)
        if _run_version(xelatex)[0]:
            latexmk_path = shutil.which("latexmk")
            latexmk = Path(latexmk_path) if (latexmk_path and _run_version(Path(latexmk_path))[0]) else None
            tlmgr_path = shutil.which("tlmgr")
            tlmgr = Path(tlmgr_path) if tlmgr_path else None
            return Toolchain(
                source="host",
                xelatex=xelatex.resolve(),
                latexmk=latexmk.resolve() if latexmk else None,
                tlmgr=tlmgr.resolve() if tlmgr else None,
                root=xelatex.resolve().parent,
            )

    for source, candidate_dir in _candidate_tex_dirs():
        tc = _probe_in_dir(source, candidate_dir)
        if tc is not None:
            return tc
    return None


def bootstrap(project: Path) -> Toolchain:
    """Refuse silent remote TeX installation and instruct the user clearly."""
    _ = project
    raise LatexRuntimeError(
        "Automatic remote TeX installation is disabled in QIMEN. "
        "Please install TeX Live, MacTeX, or MiKTeX locally and ensure xelatex is on PATH "
        f"(or set {LATEX_BIN_ENV})."
    )


def _subprocess_env(toolchain: Toolchain) -> dict[str, str]:
    env = dict(os.environ)
    ensure_perl_on_path(env)
    tex_bin = str(toolchain.xelatex.parent)
    current = env.get("PATH", "")
    parts = [segment for segment in current.split(os.pathsep) if segment]
    if tex_bin not in parts:
        env["PATH"] = tex_bin + (os.pathsep + current if current else "")
    return env


def compile_tex(
    toolchain: Toolchain,
    tex_path: Path,
    output_dir: Path | None = None,
    *,
    retries: int = 1,
) -> dict[str, Any]:
    """Compile a LaTeX source file via latexmk (preferred) or two-pass XeLaTeX."""
    source = Path(tex_path).resolve()
    if not source.is_file():
        return {
            "ok": False,
            "backend": toolchain.source,
            "pdf": None,
            "log": None,
            "aux": None,
            "attempts": [],
            "error": f"TeX source file not found: {source}",
        }
    out_dir = Path(output_dir).resolve() if output_dir is not None else source.parent
    out_dir.mkdir(parents=True, exist_ok=True)
    env = _subprocess_env(toolchain)
    perl_available = shutil.which("perl", path=env.get("PATH")) is not None
    attempts: list[dict[str, Any]] = []
    pdf_path = out_dir / f"{source.stem}.pdf"
    log_path = out_dir / f"{source.stem}.log"
    aux_path = out_dir / f"{source.stem}.aux"

    if toolchain.latexmk is not None and perl_available:
        cmd = [
            str(toolchain.latexmk),
            "-xelatex",
            "-interaction=nonstopmode",
            "-halt-on-error",
            "-file-line-error",
            f"-outdir={out_dir}",
            source.name,
        ]
        for attempt_no in range(1, max(1, retries) + 1):
            proc = subprocess.run(
                cmd,
                cwd=source.parent,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                env=env,
                timeout=900,
            )
            attempts.append(
                {
                    "attempt": attempt_no,
                    "tool": "latexmk",
                    "returncode": proc.returncode,
                    "tail": proc.stdout[-4000:],
                }
            )
            if proc.returncode == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 0:
                return {
                    "ok": True,
                    "backend": toolchain.source,
                    "pdf": str(pdf_path),
                    "log": str(log_path),
                    "aux": str(aux_path),
                    "attempts": attempts,
                }

    xe_cmd = [
        str(toolchain.xelatex),
        "-interaction=nonstopmode",
        "-halt-on-error",
        "-file-line-error",
        f"-output-directory={out_dir}",
        source.name,
    ]
    last_rc = 1
    for pass_no in (1, 2):
        proc = subprocess.run(
            xe_cmd,
            cwd=source.parent,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=900,
        )
        last_rc = proc.returncode
        attempts.append(
            {
                "attempt": f"xelatex-pass-{pass_no}",
                "tool": "xelatex",
                "returncode": proc.returncode,
                "tail": proc.stdout[-4000:],
            }
        )
        if proc.returncode != 0:
            break

    if last_rc == 0 and pdf_path.is_file() and pdf_path.stat().st_size > 0:
        backend_tag = (
            f"{toolchain.source}+xelatex-direct"
            if toolchain.latexmk is not None
            else f"{toolchain.source}+xelatex"
        )
        return {
            "ok": True,
            "backend": backend_tag,
            "pdf": str(pdf_path),
            "log": str(log_path),
            "aux": str(aux_path),
            "attempts": attempts,
        }

    return {
        "ok": False,
        "backend": toolchain.source,
        "pdf": None,
        "log": str(log_path) if log_path.is_file() else None,
        "aux": str(aux_path) if aux_path.is_file() else None,
        "attempts": attempts,
        "error": "LaTeX compilation did not produce a valid PDF.",
    }


def smoke_test(toolchain: Toolchain) -> dict[str, Any]:
    """Run a minimal self-contained XeLaTeX smoke compilation in a temp directory."""
    source = (
        "\\documentclass[12pt,a4paper]{article}\n"
        "\\usepackage{amsmath}\n"
        "\\begin{document}\n"
        "QIMEN XeLaTeX runtime verification: $x^2 + y^2 = 1$.\n"
        "\\end{document}\n"
    )
    with tempfile.TemporaryDirectory(prefix="qimen-latex-smoke-") as tmp:
        root = Path(tmp)
        tex = root / "smoke.tex"
        tex.write_text(source, encoding="utf-8")
        result = compile_tex(toolchain, tex, output_dir=root)
        return {
            "ok": bool(result.get("ok")),
            "backend": result.get("backend"),
            "pdf_created": (root / "smoke.pdf").is_file(),
            "log_created": (root / "smoke.log").is_file(),
            "aux_created": (root / "smoke.aux").is_file(),
        }


def _describe_toolchain(toolchain: Toolchain, smoke: dict[str, Any] | None = None) -> dict[str, Any]:
    _, version_out = _run_version(toolchain.xelatex)
    first_line = version_out.splitlines()[0] if version_out else "unknown"
    return {
        "ok": smoke is None or smoke.get("ok") is True,
        "source": toolchain.source,
        "version": first_line,
        "managed": False,
        "toolchain": toolchain.as_dict(),
        "smoke_test": smoke,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="QIMEN cross-platform LaTeX runtime manager")
    parser.add_argument("action", choices=["probe", "bootstrap", "doctor", "compile"])
    parser.add_argument("--project", required=True, help="Project root directory")
    parser.add_argument("--no-bootstrap", action="store_true", help="Use existing local LaTeX only")
    parser.add_argument("--tex", help="Main TeX file for compile (defaults to 论文/main.tex)")
    parser.add_argument("--output", help="Optional JSON report output path")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    report: dict[str, Any]
    try:
        toolchain = discover(project)
        if args.action == "probe":
            if toolchain is not None:
                report = _describe_toolchain(toolchain)
                report.update({"available": True, "deferred_install": False})
            else:
                report = {
                    "ok": True,
                    "available": False,
                    "deferred_install": True,
                    "message": (
                        "No local XeLaTeX installation detected. Install TeX Live, MacTeX, "
                        "or MiKTeX (or use the Typst engine via `qimen paper export-typst`)."
                    ),
                }
        else:
            if toolchain is None:
                if args.no_bootstrap:
                    raise LatexRuntimeError("No existing LaTeX runtime; bootstrap disabled")
                toolchain = bootstrap(project)
            if args.action == "compile":
                tex = Path(args.tex).resolve() if args.tex else project / "论文" / "main.tex"
                report = compile_tex(toolchain, tex)
            elif args.action == "doctor":
                report = _describe_toolchain(toolchain, smoke_test(toolchain))
            else:
                report = _describe_toolchain(toolchain)
    except Exception as exc:
        report = {"ok": False, "error": str(exc), "type": type(exc).__name__}

    serialized = json.dumps(report, ensure_ascii=False, indent=2)
    if args.output:
        out_path = Path(args.output)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(serialized + "\n", encoding="utf-8")
    print(serialized)
    return 0 if report.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
