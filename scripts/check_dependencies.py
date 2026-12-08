"""Check internal import boundaries and resolvable module cycles."""

from __future__ import annotations

import argparse
import ast
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "src" / "cumcm_lab"
DOMAINS = {"prediction", "optimization", "evaluation", "statistics"}


def module_name(path: Path, package_root: Path = PACKAGE_ROOT) -> str:
    relative = path.relative_to(package_root).with_suffix("")
    parts = list(relative.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(("cumcm_lab", *parts))


def _resolve_from(current: str, level: int, module: str | None) -> str:
    package = current.split(".")[:-1]
    if level:
        keep = max(1, len(package) - level + 1)
        package = package[:keep]
    suffix = module.split(".") if module else []
    return ".".join((*package, *suffix))


def import_graph(package_root: Path = PACKAGE_ROOT) -> dict[str, set[str]]:
    """Return internal module import edges."""
    paths = sorted(path for path in package_root.rglob("*.py") if "__pycache__" not in path.parts)
    modules = {module_name(path, package_root): path for path in paths}
    graph: dict[str, set[str]] = {name: set() for name in modules}
    for current, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        for node in ast.walk(tree):
            candidates: list[str] = []
            if isinstance(node, ast.Import):
                candidates.extend(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                candidates.append(_resolve_from(current, node.level, node.module))
            for candidate in candidates:
                if candidate in modules:
                    graph[current].add(candidate)
                    continue
                matches = [
                    name for name in modules if name.startswith(candidate + ".")
                ]
                if matches:
                    graph[current].add(min(matches, key=len))
    return graph


def _owner(module: str) -> str:
    parts = module.split(".")
    return parts[1] if len(parts) > 1 else "root"


def boundary_errors(graph: dict[str, set[str]]) -> list[str]:
    """Return forbidden reverse and cross-domain dependencies."""
    errors: list[str] = []
    for source, targets in graph.items():
        source_owner = _owner(source)
        for target in targets:
            target_owner = _owner(target)
            if source_owner in {"workflows", "experiments", "schemas"} and target_owner in DOMAINS:
                errors.append(f"{source} must not import domain module {target}")
            if source_owner in DOMAINS and target_owner in DOMAINS and source_owner != target_owner:
                errors.append(f"cross-domain import: {source} -> {target}")
            if source_owner == "schemas" and target_owner == "cli":
                errors.append(f"schema reverse import: {source} -> {target}")
            if source_owner == "audit" and target_owner == "reporting":
                errors.append(f"audit/reporting reverse import: {source} -> {target}")
    return sorted(set(errors))


def cycles(graph: dict[str, set[str]]) -> list[tuple[str, ...]]:
    """Return unique resolvable cycles longer than one module."""
    found: set[tuple[str, ...]] = set()
    visiting: list[str] = []
    active: set[str] = set()
    visited: set[str] = set()

    def visit(node: str) -> None:
        if node in visited:
            return
        if node in active:
            start = visiting.index(node)
            cycle = visiting[start:]
            rotations = [tuple(cycle[index:] + cycle[:index]) for index in range(len(cycle))]
            found.add(min(rotations))
            return
        active.add(node)
        visiting.append(node)
        for target in sorted(graph.get(node, ())):
            visit(target)
        visiting.pop()
        active.remove(node)
        visited.add(node)

    for module in sorted(graph):
        visit(module)
    return sorted(found)


def validate_dependencies(package_root: Path = PACKAGE_ROOT) -> list[str]:
    graph = import_graph(package_root)
    errors = boundary_errors(graph)
    errors.extend("cycle: " + " -> ".join((*cycle, cycle[0])) for cycle in cycles(graph))
    return errors


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--package-root", type=Path, default=PACKAGE_ROOT)
    return parser.parse_args()


def main() -> int:
    errors = validate_dependencies(parse_args().package_root.resolve())
    if errors:
        for error in errors:
            print(f"[ERROR] {error}")
        print(f"[FAIL] Dependency check found {len(errors)} issue(s).")
        return 1
    print("[OK] Dependency directions and resolvable import cycles are valid.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
