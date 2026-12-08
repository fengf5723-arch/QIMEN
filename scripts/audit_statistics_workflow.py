"""Inventory the original v0.5.1 statistics workflow by AST and source evidence."""

from __future__ import annotations

import argparse
import ast
import json
import re
import subprocess
import zlib
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]
ORIGINAL_PATH = "src/cumcm_lab/statistics/_workflow_methods.py"
ORIGINAL_BLOB_V051 = "2ec47563360829b46e6017d63f40ebcc7c7add31"


def _source(ref: str) -> str:
    git_error = ""
    try:
        result = subprocess.run(
            ["git", "show", f"{ref}:{ORIGINAL_PATH}"],
            cwd=ROOT,
            check=False,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    except OSError as exc:
        result = None
        git_error = f"git executable is not available: {exc}"
    if result is not None and result.returncode == 0:
        return result.stdout
    if result is not None and result.returncode != 0:
        git_error = (result.stderr or result.stdout or "git command failed").strip()
    if ref != "v0.5.1":
        raise RuntimeError(git_error or f"Cannot read {ref}:{ORIGINAL_PATH}")
    object_path = (
        ROOT
        / ".git"
        / "objects"
        / ORIGINAL_BLOB_V051[:2]
        / ORIGINAL_BLOB_V051[2:]
    )
    if not object_path.is_file():
        raise RuntimeError(
            "v0.5.1 workflow blob is unavailable: "
            f"{git_error or 'git is not usable'}; loose object "
            f".git/objects/{ORIGINAL_BLOB_V051[:2]}/{ORIGINAL_BLOB_V051[2:]} "
            "is absent (it may be packed). Run this script where git is "
            "available, or unpack that object, to read the v0.5.1 statistics "
            "workflow source."
        )
    raw = zlib.decompress(object_path.read_bytes())
    header, content = raw.split(b"\0", 1)
    if header != f"blob {len(content)}".encode("ascii"):
        raise RuntimeError("v0.5.1 workflow blob header is invalid.")
    return content.decode("utf-8")


def _top_owner(node: ast.AST, parents: dict[ast.AST, ast.AST]) -> str:
    current = node
    owner = getattr(node, "name", "")
    while current in parents:
        current = parents[current]
        if isinstance(current, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = current.name
    return owner


def _recommended(owner: str, line: int) -> str:
    routes = {
        "run_statistical_methods": "dispatcher.py",
        "_linear_relationship": "regression.py",
        "_binary_relationship": "logistic.py",
        "_one_sample_comparison": "one_sample.py",
        "_two_group_comparison": "group_comparison.py",
        "_group_comparison": "group_comparison.py",
        "_paired_comparison": "paired_comparison.py",
        "_descriptive_task": "descriptive.py",
        "_correlation_task": "correlation.py",
        "_contingency_task": "contingency.py",
        "_proportion_comparison": "proportion.py",
    }
    if owner in routes:
        return routes[owner]
    if line < 3327:
        return "data.py"
    if line < 3901:
        return "evidence.py"
    if line < 4208:
        return "posthoc.py"
    if line < 4396:
        return "robustness.py"
    return "common.py"


def _worktree_workflows_source() -> str:
    workflows_dir = ROOT / "src" / "cumcm_lab" / "statistics" / "workflows"
    parts = [
        path.read_text(encoding="utf-8")
        for path in sorted(workflows_dir.glob("*.py"))
        if path.is_file()
    ]
    if parts:
        return "\n\n".join(parts)
    facade = ROOT / ORIGINAL_PATH
    if facade.is_file():
        return facade.read_text(encoding="utf-8")
    raise RuntimeError("Neither v0.5.1 blob nor worktree statistics workflow modules are available.")


def inventory(ref: str) -> dict[str, Any]:
    source_status = "HISTORICAL_REF"
    historical_error: str | None = None
    try:
        text = _source(ref)
    except RuntimeError as exc:
        if ref != "v0.5.1":
            raise
        text = _worktree_workflows_source()
        source_status = "WORKTREE_FALLBACK_V051_TAG_ABSENT"
        historical_error = str(exc)
    lines = text.splitlines()
    tree = ast.parse(text)
    parents = {
        child: parent
        for parent in ast.walk(tree)
        for child in ast.iter_child_nodes(parent)
    }
    functions = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    ]
    names = {node.name for node in functions}
    test_paths = list((ROOT / "tests").glob("test_statistics*.py"))
    records: list[dict[str, Any]] = []
    for node in sorted(functions, key=lambda item: (item.lineno, item.name)):
        segment = "\n".join(lines[node.lineno - 1 : node.end_lineno])
        calls = {
            child.func.id
            for child in ast.walk(node)
            if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)
        }
        task_types = sorted(
            set(
                re.findall(
                    r'"(linear_relationship|binary_relationship|one_sample_comparison|'
                    r'group_comparison|paired_comparison|descriptive|correlation|'
                    r'contingency|proportion_comparison)"',
                    segment,
                )
            )
        )
        files = sorted(
            set(
                re.findall(
                    r'"([^"]+\.(?:json|csv|md|png|yaml))"',
                    segment,
                )
            )
        )
        warning_codes = sorted(
            set(re.findall(r'code="([A-Z0-9_]+)"', segment))
        )
        evidence = sorted(
            name
            for name in (
                "coefficient_rows",
                "diagnostic_rows",
                "model_comparison_rows",
                "hypothesis_rows",
                "effect_size_rows",
                "primary_results",
                "robustness",
                "validation_flags",
                "correlation_rows",
                "vif_rows",
                "prediction_rows",
                "bootstrap_rows",
            )
            if name in segment
        )
        owner = _top_owner(node, parents)
        records.append(
            {
                "name": node.name,
                "owner": owner,
                "start_line": node.lineno,
                "end_line": node.end_lineno,
                "line_count": node.end_lineno - node.lineno + 1,
                "inputs": [argument.arg for argument in node.args.args],
                "outputs": evidence or ["return_value"],
                "direct_dependencies": sorted(calls & names),
                "files_modified": files,
                "random_seeds": sorted(
                    set(re.findall(r"\b(?:seed|random_seed|rng)\b", segment))
                ),
                "task_types": task_types,
                "pure_computation": not any(
                    token in segment
                    for token in (".write_", "write_text(", "atomic_write", "shutil.")
                ),
                "common_lifecycle": any(
                    token in segment
                    for token in ("register_warning(", "context.metrics", "context.model_results")
                ),
                "warning_codes": warning_codes,
                "evidence_produced": evidence,
                "current_tests": [
                    path.name
                    for path in (ROOT / "tests").glob("test_statistics*.py")
                    if node.name in path.read_text(encoding="utf-8")
                ],
                "recommended_module": _recommended(owner, node.lineno),
            }
        )
    branch_proxy = sum(
        isinstance(
            node,
            (
                ast.If,
                ast.For,
                ast.While,
                ast.Try,
                ast.BoolOp,
                ast.IfExp,
                ast.comprehension,
                ast.Match,
            ),
        )
        for node in ast.walk(tree)
    )
    payload: dict[str, Any] = {
        "schema_version": 1,
        "source_ref": ref,
        "source_status": source_status,
        "source_path": (
            ORIGINAL_PATH
            if source_status == "HISTORICAL_REF"
            else "src/cumcm_lab/statistics/workflows/*.py"
        ),
        "line_count": len(lines),
        "function_count": len(functions),
        "branch_proxy": branch_proxy,
        "tests_scanned": len(test_paths),
        "functions": records,
    }
    if historical_error is not None:
        payload["historical_v051_note"] = historical_error
    return payload


def write_reports(payload: dict[str, Any], output_dir: Path) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    json_path = output_dir / "statistics-workflow-inventory.json"
    md_path = output_dir / "statistics-workflow-inventory.md"
    json_path.write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    lines = [
        "# Statistics workflow inventory",
        "",
        f"- Source: `{payload['source_ref']}:{payload['source_path']}`",
        f"- Lines: {payload['line_count']}",
        f"- Functions (including nested): {payload['function_count']}",
        f"- Branch proxy: {payload['branch_proxy']}",
        "",
        "| Function | Lines | Owner | Dependencies | Target |",
        "| --- | ---: | --- | --- | --- |",
    ]
    for item in payload["functions"]:
        lines.append(
            f"| `{item['name']}` | {item['line_count']} | `{item['owner']}` | "
            f"{', '.join(item['direct_dependencies']) or '-'} | "
            f"`{item['recommended_module']}` |"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-ref", default="v0.5.1")
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    payload = inventory(args.source_ref)
    write_reports(payload, args.output_dir)
    print(
        f"[OK] Statistics inventory: {payload['line_count']} lines, "
        f"{payload['function_count']} functions, branch proxy {payload['branch_proxy']}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
