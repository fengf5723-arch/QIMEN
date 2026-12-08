"""Architecture modularity, complexity bounds, and legacy shim compatibility tests."""

from __future__ import annotations

import ast
import builtins
import importlib
import symtable
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "src" / "cumcm_lab"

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


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines())


def _branch_proxy(path: Path) -> int:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    return sum(isinstance(node, BRANCH_NODES) for node in ast.walk(tree))


class ArchitectureModularityTests(unittest.TestCase):
    def test_core_split_modules_stay_below_line_and_branch_budgets(self) -> None:
        core_budgets = {
            PACKAGE_ROOT / "paper_agent" / "typeset_formal.py": 850,
            PACKAGE_ROOT / "paper_agent" / "_typeset_latex.py": 850,
            PACKAGE_ROOT / "paper_agent" / "_typeset_docx.py": 850,
            PACKAGE_ROOT / "paper_agent" / "fidelity.py": 800,
            PACKAGE_ROOT / "paper_agent" / "_fidelity_audit.py": 800,
            PACKAGE_ROOT / "paper_agent" / "_fidelity_tables.py": 800,
            PACKAGE_ROOT / "reasoning" / "gate.py": 850,
            PACKAGE_ROOT / "reasoning" / "_gate_checks.py": 850,
            PACKAGE_ROOT / "reasoning" / "_gate_evidence.py": 850,
        }
        for path, budget in core_budgets.items():
            self.assertTrue(path.is_file(), f"Missing modularized file: {path}")
            lines = _line_count(path)
            self.assertLess(lines, 900, f"{path.name} exceeded 900 lines ({lines})")
            self.assertLess(lines, budget, f"{path.name} exceeded {budget} lines ({lines})")

        # Verify fidelity branch proxy dropped sharply from the 556-branch monolith
        for fid_name in ("fidelity.py", "_fidelity_audit.py", "_fidelity_tables.py"):
            fid_path = PACKAGE_ROOT / "paper_agent" / fid_name
            self.assertLess(
                _branch_proxy(fid_path),
                300,
                f"{fid_name} branch proxy remained too high",
            )

    def test_no_single_problem_legacy_modules_in_core_package(self) -> None:
        self.assertFalse(
            (PACKAGE_ROOT / "legacy_2025a").exists(),
            "Single-problem legacy_2025a package must not reside in cumcm_lab core",
        )
        self.assertEqual(
            sorted(p.name for p in PACKAGE_ROOT.glob("real_problem_*.py")),
            [],
            "Single-problem real_problem_*.py shims must not reside in cumcm_lab core",
        )
        self.assertFalse(
            (PACKAGE_ROOT / "paper_agent" / "adapters" / "huashu_a.py").exists(),
            "Single-problem huashu_a.py adapter must not reside in cumcm_lab core",
        )

    def test_foundation_layer_direction_and_zero_module_cycles(self) -> None:
        """Enforce foundation DAG (core -> runtime -> contracts) and zero module cycles."""
        src_root = ROOT / "src"
        py_files = sorted(PACKAGE_ROOT.rglob("*.py"))

        def mod_name(path: Path) -> str:
            rel = path.relative_to(src_root).with_suffix("")
            parts = list(rel.parts)
            if parts and parts[-1] == "__init__":
                parts = parts[:-1]
            return ".".join(parts)

        all_mods = {mod_name(p): p for p in py_files}
        mod_set = set(all_mods)
        graph: dict[str, set[str]] = {m: set() for m in mod_set}
        violations: list[str] = []

        allowed_deps = {
            "cumcm_lab.core": {"cumcm_lab.core"},
            "cumcm_lab.runtime": {"cumcm_lab", "cumcm_lab.core", "cumcm_lab.runtime"},
            "cumcm_lab.contracts": {
                "cumcm_lab",
                "cumcm_lab.core",
                "cumcm_lab.runtime",
                "cumcm_lab.contracts",
            },
        }

        for m, path in all_mods.items():
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            is_pkg = path.name == "__init__.py"
            src_subpkg = ".".join(m.split(".")[:2])
            targets: list[tuple[str, int]] = []
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        targets.append((alias.name, node.lineno))
                elif isinstance(node, ast.ImportFrom):
                    if node.level > 0:
                        parts = m.split(".")
                        if not is_pkg:
                            parts = parts[:-1]
                        up = node.level - 1
                        if up > 0:
                            parts = parts[:-up] if up <= len(parts) else []
                        if node.module:
                            parts.extend(node.module.split("."))
                        base = ".".join(p for p in parts if p)
                        if base:
                            targets.append((base, node.lineno))
                        for alias in node.names:
                            if alias.name != "*":
                                targets.append(
                                    (f"{base}.{alias.name}" if base else alias.name, node.lineno)
                                )
                    elif node.module:
                        targets.append((node.module, node.lineno))
                        for alias in node.names:
                            if alias.name != "*":
                                targets.append((f"{node.module}.{alias.name}", node.lineno))
            for imp, lineno in targets:
                cand = imp
                while cand:
                    if cand in mod_set and cand != m:
                        graph[m].add(cand)
                        dst_subpkg = ".".join(cand.split(".")[:2]) if "." in cand else cand
                        if src_subpkg in allowed_deps and dst_subpkg not in allowed_deps[src_subpkg]:
                            violations.append(f"{m}:{lineno} -> {cand}")
                        break
                    if "." not in cand:
                        break
                    cand = cand.rsplit(".", 1)[0]

        self.assertEqual(
            violations,
            [],
            f"Foundation layer inversion detected: {violations}",
        )

        # Tarjan SCC to guarantee zero module-level cycles across the entire package.
        index = 0
        indices: dict[str, int] = {}
        lowlink: dict[str, int] = {}
        stack: list[str] = []
        on_stack: set[str] = set()
        cycles: list[list[str]] = []

        def strongconnect(node_name: str) -> None:
            nonlocal index
            indices[node_name] = index
            lowlink[node_name] = index
            index += 1
            stack.append(node_name)
            on_stack.add(node_name)
            for nxt in graph[node_name]:
                if nxt not in indices:
                    strongconnect(nxt)
                    lowlink[node_name] = min(lowlink[node_name], lowlink[nxt])
                elif nxt in on_stack:
                    lowlink[node_name] = min(lowlink[node_name], indices[nxt])
            if lowlink[node_name] == indices[node_name]:
                comp: list[str] = []
                while True:
                    w = stack.pop()
                    on_stack.remove(w)
                    comp.append(w)
                    if w == node_name:
                        break
                if len(comp) > 1:
                    cycles.append(sorted(comp))

        for mod in sorted(graph):
            if mod not in indices:
                strongconnect(mod)
        self.assertEqual(cycles, [], f"Module import cycles detected: {cycles}")

    def test_lazy_package_exports_and_wheel_resource_fallback(self) -> None:
        """Verify PEP 562 lazy packages resolve all __all__ symbols and wheel fallback stays bounded."""
        import tempfile
        from cumcm_lab.runtime import resources as res_mod

        for pkg_name in (
            "cumcm_lab.paper_agent",
            "cumcm_lab.prediction",
            "cumcm_lab.statistics",
            "cumcm_lab.evaluation",
            "cumcm_lab.experiments",
            "cumcm_lab.agent",
            "cumcm_lab.conference",
        ):
            mod = importlib.import_module(pkg_name)
            self.assertTrue(mod.__all__, f"{pkg_name}.__all__ must not be empty")
            for sym in mod.__all__:
                self.assertIsNotNone(getattr(mod, sym), f"{pkg_name}.{sym} resolved to None")

        with tempfile.TemporaryDirectory() as td:
            pkg_data = Path(td) / "_bundled_data"
            schema_file = pkg_data / "schemas" / "demo.schema.json"
            schema_file.parent.mkdir(parents=True)
            schema_file.write_text('{"type": "object"}\n', encoding="utf-8")
            with (
                patch.object(
                    res_mod,
                    "locate_bundle_root",
                    side_effect=res_mod.ResourceLocationError("BUNDLE_ROOT_NOT_FOUND"),
                ),
                patch.object(res_mod, "packaged_data_root", return_value=pkg_data),
            ):
                resolved = res_mod.bundle_resource("schemas", "demo.schema.json")
                self.assertEqual(resolved, schema_file.resolve())
                with self.assertRaises(res_mod.ResourceLocationError):
                    res_mod.bundle_resource("..", "escape.txt", must_exist=False)

    def test_typeset_formal_fidelity_and_reasoning_gate_exports_preserved(self) -> None:
        typeset_formal = importlib.import_module("cumcm_lab.paper_agent.typeset_formal")
        for name in (
            "write_cumcm_tex",
            "compile_formal_pdf",
            "export_markdown_bundle",
            "markdown_to_latex",
            "parse_typesetting_log",
            "pdf_page_count",
            "load_latex_runtime",
            "_escape_text",
            "_figure_block",
            "_split_top_level_sections",
            "_split_markdown_blocks",
            "_link_bundle_crossrefs",
            "_render_apmcm_document",
        ):
            self.assertTrue(callable(getattr(typeset_formal, name, None)), f"typeset_formal missing {name}")

        fidelity = importlib.import_module("cumcm_lab.paper_agent.fidelity")
        for name in (
            "run_independent_check",
            "run_mechanism_verification_suite",
            "evidence_reference_findings",
            "argument_report",
            "write_argument_report",
            "summarize_claim_tiers",
            "apply_section_realizations",
            "refresh_pack_receipts",
            "scaffold_paper_pack",
            "digest",
            "fingerprint",
            "bounded_proposal",
            "ContentLedger",
            "check_status",
            "claim_verification_status",
            "adoption_confirmed",
            "render_ablation_table",
            "diagnose_baseline_dominance",
            "profile_project_datasets",
            "recommend_modeling_strategy",
            "render_modeling_strategy_markdown",
        ):
            self.assertTrue(callable(getattr(fidelity, name, None)), f"fidelity missing {name}")

        gate = importlib.import_module("cumcm_lab.reasoning.gate")
        for name in (
            "evaluate_modeling_reasoning_gate",
            "reasoning_consumable",
            "promote_model_candidate",
            "evaluate_default_hard_constraint_pipeline",
            "project_mode",
            "reasoning_contract_path",
            "reasoning_contracts",
            "result_evidence_covers_claim",
            "claim_semantics_covered_by_evidence",
            "assertion_remainder_after_evidence",
            "collect_evidence_semantics",
            "collect_result_model_identities",
            "collect_executed_model_identities",
            "normalize_model_identity",
            "unreadable_load_bearing_sources",
            "unregistered_load_bearing_prose",
        ):
            self.assertTrue(callable(getattr(gate, name, None)), f"reasoning.gate missing {name}")

        # Verify monkeypatching gate.evaluate_modeling_reasoning_gate intercepts reasoning_consumable
        with patch.object(
            gate,
            "evaluate_modeling_reasoning_gate",
            return_value={"can_publish": True},
        ) as mocked:
            self.assertTrue(gate.reasoning_consumable(ROOT, "Q1"))
            mocked.assert_called_once()

    def test_modularized_files_have_zero_undefined_symbols(self) -> None:
        builtin_names = set(dir(builtins)) | {
            "__file__",
            "__name__",
            "__doc__",
            "__package__",
            "__all__",
            "annotations",
        }
        targets = [
            PACKAGE_ROOT / "paper_agent" / "typeset_formal.py",
            PACKAGE_ROOT / "paper_agent" / "_typeset_latex.py",
            PACKAGE_ROOT / "paper_agent" / "_typeset_docx.py",
            PACKAGE_ROOT / "paper_agent" / "fidelity.py",
            PACKAGE_ROOT / "paper_agent" / "_fidelity_audit.py",
            PACKAGE_ROOT / "paper_agent" / "_fidelity_tables.py",
            PACKAGE_ROOT / "reasoning" / "gate.py",
            PACKAGE_ROOT / "reasoning" / "_gate_checks.py",
            PACKAGE_ROOT / "reasoning" / "_gate_evidence.py",
        ]
        for path in targets:
            text = path.read_text(encoding="utf-8")
            tree = ast.parse(text, filename=str(path))
            has_star = any(
                isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names)
                for n in tree.body
            )
            if has_star:
                continue
            table = symtable.symtable(text, str(path), "exec")
            missing: list[str] = []

            def _walk(tbl: symtable.SymbolTable, enclosing: set[str]) -> None:
                defs = {
                    s.get_name()
                    for s in tbl.get_symbols()
                    if s.is_imported() or s.is_assigned() or s.is_parameter() or s.is_namespace()
                }
                visible = enclosing | defs | builtin_names
                for s in tbl.get_symbols():
                    nm = s.get_name()
                    if s.is_referenced() and not (s.is_local() or s.is_parameter()):
                        if nm not in visible:
                            missing.append(f"{tbl.get_name()}:{nm}")
                for child in tbl.get_children():
                    _walk(child, visible)

            _walk(table, set())
            self.assertEqual(missing, [], f"Undefined symbols in {path.name}: {missing}")


if __name__ == "__main__":
    unittest.main()
