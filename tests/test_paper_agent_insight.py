"""Phase 5: RAW_USER_INSIGHT is frozen once and cannot be replaced."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_agent.insight import (
    INSIGHT_IMMUTABLE,
    InsightFreezeError,
    freeze_raw_user_insight,
    load_frozen_insight,
    write_formalization,
)


class InsightImmutabilityTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="qimen-insight-"))

    def test_freeze_writes_original_bytes_and_hash(self) -> None:
        payload = freeze_raw_user_insight(
            self.root, insight_id="I1", original_text="用骨架点覆盖，再按 20 m 证书停测。"
        )
        original = (self.root / "insight" / "original.txt").read_text(encoding="utf-8")
        self.assertEqual(original, "用骨架点覆盖，再按 20 m 证书停测。")
        self.assertEqual(payload["original_sha256"], load_frozen_insight(self.root)["original_sha256"])
        self.assertEqual(payload["provenance"]["origin"], "USER_ORIGINATED")

    def test_second_freeze_with_different_text_is_refused(self) -> None:
        freeze_raw_user_insight(self.root, insight_id="I1", original_text="原始思想")
        with self.assertRaises(InsightFreezeError) as ctx:
            freeze_raw_user_insight(self.root, insight_id="I1", original_text="系统生成的新方案")
        self.assertIn(INSIGHT_IMMUTABLE, str(ctx.exception))
        self.assertEqual((self.root / "insight" / "original.txt").read_text(encoding="utf-8"), "原始思想")

    def test_identical_refreeze_is_idempotent(self) -> None:
        first = freeze_raw_user_insight(self.root, insight_id="I1", original_text="同一句")
        second = freeze_raw_user_insight(self.root, insight_id="I1", original_text="同一句")
        self.assertEqual(first["original_sha256"], second["original_sha256"])

    def test_formalization_does_not_rewrite_original(self) -> None:
        freeze_raw_user_insight(self.root, insight_id="I1", original_text="用户原话")
        write_formalization(
            self.root,
            mathematical_translation="P 与 C_20(P)",
            structural_claim="证书停测",
            delta_from_baseline="相对密集扫点",
            symbols=[{"symbol": "P", "meaning": "可行集"}],
            equations=["C nonempty iff rho <= 20"],
            algorithm_steps=["update P", "clear when certified"],
            assumptions=["online public observations only"],
        )
        self.assertEqual((self.root / "insight" / "original.txt").read_text(encoding="utf-8"), "用户原话")
        formal = (self.root / "insight" / "formalization.json").read_text(encoding="utf-8")
        self.assertIn("AGENT_FORMALIZED_USER_INSIGHT", formal)


if __name__ == "__main__":
    unittest.main()
