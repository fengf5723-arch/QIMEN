"""Specialized identity checks through normalization and the structure handler."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from cumcm_lab.paper_agent.project_pack import normalize_pack
from cumcm_lab.paper_agent.capabilities import handle_problem_structure

class ProblemIdentityTests(unittest.TestCase):
    def structure(self, root, pack):
        pack = normalize_pack(pack, base=root)
        handle_problem_structure(SimpleNamespace(inputs={"run_dir": str(root), "pack": pack}, capability="problem.structure"))
        return json.loads((root / "problem/structured.json").read_text(encoding="utf-8"))

    def test_ambiguous_and_other_year_are_generic(self):
        for pack in ({"problem_type":"b", "year":2025}, {"problem_type":"b"},
                     {"problem_type":"b_task"}, {"problem_type":"cumcm-b"},
                     {"problem_code":"cumcm-2026-b"}, {"problem_type":"cumcm-2025-b"},
                     {"problem_type":"generic"}, {}):
            with self.subTest(pack=pack), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp)
                result=self.structure(root, pack)
                self.assertNotIn("1800", json.dumps(result))
                self.assertNotIn("constraints", result)
                self.assertEqual(json.loads((root/"inputs/certified/numbers.json").read_text()), {})
                self.assertFalse((root/"inputs/certified/freeze.json").exists())

    def test_conflicts_rejected_before_structure_writes(self):
        for extra in ({"year":2025}, {"contest":"MCM"}, {"problem_code":"A"},
                      {"problem_facts":{"year":2025}}, {"problem_facts":{"contest":"CUMCM 2025"}}):
            with self.subTest(extra=extra), tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp); pack={"problem_type":"cumcm-2026-b", **extra}
                with self.assertRaisesRegex(ValueError,"PROJECT_PACK_IDENTITY_CONFLICT"):
                    self.structure(root, pack)
                with self.assertRaisesRegex(ValueError,"PROJECT_PACK_IDENTITY_CONFLICT"):
                    handle_problem_structure(SimpleNamespace(inputs={"run_dir":str(root),"pack":pack},capability="problem.structure"))
                self.assertEqual(list(root.iterdir()), [])

    def test_explicit_consistent_identity_retains_facts(self):
        with tempfile.TemporaryDirectory() as tmp:
            result=self.structure(Path(tmp), {"problem_type":"cumcm-2026-b","year":2026,"contest":"CUMCM","problem_code":"B"})
            self.assertIn("1800",json.dumps(result))
            self.assertEqual(result["contest"],"CUMCM 2026")
