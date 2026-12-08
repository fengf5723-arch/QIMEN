from __future__ import annotations

import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.revision_audit import audit_revision


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "evals" / "fixtures" / "paper-quality"


class NatureRevisionAuditTests(unittest.TestCase):
    def test_safe_style_revision_is_accepted(self) -> None:
        original = (FIXTURES / "nature-safe-author.md").read_text(encoding="utf-8")
        revised = (FIXTURES / "nature-safe-result.md").read_text(encoding="utf-8")
        result = audit_revision(original, revised, locked_limitations=["结论只适用于当前合成样本。"], locked_author_views=["作者认为当前解释需要保留现实边界。"])
        self.assertTrue(result.accepted)

    def test_new_number_deleted_limit_causality_and_optimality_are_rejected(self) -> None:
        original = (FIXTURES / "nature-unsafe-author.md").read_text(encoding="utf-8")
        revised = (FIXTURES / "nature-unsafe-result.md").read_text(encoding="utf-8")
        result = audit_revision(original, revised, locked_limitations=["结论只适用于当前合成样本。"], locked_author_views=["作者认为当前解释需要保留现实边界。"])
        codes = {item["code"] for item in result.findings}
        self.assertFalse(result.accepted)
        self.assertTrue({"NEW_NUMBER", "DELETED_NUMBER", "LIMITATION_DELETED", "CAUSALITY_UPGRADE", "OPTIMALITY_UPGRADE"}.issubset(codes))


if __name__ == "__main__":
    unittest.main()
