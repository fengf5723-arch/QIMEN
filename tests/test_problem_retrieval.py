from __future__ import annotations

import unittest
from pathlib import Path

from cumcm_lab.history.indexing import search_index


ROOT = Path(__file__).resolve().parents[1]


class ProblemRetrievalTests(unittest.TestCase):
    def test_year_problem_code_and_query_filters(self) -> None:
        index = ROOT / "knowledge/cumcm-history/index"
        rows = search_index(index, year="2025", problem_code="A", limit=100)
        self.assertTrue(rows)
        self.assertTrue(all(str(row["year"]) == "2025" and row["problem_code"] == "A" for row in rows))
        query_rows = search_index(index, query="预测", limit=100)
        self.assertTrue(query_rows)


if __name__ == "__main__":
    unittest.main()
