from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from src.cumcm_lab.semantics.map_fixture import (
    compare_map_candidate,
    load_map_fixture,
    validate_path,
    verify_map_fixture_source,
)


REPO_ROOT = Path(__file__).resolve().parents[1]
FIXTURE_PATH = (
    REPO_ROOT
    / "work"
    / "modeling-reasoning-redteam-20260814"
    / "fixtures"
    / "Q2-map.json"
)
PRIVATE_FIXTURE_REASON = "PRIVATE_FIXTURE_NOT_INSTALLED: original Q2 map is not in the public bundle"


@unittest.skipUnless(FIXTURE_PATH.is_file(), PRIVATE_FIXTURE_REASON)
class Q2IndependentMapFixtureTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = load_map_fixture(FIXTURE_PATH)
        self.candidate = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))

    def test_source_geometry_and_special_nodes(self) -> None:
        self.assertEqual(self.fixture.question_id, "Q2")
        self.assertEqual(self.fixture.start, 1)
        self.assertEqual(self.fixture.end, 64)
        self.assertEqual(self.fixture.villages, frozenset({39, 62}))
        self.assertEqual(self.fixture.mines, frozenset({30, 55}))
        self.assertEqual(len(self.fixture.nodes), 64)
        # Visually extracted from attachment page 2.  These distinguish the
        # source geometry from the historical solver's reversed row parity.
        self.assertIn((1, 9), self.fixture.edges)
        self.assertIn((2, 9), self.fixture.edges)
        self.assertIn((2, 10), self.fixture.edges)
        self.assertNotIn((1, 10), self.fixture.edges)
        self.assertIn((9, 17), self.fixture.edges)
        self.assertIn((9, 18), self.fixture.edges)
        self.assertNotIn((16, 25), self.fixture.edges)
        source = verify_map_fixture_source(self.fixture, REPO_ROOT)
        self.assertEqual(source.name, '2020B-attachment.pdf')

    def test_complete_candidate_matches_frozen_fixture(self) -> None:
        report = compare_map_candidate(self.fixture, self.candidate)
        self.assertTrue(report.passed, report.findings)

    def test_deleting_a_real_edge_fails(self) -> None:
        mutated = copy.deepcopy(self.candidate)
        mutated["edges"].remove([1, 9])
        report = compare_map_candidate(self.fixture, mutated)
        self.assertFalse(report.passed)
        self.assertIn("MAP_MISSING_EDGE", report.codes)

    def test_adding_a_nonexistent_edge_fails(self) -> None:
        mutated = copy.deepcopy(self.candidate)
        mutated["edges"].append([1, 10])
        report = compare_map_candidate(self.fixture, mutated)
        self.assertFalse(report.passed)
        self.assertIn("MAP_EXTRA_EDGE", report.codes)

    def test_wrong_village_or_mine_fails(self) -> None:
        village_mutation = copy.deepcopy(self.candidate)
        village_mutation["villages"] = [38, 62]
        village_report = compare_map_candidate(self.fixture, village_mutation)
        self.assertFalse(village_report.passed)
        self.assertIn("MAP_VILLAGE_MISMATCH", village_report.codes)

        mine_mutation = copy.deepcopy(self.candidate)
        mine_mutation["mines"] = [30, 54]
        mine_report = compare_map_candidate(self.fixture, mine_mutation)
        self.assertFalse(mine_report.passed)
        self.assertIn("MAP_MINE_MISMATCH", mine_report.codes)

    def test_path_legality_uses_only_the_fixture(self) -> None:
        legal = [1, 2, 9, 17, 25, 33, 41, 49, 57, 58, 59, 60, 61, 62, 63, 64]
        self.assertTrue(validate_path(self.fixture, legal).passed)

        illegal = list(legal)
        illegal[1] = 10  # 1 -> 10 is the historical parity leak.
        report = validate_path(self.fixture, illegal)
        self.assertFalse(report.passed)
        self.assertIn("PATH_ILLEGAL_EDGE", report.codes)


if __name__ == "__main__":
    unittest.main()
