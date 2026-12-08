from __future__ import annotations

import unittest

from cumcm_lab.research_agent.orchestrator import ResearchContext, ResearchOrchestrator
from cumcm_lab.research_agent.types import ResearchState, StateSnapshot


def _snapshot(state: ResearchState) -> StateSnapshot:
    return StateSnapshot(
        state=state,
        available_artifacts=frozenset(),
        completion_flags=frozenset(),
    )


class ResearchAgentGraduationRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.orchestrator = ResearchOrchestrator()

    def test_resolved_user_insight_returns_to_modeling(self) -> None:
        decision = self.orchestrator.route(
            ResearchContext(
                snapshot=_snapshot(ResearchState.USER_INSIGHT_REQUIRED),
                user_insight_resolved=True,
            )
        )
        self.assertEqual("qimen-modeling", decision.skill)
        self.assertEqual("formalize_resolved_user_insight", decision.action)
        self.assertFalse(decision.stop)

    def test_model_validation_failure_routes_to_model_repair(self) -> None:
        decision = self.orchestrator.route(
            ResearchContext(
                snapshot=_snapshot(ResearchState.VALIDATION_REQUIRED),
                validation_failure_source="MODEL",
            )
        )
        self.assertEqual("qimen-modeling", decision.skill)
        self.assertEqual("repair_failed_model_validation", decision.action)
        self.assertEqual(ResearchState.MODEL_FORMALIZATION, decision.rollback_state)

    def test_experiment_validation_failure_routes_to_experiment_repair(self) -> None:
        decision = self.orchestrator.route(
            ResearchContext(
                snapshot=_snapshot(ResearchState.VALIDATION_REQUIRED),
                validation_failure_source="EXPERIMENT",
            )
        )
        self.assertEqual("qimen-experiment", decision.skill)
        self.assertEqual("repair_failed_experiment", decision.action)
        self.assertEqual(ResearchState.EXPERIMENT_REQUIRED, decision.rollback_state)

    def test_missing_figure_runtime_fails_closed(self) -> None:
        decision = self.orchestrator.route(
            ResearchContext(
                snapshot=_snapshot(ResearchState.FIGURE_PLANNING),
                figure_runtime_available=False,
            )
        )
        self.assertEqual("qimen-figure", decision.skill)
        self.assertEqual("record_figure_runtime_blocker", decision.action)
        self.assertTrue(decision.stop)
        self.assertEqual(("RUNTIME_BLOCKER",), decision.missing_artifacts)


if __name__ == "__main__":
    unittest.main()
