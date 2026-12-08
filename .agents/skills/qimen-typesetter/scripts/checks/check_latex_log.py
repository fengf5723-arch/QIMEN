#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright 2026 QIMEN Contributors
# SPDX-License-Identifier: Apache-2.0
"""Inspect compiled LaTeX log files under 论文/ for fatal compilation errors."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


FATAL_LOG_MARKERS: tuple[str, ...] = (
    "! Undefined control sequence",
    "! LaTeX Error",
    "! Emergency stop",
    "Fatal error",
    "File ended while scanning",
    "Missing character:",
    "Rerun to get cross-references right",
)


def _emit(ok: bool, errors: list[str], output: Path | None) -> int:
    payload = {"check": "check_latex_log", "ok": ok, "errors": errors}
    rendered = json.dumps(payload, ensure_ascii=False, indent=2)
    if output is not None:
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(rendered + "\n", encoding="utf-8")
    print(rendered)
    return 0 if ok else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, help="Project root directory")
    parser.add_argument("--output", type=Path, default=None, help="Optional JSON report path")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    paper_dir = project / "论文"
    logs = sorted(paper_dir.rglob("*.log")) if paper_dir.is_dir() else []
    errors: list[str] = []
    if not logs:
        errors.append("Missing 论文/*.log; cannot verify LaTeX compilation output")
    for log_path in logs:
        try:
            text = log_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            errors.append(f"Unable to read log file {log_path}: {exc}")
            continue
        for marker in FATAL_LOG_MARKERS:
            if marker in text:
                errors.append(f"{log_path.relative_to(project).as_posix()} contains fatal marker: {marker}")

    return _emit(not errors, errors, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
