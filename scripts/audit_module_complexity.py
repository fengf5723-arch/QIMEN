"""Audit Python module size and simple AST complexity without third-party tools."""

from __future__ import annotations

import argparse
import ast
import json
from collections import Counter
from pathlib import Path
from typing import Any, Iterable


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOTS = ("src", "scripts", "tests")
BRANCH_NODES = (
    ast.If,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.Try,
    ast.BoolOp,
    ast.IfExp,
    ast.Match,
    ast.comprehension,
)


def _module_name(root: Path, path: Path) -> str:
    relative = path.relative_to(root)
    parts = list(relative.with_suffix("").parts)
    if parts[0] == "src":
        parts = parts[1:]
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _imports(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.add(node.module)
    return names


def audit_modules(
    root: Path,
    source_roots: Iterable[str] = SOURCE_ROOTS,
) -> dict[str, Any]:
    """Return deterministic per-module AST metrics and dependent counts."""
    records: list[dict[str, Any]] = []
    imported_by: Counter[str] = Counter()
    for source_root in source_roots:
        directory = root / source_root
        if not directory.is_dir():
            continue
        for path in sorted(directory.rglob("*.py")):
            if "__pycache__" in path.parts:
                continue
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(path))
            imports = sorted(_imports(tree))
            for name in imports:
                imported_by[name] += 1
            functions = [
                node
                for node in ast.walk(tree)
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
            branch_count = sum(isinstance(node, BRANCH_NODES) for node in ast.walk(tree))
            import_nodes = [
                node
                for node in ast.walk(tree)
                if isinstance(node, (ast.Import, ast.ImportFrom))
            ]
            function_lengths = [
                max(1, int(getattr(node, "end_lineno", node.lineno)) - node.lineno + 1)
                for node in functions
            ]
            records.append(
                {
                    "path": path.relative_to(root).as_posix(),
                    "module": _module_name(root, path),
                    "lines": len(text.splitlines()),
                    "code_lines": sum(
                        bool(line.strip()) and not line.lstrip().startswith("#")
                        for line in text.splitlines()
                    ),
                    "functions": len(functions),
                    "classes": len(classes),
                    "branch_proxy": branch_count,
                    "imports": len(import_nodes),
                    "imported_modules": imports,
                    "maximum_function_lines": max(function_lengths, default=0),
                }
            )
    modules = {record["module"] for record in records}
    for record in records:
        record["internal_dependency_count"] = sum(
            name in modules or any(module.startswith(name + ".") for module in modules)
            for name in record.pop("imported_modules")
        )
        record["dependent_count"] = imported_by[record["module"]]
    records.sort(key=lambda item: (-item["lines"], item["path"]))
    return {
        "schema_version": 1,
        "module_count": len(records),
        "maximum_module": records[0] if records else None,
        "modules": records,
    }


def render_markdown(report: dict[str, Any], limit: int = 40) -> str:
    """Render the largest modules and the metric definitions."""
    lines = [
        "# Python module complexity audit",
        "",
        f"- Modules: {report['module_count']}",
        f"- Largest: `{report['maximum_module']['path']}` "
        f"({report['maximum_module']['lines']} lines)"
        if report["maximum_module"]
        else "- Largest: none",
        "",
        "| Module | Lines | Functions | Classes | Branch proxy | Imports | Dependents |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for item in report["modules"][:limit]:
        lines.append(
            f"| `{item['path']}` | {item['lines']} | {item['functions']} | "
            f"{item['classes']} | {item['branch_proxy']} | {item['imports']} | "
            f"{item['dependent_count']} |"
        )
    lines.extend(
        [
            "",
            "The branch proxy counts conditionals, loops, try blocks, Boolean "
            "expressions, match statements, and comprehensions. It is an audit "
            "signal, not formal cyclomatic complexity.",
            "",
            "Modules over 600 lines require a documented cohesion/compatibility rationale "
            "or a tested boundary split.",
            "",
        ]
    )
    return "\n".join(lines)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "reports")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    root = args.root.resolve()
    output = args.output_dir.resolve()
    report = audit_modules(root)
    output.mkdir(parents=True, exist_ok=True)
    json_path = output / "module-complexity.json"
    md_path = output / "module-complexity.md"
    json_path.write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    md_path.write_text(render_markdown(report), encoding="utf-8")
    largest = report["maximum_module"]
    print(
        f"[OK] Audited {report['module_count']} Python modules; "
        f"largest={largest['path']}:{largest['lines']}."
    )
    print(f"[OK] JSON: {json_path}")
    print(f"[OK] Markdown: {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
