"""Tests for the three repository gates added with the Handoff Contract.

The gates are the deliverable, so the tests are written against their decision
logic: every test either mutates an input and requires the gate to fail, or
runs the gate end to end on a synthetic tree and compares the report with ground
truth computed here.  Nothing asserts the state of the development tree itself,
so the suite stays valid before and after the inventory is rebuilt.
"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
SRC = ROOT / "src"

if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))


def load_gate(filename: str) -> ModuleType:
    """Import a gate script as a module without running its CLI."""

    spec = importlib.util.spec_from_file_location(
        "_gate_" + Path(filename).stem, SCRIPTS / filename
    )
    if spec is None or spec.loader is None:  # pragma: no cover - import plumbing
        raise AssertionError(f"cannot load {filename}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def run_gate(filename: str, *arguments: str, cwd: Path | None = None) -> tuple[int, dict]:
    """Run a gate as a subprocess and return its exit code and JSON report."""

    environment = dict(os.environ)
    environment["PYTHONPATH"] = str(SRC)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    environment["CUMCM_BUNDLE_ROOT"] = str(ROOT)
    environment["PYTHONIOENCODING"] = "utf-8"
    with tempfile.TemporaryDirectory() as folder:
        report_path = Path(folder) / "report.json"
        completed = subprocess.run(
            [sys.executable, str(SCRIPTS / filename), *arguments, "--output", str(report_path)],
            cwd=str(cwd or ROOT),
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        report = json.loads(report_path.read_text(encoding="utf-8"))
    return completed.returncode, report


def write_tree(root: Path, files: dict[str, str]) -> None:
    """Create a synthetic tree from ``{relative path: text}``."""

    for name, text in files.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8", newline="\n")


class HandoffContractGateTests(unittest.TestCase):
    """The handoff gate must refuse schema and architecture drift."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.gate = load_gate("check_handoff_contract.py")
        from cumcm_lab.contracts import handoff

        cls.contract = handoff
        cls.schema = json.loads(
            (ROOT / "schemas" / handoff.HANDOFF_SCHEMA).read_text(encoding="utf-8")
        )

    def test_required_key_missing_from_code_is_detected(self) -> None:
        findings = self.gate.required_key_findings(
            [*self.schema["required"], "invented_key"],
            self.schema["required"],
            self.schema["properties"],
        )
        self.assertEqual([item["code"] for item in findings], ["HANDOFF_REQUIRED_KEY_NOT_PRODUCED"])

    def test_key_produced_but_not_required_is_detected(self) -> None:
        produced = [*self.schema["required"], "extra_key"]
        document = dict(self.schema, required=[key for key in produced if key != "task_id"])
        document["properties"] = dict(self.schema["properties"], extra_key={})
        outcome = self.gate.check_declared_keys(self.contract, document)
        codes = {item["code"] for item in outcome["findings"]}
        self.assertEqual(outcome["status"], "FAIL")
        self.assertIn("HANDOFF_REQUIRED_KEY_NOT_PRODUCED", codes)
        self.assertIn("HANDOFF_PRODUCED_KEY_NOT_REQUIRED", codes)

    def test_state_that_cannot_be_read_is_unknown_not_pass(self) -> None:
        outcome = self.gate.check_status_enum(self.contract, {"properties": {}})
        self.assertEqual(outcome["status"], "UNKNOWN")
        self.assertEqual(outcome["findings"][0]["code"], "HANDOFF_STATUS_ENUM_UNDECIDABLE")

    def test_missing_gate_owner_is_detected(self) -> None:
        class Broken:
            CONSUMPTION_PURPOSES = ("review", "approval", "delivery")
            PURPOSE_GATE_OWNER = {"review": "qimen-review"}

        outcome = self.gate.check_purposes(Broken)
        self.assertEqual(outcome["status"], "FAIL")
        self.assertEqual(
            [item["code"] for item in outcome["findings"]],
            ["HANDOFF_PURPOSE_WITHOUT_GATE_OWNER", "HANDOFF_PURPOSE_WITHOUT_GATE_OWNER"],
        )

    def test_producer_specific_verifier_name_is_refused(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "adapter.py"
            source.write_text(
                "def verify_fast_draft_handoff(project, manifest):\n    return manifest\n",
                encoding="utf-8",
            )
            findings = self.gate.producer_specific_name_findings([source], {"fast_draft", "fast-draft"})
        self.assertEqual([item["code"] for item in findings], ["HANDOFF_PRODUCER_SPECIFIC_VERIFIER"])

    def test_producer_neutral_verifier_name_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "contract.py"
            source.write_text(
                "def verify_handoff(project, manifest, *, purpose):\n    return manifest\n"
                "def verify_formal_handoff(project, path):\n    return path\n",
                encoding="utf-8",
            )
            findings = self.gate.producer_specific_name_findings([source], {"fast_draft", "fast-draft"})
        self.assertEqual(findings, [])

    def test_gate_passes_on_the_development_tree(self) -> None:
        code, report = run_gate("check_handoff_contract.py", "--root", str(ROOT))
        self.assertEqual(report["status"], "PASS", report["findings"])
        self.assertEqual(code, 0)
        self.assertEqual(report["unknown_checks"], 0)


class ManifestCoverageGateTests(unittest.TestCase):
    """The coverage gate must recompute coverage with the canonical rule."""

    def test_unlisted_file_is_reported_as_coverage_drift(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_tree(
                root,
                {
                    "listed.txt": "listed\n",
                    "unlisted.txt": "unlisted\n",
                    "CANONICAL_MANIFEST.json": json.dumps(
                        {"files": [{"path": "listed.txt", "size": 7, "sha256": "0" * 64}]}
                    ),
                    "SHA256SUMS.txt": "",
                },
            )
            code, report = run_gate("check_manifest_coverage.py", "--root", str(root))
        self.assertEqual(code, 1)
        missing = [
            item["path"]
            for item in report["findings"]
            if item["code"] == "MANIFEST_COVERAGE_DRIFT"
            and item["direction"] == "missing_from_manifest"
        ]
        self.assertEqual(missing, ["unlisted.txt"])
        self.assertFalse(report["passed"])

    def test_inventory_hash_disagreement_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            body = "content\n"
            import hashlib

            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            write_tree(
                root,
                {
                    "listed.txt": body,
                    "CANONICAL_MANIFEST.json": json.dumps(
                        {
                            "files": [
                                {"path": "listed.txt", "size": len(body), "sha256": digest}
                            ]
                        }
                    ),
                    "SHA256SUMS.txt": f"{'f' * 64}  listed.txt\n",
                },
            )
            code, report = run_gate("check_manifest_coverage.py", "--root", str(root))
        codes = {item["code"] for item in report["findings"]}
        self.assertEqual(code, 1)
        self.assertIn("MANIFEST_INVENTORY_DRIFT", codes)
        self.assertIn("MANIFEST_SELF_HASH_DRIFT", codes)

    def test_clean_inventory_passes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            body = "content\n"
            import hashlib

            digest = hashlib.sha256(body.encode("utf-8")).hexdigest()
            manifest = json.dumps(
                {"files": [{"path": "listed.txt", "size": len(body), "sha256": digest}]},
                indent=2,
            )
            write_tree(root, {"listed.txt": body, "CANONICAL_MANIFEST.json": manifest})
            manifest_digest = hashlib.sha256(
                (root / "CANONICAL_MANIFEST.json").read_bytes()
            ).hexdigest()
            (root / "SHA256SUMS.txt").write_text(
                f"{digest}  listed.txt\n{manifest_digest}  CANONICAL_MANIFEST.json\n",
                encoding="utf-8",
                newline="\n",
            )
            code, report = run_gate("check_manifest_coverage.py", "--root", str(root))
        self.assertEqual(code, 0, report["findings"])
        self.assertTrue(report["passed"])

    def test_against_listing_reports_published_differences(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_tree(root, {"listed.txt": "listed\n"})
            manifest = {
                "files": [{"path": "listed.txt", "size": 7, "sha256": "0" * 64}]
            }
            (root / "CANONICAL_MANIFEST.json").write_text(
                json.dumps(manifest), encoding="utf-8", newline="\n"
            )
            other = Path(folder) / "candidate.json"
            other.write_text(
                json.dumps({"files": [{"path": "candidate-only.txt", "size": 1, "sha256": "1" * 64}]}),
                encoding="utf-8",
                newline="\n",
            )
            code, report = run_gate(
                "check_manifest_coverage.py", "--root", str(root), "--against", str(other)
            )
        directions = {
            item["direction"]
            for item in report["findings"]
            if item["code"] == "MANIFEST_COVERAGE_DRIFT_AGAINST"
        }
        self.assertEqual(code, 1)
        self.assertEqual(directions, {"listed_only_here", "listed_only_there"})

    def test_against_tree_reports_its_own_coverage_drift(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "tree"
            candidate = Path(folder) / "candidate"
            write_tree(
                root,
                {
                    "listed.txt": "listed\n",
                    "CANONICAL_MANIFEST.json": json.dumps(
                        {"files": [{"path": "listed.txt", "size": 7, "sha256": "0" * 64}]}
                    ),
                },
            )
            write_tree(
                candidate,
                {
                    "listed.txt": "listed\n",
                    "unlisted.txt": "unlisted\n",
                    "CANONICAL_MANIFEST.json": json.dumps(
                        {"files": [{"path": "listed.txt", "size": 7, "sha256": "0" * 64}]}
                    ),
                },
            )
            code, report = run_gate(
                "check_manifest_coverage.py", "--root", str(root), "--against", str(candidate)
            )
        directions = {
            item["direction"]
            for item in report["findings"]
            if item["code"] == "MANIFEST_COVERAGE_DRIFT_AGAINST"
        }
        self.assertEqual(code, 1)
        self.assertEqual(directions, {"unlisted_in_against"})

    def test_gate_matches_ground_truth_on_the_development_tree(self) -> None:
        code, report = run_gate("check_manifest_coverage.py", "--root", str(ROOT))
        spec = importlib.util.spec_from_file_location(
            "_gate_canonical_manifest", SCRIPTS / "canonical_manifest.py"
        )
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        on_disk = {path.relative_to(ROOT).as_posix() for path in module.source_files(ROOT)}
        listed = {
            row["path"]
            for row in json.loads((ROOT / "CANONICAL_MANIFEST.json").read_text(encoding="utf-8"))["files"]
        }
        reported = {
            item["path"]
            for item in report["findings"]
            if item["code"] == "MANIFEST_COVERAGE_DRIFT"
            and item["direction"] == "missing_from_manifest"
        }
        self.assertEqual(reported, on_disk - listed)
        self.assertEqual(code == 0, not report["findings"])


class DocumentationDriftGateTests(unittest.TestCase):
    """The documentation gate must compare claims with the real tree."""

    def test_declared_count_drift_is_detected(self) -> None:
        gate = load_gate("check_documentation_drift.py")
        rule = {
            "id": "release_gate_checks",
            "check": gate.DOC_CHECK_SCRIPTS,
            "pattern": gate.COUNT_RULES[0]["pattern"],
            "counter": gate.check_script_count,
            "subject": "check_*.py gate scripts",
        }
        status, findings = gate.declared_count_findings(
            ROOT, rule, [{"file": "README.md", "line": 1, "declared": 1, "text": "1 个检查脚本"}]
        )
        self.assertEqual(status, "FAIL")
        self.assertEqual(findings[0]["code"], "DOC_COUNT_DRIFT")
        self.assertEqual(findings[0]["actual"], gate.check_script_count(ROOT))

    def test_rule_without_any_declaration_is_unknown(self) -> None:
        gate = load_gate("check_documentation_drift.py")
        rule = dict(gate.COUNT_RULES[0])
        status, findings = gate.declared_count_findings(ROOT, rule, [])
        self.assertEqual(status, "UNKNOWN")
        self.assertEqual(findings[0]["code"], "DOC_DECLARATION_MISSING")

    def test_synthetic_tree_reports_count_and_path_drift(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            write_tree(
                root,
                {
                    "README.md": "# Tree\n\n本仓库包含 1 个 Skill。\n",
                    "docs/index.md": "# Docs\n\n见 `docs/missing.md`。\n",
                    ".agents/skills/qimen-router/SKILL.md": "# router\n",
                    ".agents/skills/qimen-typesetter/README.md": (
                        "共 37 个自动化检查脚本。\n\n本技能内置 3 个原生 Matplotlib 绘图模板。\n"
                    ),
                    ".agents/skills/qimen-typesetter/scripts/checks/check_a.py": "",
                    ".agents/skills/qimen-typesetter/scripts/checks/check_b.py": "",
                    "src/cumcm_lab/figures/templates.py": "TEMPLATE_RENDERERS = {'t1': None}\n",
                },
            )
            code, report = run_gate("check_documentation_drift.py", "--root", str(root))
        codes = {item["code"] for item in report["findings"]}
        self.assertEqual(code, 1)
        self.assertIn("DOC_COUNT_DRIFT", codes)
        self.assertIn("DOC_PATH_MISSING", codes)
        drifts = {
            item["declared"]
            for item in report["findings"]
            if item["code"] == "DOC_COUNT_DRIFT"
        }
        self.assertEqual(drifts, {37, 3})
        statuses = {check["check"]: check["status"] for check in report["checks"]}
        self.assertEqual(statuses["skill_count"], "PASS")
        self.assertEqual(statuses["check_script_count"], "FAIL")

    def test_count_checks_pass_on_the_development_tree(self) -> None:
        code, report = run_gate("check_documentation_drift.py", "--root", str(ROOT))
        statuses = {check["check"]: check["status"] for check in report["checks"]}
        self.assertEqual(statuses["check_script_count"], "PASS", report["findings"])
        self.assertEqual(statuses["skill_count"], "PASS", report["findings"])
        self.assertEqual(statuses["template_count"], "PASS", report["findings"])
        checks = ROOT / ".agents/skills/qimen-typesetter/scripts/checks"
        self.assertEqual(
            report["actual_counts"]["check_scripts"],
            len([path for path in checks.glob("check_*.py") if path.is_file()]),
        )
        self.assertEqual(code == 0, report["status"] == "PASS")


class GateSourceTests(unittest.TestCase):
    """Repository policy: new gate scripts are written with LF line endings."""

    def test_new_gates_use_lf_line_endings(self) -> None:
        for name in (
            "check_handoff_contract.py",
            "check_manifest_coverage.py",
            "check_documentation_drift.py",
        ):
            with self.subTest(script=name):
                data = (SCRIPTS / name).read_bytes()
                self.assertNotIn(b"\r\n", data)


if __name__ == "__main__":
    unittest.main()
