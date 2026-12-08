"""Verification integrity: an unfinished check is never reported as a finished one.

Covers the two silent-failure paths repaired in this round:

* ``reasoning/symbolic_verifier.py`` — the monotonicity check used to drop a
  failed re-parse of the original expression, which also removed the domain and
  singularity evidence behind a ``SUPPORTED`` answer.
* ``reasoning/gate.py`` — a load-bearing source that existed but could not be
  read was skipped, so its prose never reached the unregistered-prose gate.

Each area is exercised for the four states the contract distinguishes: a normal
pass, a real failure, a raised exception, and a verification that cannot be
completed.
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from cumcm_lab.reasoning import symbolic_verifier
from cumcm_lab.reasoning.gate import (
    evaluate_modeling_reasoning_gate,
    reasoning_contract_path,
    unreadable_load_bearing_sources,
    unregistered_load_bearing_prose,
)
from cumcm_lab.reasoning.symbolic_verifier import (
    _CACHE_LIMIT,
    _RESULT_CACHE,
    support_monotonicity,
    verify_equivalence,
)


def _balanced_sum(leaves: int) -> str:
    """A wide, shallow addition tree: many operations but no deep recursion."""
    parts = ["1"] * leaves
    while len(parts) > 1:
        merged = [f"({parts[index]}+{parts[index + 1]})"
                  for index in range(0, len(parts) - 1, 2)]
        if len(parts) % 2:
            merged.append(parts[-1])
        parts = merged
    return parts[0]


def _over_operation_budget_expression() -> str:
    """Parseable with a raised budget, but rejected by the unevaluated re-parse.

    ``support_monotonicity`` re-parses the original expression to collect domain
    exclusions and poles. That second parse keeps its own smaller operation
    limit, so this expression reproduces the failure the check used to swallow.
    """
    return "x+" + _balanced_sum(2048)


class MonotonicityDomainEvidenceTests(unittest.TestCase):
    """The monotonicity check may only claim support on a fully checked domain."""

    def test_verified_domain_still_supports(self) -> None:
        check = support_monotonicity("x**2", "x", (0, 3), direction="nondecreasing")
        self.assertEqual("SUPPORTED", check.status)
        self.assertNotIn("domain_analysis_error", check.details)

    def test_real_singularity_is_reported_as_unresolved(self) -> None:
        check = support_monotonicity("1/x", "x", (-1, 1), direction="nonincreasing")
        self.assertEqual("UNRESOLVED", check.status)
        self.assertIn("singularit", check.message.casefold() + str(check.details).casefold())

    def test_unfinished_domain_analysis_cannot_be_reported_as_supported(self) -> None:
        expression = _over_operation_budget_expression()
        check = support_monotonicity(
            expression,
            "x",
            (0, 1),
            direction="nondecreasing",
            max_operations=5000,
            timeout_seconds=30.0,
        )
        self.assertNotEqual("SUPPORTED", check.status)
        self.assertEqual("UNRESOLVED", check.status)
        self.assertIn("SYMBOLIC_RESOURCE_LIMIT", check.details["domain_analysis_error"])

    def test_raised_exception_inside_the_worker_is_unresolved(self) -> None:
        check = verify_equivalence("mystery + 1", "x")
        self.assertEqual("UNRESOLVED", check.status)
        self.assertIn("ValueError: UNDECLARED_MATH_NAME", check.message)


class SymbolicResultCacheTests(unittest.TestCase):
    """Only definitive outcomes may be remembered."""

    def setUp(self) -> None:
        _RESULT_CACHE.clear()
        self.addCleanup(_RESULT_CACHE.clear)

    def test_definitive_result_is_remembered_and_reused(self) -> None:
        first = verify_equivalence("x+x", "2*x")
        self.assertEqual("VERIFIED", first.status)
        self.assertEqual(1, len(_RESULT_CACHE))
        second = verify_equivalence("x+x", "2*x")
        self.assertEqual(first.to_dict(), second.to_dict())
        self.assertEqual(1, len(_RESULT_CACHE))
        self.assertLessEqual(len(_RESULT_CACHE), _CACHE_LIMIT)

    def test_unresolved_result_is_never_remembered(self) -> None:
        check = support_monotonicity(
            _over_operation_budget_expression(),
            "x",
            (0, 1),
            direction="nondecreasing",
            max_operations=5000,
            timeout_seconds=30.0,
        )
        self.assertEqual("UNRESOLVED", check.status)
        self.assertEqual({}, dict(_RESULT_CACHE))

    def test_memoization_can_be_disabled(self) -> None:
        with patch.dict(os.environ, {"QIMEN_SYMBOLIC_CACHE": "0"}):
            self.assertFalse(symbolic_verifier._cache_enabled())
            check = verify_equivalence("x+x", "2*x")
            self.assertEqual("VERIFIED", check.status)
            self.assertEqual({}, dict(_RESULT_CACHE))


class UnreadableLoadBearingSourceTests(unittest.TestCase):
    """A source that cannot be read must block instead of disappearing."""

    def _project(self, directory: str) -> Path:
        project = Path(directory)
        (project / "analysis" / "problem-map").mkdir(parents=True)
        (project / "analysis" / "source-facts").mkdir(parents=True)
        path = reasoning_contract_path(project, "Q1")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"question_id": "Q1"}), encoding="utf-8")
        return project

    def _codes(self, project: Path) -> list[str]:
        report = evaluate_modeling_reasoning_gate(project, "Q1")
        return [row["code"] for row in report["findings"]]

    def test_readable_source_reports_only_unregistered_prose(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = self._project(directory)
            (project / "analysis" / "problem-map" / "Q1.md").write_text(
                "| 小问 | 条件/约束 |\n|---|---|\n"
                "| Q1 | must remain feasible at every intermediate time |\n",
                encoding="utf-8",
            )
            self.assertEqual((), unreadable_load_bearing_sources(project, "Q1"))
            self.assertTrue(unregistered_load_bearing_prose(project, "Q1", ()))
            self.assertIn("MR_LOAD_BEARING_PROSE_UNREGISTERED", self._codes(project))
            self.assertNotIn("MR_LOAD_BEARING_SOURCE_UNREADABLE", self._codes(project))

    def test_undecodable_question_map_blocks_with_location_and_reason(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = self._project(directory)
            (project / "analysis" / "problem-map" / "Q1.md").write_bytes(b"\xff\xfe not utf-8")
            unreadable = unreadable_load_bearing_sources(project, "Q1")
            self.assertEqual(1, len(unreadable))
            self.assertIn("analysis/problem-map/Q1.md", unreadable[0])
            self.assertIn("UnicodeDecodeError", unreadable[0])
            report = evaluate_modeling_reasoning_gate(project, "Q1")
            rows = [row for row in report["findings"]
                    if row["code"] == "MR_LOAD_BEARING_SOURCE_UNREADABLE"]
            self.assertEqual(1, len(rows))
            self.assertEqual("BLOCK", rows[0]["severity"])
            self.assertIn("analysis/problem-map/Q1.md", rows[0]["message"])

    def test_malformed_source_facts_blocks_instead_of_skipping(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = self._project(directory)
            (project / "analysis" / "source-facts" / "Q1.json").write_text(
                "{not json", encoding="utf-8")
            unreadable = unreadable_load_bearing_sources(project, "Q1")
            self.assertEqual(1, len(unreadable))
            self.assertIn("analysis/source-facts/Q1.json", unreadable[0])
            self.assertIn("JSONDecodeError", unreadable[0])
            self.assertIn("MR_LOAD_BEARING_SOURCE_UNREADABLE", self._codes(project))


if __name__ == "__main__":
    unittest.main()
