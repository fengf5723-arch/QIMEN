from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.benchmark.output_profile import build_benchmark_export_manifest
from cumcm_lab.reporting.pdf_capability import assess_pdf_delivery


class DeliveryProfileTests(unittest.TestCase):
    def test_benchmark_output_is_a_mapping_not_a_second_truth_tree(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary)
            source = project / "outputs/results-manifest.json"
            source.parent.mkdir(parents=True)
            source.write_text("{}\n", encoding="utf-8")
            manifest = build_benchmark_export_manifest(
                project,
                [("results-manifest.json", "06_results/results-manifest.json")],
            )

        self.assertEqual(manifest["truth_source"], "outputs")
        self.assertEqual(manifest["export_mode"], "mapping_manifest")
        self.assertEqual(
            manifest["mappings"][0]["source"], "outputs/results-manifest.json"
        )

    def test_missing_pdf_tools_are_advisory_after_technical_markdown(self) -> None:
        with patch("shutil.which", return_value=None):
            capability = assess_pdf_delivery(technical_markdown_exists=True)

        self.assertEqual(capability.status, "PDF_RENDER_UNAVAILABLE")
        self.assertFalse(capability.blocking)
        self.assertTrue(capability.technical_paper_complete)

    def test_missing_technical_paper_remains_a_real_blocker(self) -> None:
        capability = assess_pdf_delivery(technical_markdown_exists=False)

        self.assertTrue(capability.blocking)
        self.assertEqual(capability.status, "TECHNICAL_PAPER_MISSING")


if __name__ == "__main__":
    unittest.main()
