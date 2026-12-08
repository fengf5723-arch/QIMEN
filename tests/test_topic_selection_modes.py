from __future__ import annotations

import unittest

from cumcm_lab.topic_selection import SELECTION_MODE_WEIGHTS, selection_metrics


class TopicSelectionModeTests(unittest.TestCase):
    def test_mode_weights_are_complete_and_problem_code_free(self) -> None:
        self.assertEqual(set(SELECTION_MODE_WEIGHTS), {"training", "competition"})
        for weights in SELECTION_MODE_WEIGHTS.values():
            self.assertAlmostEqual(sum(weights.values()), 1.0)
            self.assertNotIn("problem_code", weights)

    def test_training_rewards_auditable_capability_gap_not_problem_letter(self) -> None:
        common = {
            "readiness_score": 80,
            "technical_depth": 50,
            "capability_gap_exposure": 20,
            "validation_value": 80,
            "paper_value": 80,
            "completion_risk_score": 25,
            "group_gate": {"passed": True},
        }
        challenge = dict(common, technical_depth=90, capability_gap_exposure=90)
        ordinary = selection_metrics(common, "training")
        exposed = selection_metrics(challenge, "training")
        self.assertGreater(exposed["selection_score"], ordinary["selection_score"])
        self.assertEqual(exposed["problem_code_bias"], 0)

    def test_competition_rewards_completion_safety(self) -> None:
        common = {
            "readiness_score": 80,
            "technical_depth": 80,
            "capability_gap_exposure": 80,
            "validation_value": 80,
            "paper_value": 80,
            "group_gate": {"passed": True},
        }
        safe = selection_metrics(dict(common, completion_risk_score=10), "competition")
        risky = selection_metrics(dict(common, completion_risk_score=70), "competition")
        self.assertGreater(safe["selection_score"], risky["selection_score"])


if __name__ == "__main__":
    unittest.main()
