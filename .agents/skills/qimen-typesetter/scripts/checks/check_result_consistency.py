#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright 2026 QIMEN Contributors
# SPDX-License-Identifier: Apache-2.0
"""Verify key numeric results in results/final_results.json appear in the manuscript."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import re
from typing import Any


IGNORED_DIRS = frozenset({".git", ".venv", "venv", "__pycache__", "node_modules", "检查结果"})
METADATA_KEYS = frozenset({"schema_version", "manifest_version", "version", "seed", "random_seed", "timestamp"})
NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_])[-+]?(?:\d+(?:\.\d+)?|\.\d+)(?:[eE][-+]?\d+)?")


def _collect_numbers(obj: Any, prefix: str = "") -> dict[str, float]:
    found: dict[str, float] = {}
    if isinstance(obj, bool):
        return found
    if isinstance(obj, (int, float)):
        val = float(obj)
        if math.isfinite(val):
            found[prefix or "value"] = val
        return found
    if isinstance(obj, dict):
        for key, value in obj.items():
            child = f"{prefix}.{key}" if prefix else str(key)
            found.update(_collect_numbers(value, child))
    elif isinstance(obj, list):
        for idx, value in enumerate(obj):
            child = f"{prefix}[{idx}]"
            found.update(_collect_numbers(value, child))
    return found


def _is_metadata_key(key: str) -> bool:
    leaf = key.rsplit(".", 1)[-1].split("[", 1)[0].strip().lower()
    return leaf in METADATA_KEYS


def _extract_corpus_numbers(project: Path, exclude: Path) -> list[float]:
    suffixes = {".tex", ".md"}
    numbers: list[float] = []
    for path in sorted(project.rglob("*")):
        if not path.is_file() or path.resolve() == exclude.resolve():
            continue
        rel_parts = path.relative_to(project).parts
        if any(part in IGNORED_DIRS for part in rel_parts):
            continue
        if len(rel_parts) == 1:
            if path.stem.casefold() not in {"paper", "main", "manuscript", "论文", "正文", "论文正文"}:
                continue
        elif rel_parts[0].casefold() not in {"paper", "manuscript", "论文", "正文"}:
            continue
        if path.suffix.lower() not in suffixes:
            continue
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for token in NUMBER_RE.findall(text):
            try:
                num = float(token)
                if math.isfinite(num):
                    numbers.append(num)
            except ValueError:
                continue
    return numbers


def _emit(ok: bool, errors: list[str], output: Path | None) -> int:
    payload = {"check": "check_result_consistency", "verification_scope": "number_presence", "ok": ok, "errors": errors}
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
    parser.add_argument("--tolerance", type=float, default=1e-2, help="Absolute matching tolerance")
    args = parser.parse_args()

    project = Path(args.project).resolve()
    result_path = project / "results" / "final_results.json"
    if not result_path.is_file():
        return _emit(False, [f"Missing results source: {result_path}"], args.output)

    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _emit(False, [f"Unable to parse final_results.json: {exc}"], args.output)

    has_wrapper = isinstance(data, dict) and isinstance(data.get("results"), (dict, list))
    source_obj = data["results"] if has_wrapper else data
    raw_numbers = _collect_numbers(source_obj)
    expected = {
        key: val
        for key, val in raw_numbers.items()
        if has_wrapper or not _is_metadata_key(key)
    }
    if not expected:
        return _emit(False, ["No verifiable numeric results found in final_results.json"], args.output)

    corpus_numbers = _extract_corpus_numbers(project, result_path)
    errors: list[str] = []
    for key, val in expected.items():
        if not any(abs(val - observed) <= args.tolerance for observed in corpus_numbers):
            errors.append(
                f"Registered result not found within tolerance {args.tolerance}: {key}={val}"
            )

    return _emit(not errors, errors, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
