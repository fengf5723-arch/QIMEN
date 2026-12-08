from __future__ import annotations

import json
import unittest
from pathlib import Path

from cumcm_lab.topic_selection import analyze_topic, load_team_profile


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionAAnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = load_team_profile(ROOT / "human/team-profile.yaml")
        self.problem = json.loads((ROOT / "knowledge/cumcm-history/problems/2025/A/problem-metadata.json").read_text(encoding="utf-8"))

    def test_a_gate_contract_and_ready_level(self) -> None:
        result = analyze_topic(self.problem, self.profile)
        self.assertIn(result["readiness_level"], {"A_READY", "A_CONDITIONAL", "A_HIGH_RISK", "A_REJECT"})
        required = {"mechanism_identified", "ode_required", "pde_required", "inverse_problem", "discretization_required", "professional_software_required", "validation_available", "simple_baseline_available", "units_auditable", "initial_boundary_conditions_auditable", "author_explainable", "feasible_in_72h", "fallback_available"}
        self.assertEqual(set(result["specialized_gate"]["gates"]), required)

    def test_complex_pde_without_boundary_evidence_is_not_ready(self) -> None:
        risky = dict(self.problem)
        risky.update(title="复杂PDE与COMSOL平台", overall_skill_support="unsupported", competition_72h_risk="high")
        result = analyze_topic(risky, self.profile)
        self.assertIn(result["readiness_level"], {"A_HIGH_RISK", "A_REJECT"})
        self.assertIn("complex_pde_or_professional_software", [item["id"] for item in result["risk_deductions"]])


if __name__ == "__main__":
    unittest.main()
