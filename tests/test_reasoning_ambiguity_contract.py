"""Phase 2 — the reasoning contract must consume registered ambiguity evidence.

Reported defect: the contract reported `interpretation.state = "UNAMBIGUOUS"`
and `outcome_invariant_across_interpretations = true` as constants, even when the
project carried a registered, open, high-impact interpretation ambiguity
(`semantics/ambiguity.py` existed and was never read by `reasoning/`).

Rule pinned here: with no registered ambiguity the previous behaviour is
unchanged; with a registered **open** ambiguity the contract must say so and must
not assert outcome invariance unless the registry claims it.
"""

from __future__ import annotations

import unittest

from cumcm_lab.reasoning.contracts import build_minimal_reasoning_contract


def registry(*, status: str, invariant: bool | None = None,
             interpretations=("demand is the daily mean", "demand is the daily peak"),
             question: str = "Q1", affected: tuple[str, ...] = ("result:Q1",)) -> dict:
    entry = {
        "ambiguity_id": "AMB-Q1-001",
        "question": question,
        "why_ambiguous": "the brief never fixes whether demand is a mean or a peak",
        "severity": "P1",
        "impact": "HIGH",
        "status": status,
        "allowed_interpretations": list(interpretations),
        "resolution_rule": "AUTHOR_DECISION",
        "evidence_refs": ["analysis/Q1-ambiguity.md"],
        "affected_artifact_ids": list(affected),
    }
    if invariant is not None:
        entry["outcome_invariant_across_interpretations"] = invariant
    return {"schema_version": 1, "registry_id": "REG-1", "entries": [entry],
            "registry_hash": "a" * 64}


def contract(**overrides) -> dict:
    arguments = {
        "question_id": "Q1",
        "source_experiment": "EXP-Q1-001",
        "problem_type": "optimization",
        "required_capability": "optimization",
        "objective_statement": "maximise served demand",
        "objective_source_ref": "analysis/Q1-objective.md",
        "objective_model_mapping": "served variables",
        "selected_model_id": "M1",
        "model_class": "milp",
        "candidate_model_ids": ["M1"],
        "baseline_model_id": "B1",
        "selection_evidence_refs": ["experiments/EXP-Q1-001"],
        "validation_methods": ["backtest"],
        "validation_evidence_refs": ["experiments/EXP-Q1-001"],
        "interpretation_statement": "registered problem as stated",
        "interpretation_evidence_refs": ["problem/statement.md"],
    }
    arguments.update(overrides)
    return build_minimal_reasoning_contract(**arguments)


class AmbiguityConsumptionTests(unittest.TestCase):
    def test_without_a_registry_the_previous_default_is_unchanged(self):
        block = contract()["interpretation"]
        self.assertEqual(block["state"], "UNAMBIGUOUS")
        self.assertEqual(block["selected_interpretation_id"], "REGISTERED-TASK")
        self.assertEqual(block["resolution_method"], "SOURCE")
        self.assertTrue(block["outcome_invariant_across_interpretations"])
        self.assertEqual(len(block["alternatives"]), 1)

    def test_open_ambiguity_is_reported_instead_of_unambiguous(self):
        block = contract(ambiguity_registry=registry(status="OPEN"))["interpretation"]
        self.assertEqual(block["state"], "AMBIGUOUS")
        self.assertEqual(block["selected_interpretation_id"], "UNRESOLVED")
        self.assertEqual(block["resolution_method"], "AUTHOR_DECISION")
        self.assertEqual(block["resolution_evidence_refs"], ["analysis/Q1-ambiguity.md"])
        self.assertEqual(len(block["alternatives"]), 2)
        self.assertEqual({item["plausible"] for item in block["alternatives"]}, {True})
        self.assertEqual(block["ambiguity_ids"], ["AMB-Q1-001"])
        self.assertEqual(block["ambiguity_impact"], "HIGH")
        self.assertEqual(block["ambiguity_registry_hash"], "a" * 64)

    def test_invariance_is_not_asserted_without_registry_evidence(self):
        block = contract(ambiguity_registry=registry(status="OPEN"))["interpretation"]
        self.assertFalse(block["outcome_invariant_across_interpretations"])
        claimed = contract(ambiguity_registry=registry(status="OPEN", invariant=True))["interpretation"]
        self.assertTrue(claimed["outcome_invariant_across_interpretations"])

    def test_resolved_ambiguity_keeps_the_default_block(self):
        block = contract(ambiguity_registry=registry(status="RESOLVED"))["interpretation"]
        self.assertEqual(block["state"], "UNAMBIGUOUS")

    def test_ambiguity_for_another_question_is_not_applied(self):
        unrelated = registry(status="OPEN", question="Q9", affected=("result:Q9",))
        block = contract(ambiguity_registry=unrelated)["interpretation"]
        self.assertEqual(block["state"], "UNAMBIGUOUS")

    def test_ambiguity_is_matched_through_affected_artifacts_too(self):
        other_question = registry(status="OPEN", question="Q9", affected=("result:Q1",))
        block = contract(ambiguity_registry=other_question)["interpretation"]
        self.assertEqual(block["state"], "AMBIGUOUS")

    def test_entries_without_enumerated_alternatives_do_not_change_the_block(self):
        block = contract(ambiguity_registry=registry(status="OPEN", interpretations=()))["interpretation"]
        self.assertEqual(block["state"], "UNAMBIGUOUS")

    def test_malformed_registry_is_ignored_rather_than_crashing(self):
        for payload in (None, [], {}, {"entries": "not-a-list"}, {"entries": [None, 3]}):
            block = contract(ambiguity_registry=payload)["interpretation"]
            self.assertEqual(block["state"], "UNAMBIGUOUS")


if __name__ == "__main__":
    unittest.main()
