from __future__ import annotations

import unittest

from cumcm_lab.history.analysis import classify_text


class ProblemRoutingFromHistoryTests(unittest.TestCase):
    def test_routes_from_task_content_not_filename(self) -> None:
        tags = classify_text("根据逐月数据预测未来需求，并在容量约束下制定成本尽可能小的调度方案。")
        self.assertIn("forecasting", tags)
        self.assertIn("optimization", tags)
        self.assertIn("scheduling", tags)


if __name__ == "__main__":
    unittest.main()
