from __future__ import annotations

import json
import unittest
from pathlib import Path

from cumcm_lab.topic_selection import analyze_topic, load_team_profile


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionBAnalysisTests(unittest.TestCase):
    def setUp(self) -> None:
        self.profile = load_team_profile(ROOT / "human/team-profile.yaml")
        self.problem = json.loads((ROOT / "knowledge/cumcm-history/problems/2025/B/problem-metadata.json").read_text(encoding="utf-8"))

    def test_b_gate_contract_covers_data_tasks_leakage_and_fallback(self) -> None:
        gates = analyze_topic(self.problem, self.profile)["specialized_gate"]["gates"]
        for name in ("data_complete", "data_scale_manageable", "labels_required", "time_structure", "spatial_structure", "network_structure", "prediction_task", "classification_task", "clustering_task", "image_task", "signal_task", "optimization_task", "leakage_control_available", "simple_baseline_available", "out_of_sample_validation", "stat_prediction_decision_chain", "model_piling_controlled", "evidence_chain_available", "fallback_available"):
            self.assertIn(name, gates)

    def test_prediction_without_validation_is_penalized(self) -> None:
        risky = dict(self.problem)
        risky.update(taxonomy_tags=["forecasting", "time_series"], validation_methods=[], competition_72h_risk="high")
        result = analyze_topic(risky, self.profile)
        self.assertIn("no_validation", [item["id"] for item in result["risk_deductions"]])
        self.assertIn("B_OUT_OF_SAMPLE_GAP", result["specialized_gate"]["blocking_or_conditional_risks"])


if __name__ == "__main__":
    unittest.main()
