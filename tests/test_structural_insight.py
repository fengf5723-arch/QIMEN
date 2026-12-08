from __future__ import annotations

import unittest

from cumcm_lab.innovation_reasoning import (
    STRUCTURAL_LENSES,
    Candidate,
    CandidateRole,
    assess_candidate_role_coverage,
    build_structural_insight,
)


def candidate(identifier: str, role: CandidateRole) -> Candidate:
    return Candidate(
        candidate_id=identifier,
        hypothesis_id=f"H-{identifier}",
        problem_connection="registered problem structure",
        mathematical_definition="a computable mapping",
        mathematical_delta=f"delta-{identifier}",
        computable=True,
        validation_plan="run the common falsification fixture",
        key_assumptions=("registered scope",),
        known_weakness="may fail on an extreme case",
        role=role,
    )


class StructuralInsightTests(unittest.TestCase):
    def test_all_lenses_are_attempted_without_forcing_a_novel_finding(self) -> None:
        probes = {lens: "NO_USEFUL_STRUCTURE_FOUND" for lens in STRUCTURAL_LENSES}
        insight = build_structural_insight(
            question_id="Q1",
            probes=probes,
            no_useful_reason="All cheap probes reduced to the existing baseline.",
        )

        self.assertEqual(insight.status, "NO_USEFUL_STRUCTURE_FOUND")
        self.assertEqual(insight.useful_findings, ())

    def test_missing_probe_is_rejected_as_an_incomplete_attempt_record(self) -> None:
        probes = {lens: "NO_USEFUL_STRUCTURE_FOUND" for lens in STRUCTURAL_LENSES[:-1]}
        with self.assertRaisesRegex(ValueError, "missing structural probes"):
            build_structural_insight(
                question_id="Q1",
                probes=probes,
                no_useful_reason="not found",
            )

    def test_candidate_rival_and_falsifier_roles_are_visible(self) -> None:
        assessment = assess_candidate_role_coverage(
            [
                candidate("C", CandidateRole.CANDIDATE),
                candidate("R", CandidateRole.RIVAL),
                candidate("F", CandidateRole.FALSIFIER),
            ]
        )

        self.assertTrue(assessment.ready)
        self.assertEqual(assessment.missing, ())


if __name__ == "__main__":
    unittest.main()
