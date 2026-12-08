#!/usr/bin/env python
# -*- coding: utf-8 -*-
# Copyright 2026 QIMEN Contributors
# SPDX-License-Identifier: Apache-2.0
"""Verify declared numeric result bounds inside results/final_results.json."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any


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


def _emit(ok: bool, errors: list[str], output: Path | None) -> int:
    payload = {"check": "check_result_ranges", "ok": ok, "errors": errors}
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
    result_path = project / "results" / "final_results.json"
    if not result_path.is_file():
        return _emit(False, [f"Missing results source: {result_path}"], args.output)

    try:
        data = json.loads(result_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        return _emit(False, [f"Unable to parse final_results.json: {exc}"], args.output)

    errors: list[str] = []
    ranges = data.get("ranges", {}) if isinstance(data, dict) else {}
    target = data.get("results", data) if isinstance(data, dict) else data
    values = _collect_numbers(target)

    if isinstance(ranges, dict):
        for key, spec in ranges.items():
            if not isinstance(spec, dict) or "min" not in spec or "max" not in spec:
                errors.append(f"ranges.{key} must define both 'min' and 'max'")
                continue
            lo = float(spec["min"])
            hi = float(spec["max"])
            matches = {k: v for k, v in values.items() if key in k}
            if not matches:
                errors.append(f"No numeric result matched range key: {key}")
                continue
            for name, val in matches.items():
                if not (lo <= val <= hi):
                    errors.append(f"{name}={val} is outside declared range [{lo}, {hi}]")

    return _emit(not errors, errors, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
