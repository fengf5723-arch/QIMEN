from __future__ import annotations

import json
import unittest
from pathlib import Path

from src.cumcm_lab.experiments.manifest import _assert_manifest_contract


FIXTURES = Path(__file__).resolve().parent / "fixtures"


class CrossDomainManifestTests(unittest.TestCase):
    def test_same_domain_update_is_allowed(self) -> None:
        manifest = json.loads(
            (FIXTURES / "result-manifest-v1.json").read_text(encoding="utf-8")
        )
        _assert_manifest_contract(
            manifest,
            question_id="QE",
            result_type="evaluation",
        )

    def test_cross_domain_overwrite_is_rejected(self) -> None:
        manifest = json.loads(
            (FIXTURES / "result-manifest-v1.json").read_text(encoding="utf-8")
        )
        with self.assertRaisesRegex(ValueError, "refusing to overwrite"):
            _assert_manifest_contract(
                manifest,
                question_id="QE",
                result_type="statistics",
            )

    def test_future_manifest_version_is_rejected(self) -> None:
        manifest = json.loads(
            (FIXTURES / "result-manifest-future.json").read_text(encoding="utf-8")
        )
        with self.assertRaisesRegex(ValueError, "Unsupported"):
            _assert_manifest_contract(
                manifest,
                question_id="Q1",
                result_type="prediction",
            )


if __name__ == "__main__":
    unittest.main()
