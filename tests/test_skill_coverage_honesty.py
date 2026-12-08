from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.history.capabilities import capability_evidence, coverage_for


class SkillCoverageHonestyTests(unittest.TestCase):
    def test_missing_result_and_file_evidence_blocks_fully_supported(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            evidence = capability_evidence(Path(temporary), [])
            coverage = coverage_for(["forecasting"], evidence)
            self.assertNotEqual(coverage["implementation"]["status"], "fully_supported")
            self.assertFalse(coverage["implementation"]["fully_supported_claim_allowed"])

    def test_new_plugin_is_required_for_image_core(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            evidence = capability_evidence(Path(temporary), [])
            coverage = coverage_for(["image_processing"], evidence)
            self.assertEqual(coverage["implementation"]["status"], "requires_new_plugin")


if __name__ == "__main__":
    unittest.main()
