"""Real-task audit: identities, HUMAN_SEEDED provenance, executed experiments."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
import os
from pathlib import Path

from cumcm_lab.innovation_structure.backward import backward_goal
from cumcm_lab.innovation_structure.certificate import design_certificates
from cumcm_lab.innovation_structure.classifier import classify_structural_innovation
from cumcm_lab.innovation_structure.ledger import build_ledger
from cumcm_lab.innovation_structure.pipeline import solve_innovation_structure
from cumcm_lab.innovation_structure.real_audit import FREEZE_IDENTITY, freeze_integrity
from cumcm_lab.innovation_structure.real_experiments import run_task_experiment
from cumcm_lab.innovation_structure.real_tasks import (
    TASK_A,
    TASK_B,
    TASK_C,
    real_task_catalog,
)
from cumcm_lab.runtime.resources import locate_bundle_root


class RealTaskIdentityTests(unittest.TestCase):
    def test_three_real_historical_problems(self) -> None:
        tasks = real_task_catalog()
        self.assertEqual(len(tasks), 3)
        classes = {task["audit_class"] for task in tasks}
        self.assertEqual(classes, {"A", "B", "C"})
        years = {task["year"] for task in tasks}
        self.assertTrue(years <= {2011, 2015, 2018})
        for task in tasks:
            self.assertEqual(task["insight_origin"], "HUMAN_SEEDED")
            self.assertTrue(task["problem_statement"].strip())
            self.assertEqual(len(task["problem_statement_sha256"]), 64)
            self.assertIn("CUMCM", task["contest"])
            self.assertNotIn("USER_ORIGINAL", task["insight_origin"])


class RealClassifierTests(unittest.TestCase):
    def test_real_statements_map_to_abc(self) -> None:
        expected = {
            TASK_A: "A_search_coverage",
            TASK_B: "B_path_schedule",
            TASK_C: "C_geometry_resource",
        }
        for task in real_task_catalog():
            report = classify_structural_innovation(task["problem_statement"], task["insight"])
            self.assertTrue(report["STRUCTURAL_INNOVATION_TASK"], task["id"])
            self.assertEqual(report["category"], expected[task["id"]], task["id"])


class CertificateNaTests(unittest.TestCase):
    def test_unrelated_text_is_not_forced(self) -> None:
        report = design_certificates(
            "计算一个确定的线性方程组的解。",
            "用高斯消元。",
            {"translations": []},
            {"sufficient_knowledge": ""},
        )
        self.assertEqual(report["status"], "NOT_APPLICABLE")
        self.assertEqual(report["certificates"], [])

    def test_rgv_does_not_inherit_search_cover_certificate(self) -> None:
        task = next(item for item in real_task_catalog() if item["id"] == TASK_B)
        report = design_certificates(
            task["problem_statement"],
            task["insight"],
            {"translations": []},
            {"sufficient_knowledge": ""},
        )
        self.assertEqual(report["status"], "CANDIDATE_ONLY")
        self.assertEqual(report["certificates"], [])
        ids = [item["id"] for item in report["candidate_certificates"]]
        self.assertIn("no_unserved_demand", ids)
        self.assertNotIn("discovery_cover", ids)
        back = backward_goal(task["problem_statement"], task["insight"], {"certificates": []})
        self.assertIn("idle-with-demand", back["sufficient_knowledge"])


class LedgerSeedTests(unittest.TestCase):
    def test_human_seeded_is_not_user_original(self) -> None:
        ledger = build_ledger(
            insight="只保留关键路口",
            insight_sha256="abc",
            formalization="cover",
            certificates={"status": "PASS", "certificates": [{"predicate": "t<=3"}]},
            baselines={"baselines": [{"id": "greedy"}]},
            ablation={"ablations": [{"drop": "certificate"}]},
            geometry={"status": "PASS", "translations": []},
            insight_origin="HUMAN_SEEDED",
        )
        origins = {item["innovation_id"]: item["origin"] for item in ledger["items"]}
        self.assertEqual(origins["U-CORE"], "HUMAN_SEEDED")
        self.assertEqual(origins["S-VOI"], "AI_SUPPLEMENT")
        self.assertNotEqual(origins["U-CORE"], "USER_ORIGINAL")


class ExperimentExecutionTests(unittest.TestCase):
    def test_each_task_runs_and_has_failure(self) -> None:
        for task_id in (TASK_A, TASK_B, TASK_C):
            result = run_task_experiment(task_id)
            self.assertEqual(result["status"], "RAN", task_id)
            self.assertEqual(result["record"]["exit_code"], 0, task_id)
            self.assertTrue(result["record"]["metrics"], task_id)
            self.assertEqual(result["failure_case"]["status"], "FOUND", task_id)
            self.assertTrue(result["robustness"]["effective_input_changed"], task_id)
            self.assertGreaterEqual(len(result["ablation_table"]), 3, task_id)
            self.assertIn(result["insight_validation"], {"SUPPORTED", "PARTIALLY_SUPPORTED", "NOT_SUPPORTED"})


class PipelineRealTaskTests(unittest.TestCase):
    def test_one_real_task_writes_artifacts(self) -> None:
        task = next(item for item in real_task_catalog() if item["id"] == TASK_A)
        root = Path(tempfile.mkdtemp(prefix="qimen-real-"))
        result = solve_innovation_structure(
            project=root,
            problem=task["problem_statement"],
            insight=task["insight"],
            run_id="real-a",
            task_id=task["id"],
            insight_origin="HUMAN_SEEDED",
        )
        run = Path(result["run_dir"])
        self.assertEqual(result["insight_origin"], "HUMAN_SEEDED")
        self.assertEqual(result["experiment_status"], "RAN")
        original = (run / "insight" / "original.txt").read_text(encoding="utf-8")
        self.assertEqual(original, task["insight"])
        seeding = json.loads((run / "insight" / "SEEDING.json").read_text(encoding="utf-8"))
        self.assertEqual(seeding["origin"], "HUMAN_SEEDED")
        model = json.loads((run / "innovation-structure" / "STRUCTURAL_MODEL.json").read_text(encoding="utf-8"))
        self.assertIn("intersection", model["objects"])
        self.assertFalse(model.get("forced_generic_state"))
        csv_path = run / "innovation-structure" / "ABLATION_TABLE.csv"
        self.assertTrue(csv_path.is_file())
        with csv_path.open(encoding="utf-8") as handle:
            rows = list(csv.DictReader(handle))
        self.assertTrue(any(row["variant"] == "FULL" for row in rows))
        identity = json.loads((run / "problem" / "identity.json").read_text(encoding="utf-8"))
        self.assertEqual(identity["stable_id"], "CUMCM-2011-B")


class FreezeIntegrityTests(unittest.TestCase):
    def test_known_identity_constant(self) -> None:
        self.assertEqual(FREEZE_IDENTITY["n_files"], 2045)
        freeze = Path(os.environ.get("QIMEN_FREEZE_FIXTURE", str(Path(__file__).resolve().parents[1] / "work" / "freeze-fixture")))
        if not freeze.is_dir():
            self.skipTest("freeze candidate not mounted")
        report = freeze_integrity(freeze)
        self.assertEqual(report["status"], "PASS")
        self.assertFalse(report["wrote_to_freeze"])


class BundleStatementsTests(unittest.TestCase):
    def test_source_files_exist_in_bundle(self) -> None:
        root = locate_bundle_root()
        for task in real_task_catalog():
            path = root / task["source"]
            self.assertTrue(path.is_file(), task["source"])
            self.assertEqual(
                __import__("hashlib").sha256(path.read_bytes()).hexdigest(),
                task["source_file_sha256"],
            )


if __name__ == "__main__":
    unittest.main()
