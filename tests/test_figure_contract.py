from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.figure_contract import validate_figure_contract


class FigureContractTests(unittest.TestCase):
    def test_missing_message_and_source_are_rejected(self) -> None:
        errors = validate_figure_contract({"core_message": "", "source_table": ""})
        self.assertIn("core_message", errors)
        self.assertIn("source_table", errors)


if __name__ == "__main__":
    unittest.main()
