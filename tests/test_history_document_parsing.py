from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from cumcm_lab.history.analysis import analyze_problem, split_document_problems
from cumcm_lab.history.documents import parse_document


class HistoryDocumentParsingTests(unittest.TestCase):
    def test_text_statement_yields_stable_questions(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            path = root / "A2025.txt"
            path.write_text(
                "A题 测试题\n问题1 请预测下一期。\n问题2 根据问题1结果制定最优方案。\n",
                encoding="utf-8",
            )
            parsed = parse_document(path, root / "cache")
            sources = split_document_problems("2025", path, parsed.text, "source/A2025.txt", parsed.parse_method)
            self.assertEqual(len(sources), 1)
            analysis = analyze_problem(sources[0], [])
            self.assertEqual([q["question_id"] for q in analysis["questions"]], ["CUMCM-2025-A-Q1", "CUMCM-2025-A-Q2"])
            self.assertEqual(analysis["questions"][1]["upstream_questions"], ["CUMCM-2025-A-Q1"])


if __name__ == "__main__":
    unittest.main()
