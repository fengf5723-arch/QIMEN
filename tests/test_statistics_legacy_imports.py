from __future__ import annotations

import unittest
from pathlib import Path

from src.cumcm_lab.statistics import _workflow_methods as legacy
from src.cumcm_lab.statistics.workflows import (
    StatisticsEvidence,
    run_statistical_methods,
)
from src.cumcm_lab.statistics.workflows.data import _binary_baseline_oof


class StatisticsLegacyImportTests(unittest.TestCase):
    def test_legacy_facade_reexports_without_copying_implementation(self) -> None:
        self.assertIs(legacy.StatisticsEvidence, StatisticsEvidence)
        self.assertIs(legacy.run_statistical_methods, run_statistical_methods)
        self.assertIs(legacy._binary_baseline_oof, _binary_baseline_oof)
        facade = Path(legacy.__file__)
        self.assertLess(len(facade.read_text(encoding="utf-8").splitlines()), 300)


if __name__ == "__main__":
    unittest.main()
