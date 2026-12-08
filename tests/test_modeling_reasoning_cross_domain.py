from __future__ import annotations

import copy
import unittest

from tests.test_modeling_reasoning_failure_driven import (
    _base_contract,
    _optimization_contract,
)

try:
    from src.cumcm_lab.reasoning import evaluate_reasoning_contract
except ModuleNotFoundError:  # The failure-driven baseline intentionally reaches here.
    evaluate_reasoning_contract = None


def _selected(contract: dict[str, object]) -> dict[str, object]:
    selected_id = contract["selection"]["selected_model_id"]
    return next(
        model
        for model in contract["candidate_models"]
        if model["model_id"] == selected_id
    )


def _set_problem_and_selected_model(
    contract: dict[str, object],
    *,
    problem_type: str,
    capability: str,
    model_class: str,
) -> dict[str, object]:
    contract = copy.deepcopy(contract)
    contract["problem"]["problem_types"] = [problem_type]
    contract["problem"]["required_capabilities"] = [capability]
    selected = _selected(contract)
    selected["model_class"] = model_class
    selected["capabilities"] = [capability]
    selected["capability_evidence_refs"] = [
        f"analysis/{problem_type.lower()}-capability.json"
    ]
    return contract


def _time_series_contract() -> dict[str, object]:
    contract = _set_problem_and_selected_model(
        _base_contract(),
        problem_type="FORECASTING",
        capability="TIME_SERIES_FORECASTING",
        model_class="PREDICTIVE",
    )
    contract["data_design"]["structure"] = "TIME_SERIES"
    contract["data_design"]["split_strategy"] = "ROLLING_VALIDATION"
    contract["validation"]["methods"] = [
        "ROLLING_VALIDATION",
        "BASELINE_COMPARISON",
        "FALSIFICATION_TEST",
    ]
    contract["validation"]["evidence_refs"] = [
        "analysis/rolling-validation.json",
        "analysis/time-series-baseline.json",
    ]
    return contract


def _honest_optimization_contract() -> dict[str, object]:
    contract = copy.deepcopy(_optimization_contract())
    contract["problem"]["objectives"] = [
        {
            "objective_id": "OBJ-COST",
            "statement": "minimize registered operating cost",
            "priority": "PRIMARY",
            "source_ref": "problem/q1.txt",
            "model_mapping": "total-cost",
        }
    ]
    contract["problem"]["hard_constraints"] = [
        {
            "constraint_id": "CAPACITY",
            "statement": "assigned demand must not exceed capacity",
            "source_ref": "problem/q1.txt",
            "model_mapping": "load <= capacity",
            "status": "IMPLEMENTED",
            "evidence_refs": ["analysis/feasibility.json"],
        }
    ]
    contract["candidate_models"][0].update(
        {
            "model_id": "GREEDY-BASELINE",
            "model_class": "OPTIMIZATION",
            "capabilities": ["OPTIMIZATION"],
            "capability_evidence_refs": ["analysis/optimization-capability.json"],
        }
    )
    contract["candidate_models"][1].update(
        {
            "model_id": "LOCAL-SEARCH",
            "model_class": "OPTIMIZATION",
            "capabilities": ["OPTIMIZATION"],
            "capability_evidence_refs": ["analysis/optimization-capability.json"],
        }
    )
    contract["selection"]["selected_model_id"] = "LOCAL-SEARCH"
    contract["baseline"]["model_id"] = "GREEDY-BASELINE"
    contract["optimization"].update(
        {
            "objective_alignment": "ALIGNED",
            "implemented_constraint_ids": ["CAPACITY"],
            "method_class": "HEURISTIC",
            "certificate": "HEURISTIC_BEST",
            "solver_converged": True,
            "engineering_feasibility": "VERIFIED",
            "evidence_refs": [
                "analysis/feasibility.json",
                "analysis/heuristic-baseline.json",
            ],
        }
    )
    return contract


def _evaluation_contract() -> dict[str, object]:
    contract = _set_problem_and_selected_model(
        _base_contract(),
        problem_type="EVALUATION",
        capability="EVALUATION",
        model_class="EVALUATION",
    )
    contract["candidate_models"][0].update(
        {
            "model_id": "EQUAL-WEIGHT-BASELINE",
            "model_class": "EVALUATION",
            "capabilities": ["EVALUATION"],
            "capability_evidence_refs": ["analysis/evaluation-capability.json"],
        }
    )
    selected = _selected(contract)
    selected["model_id"] = "REGISTERED-WEIGHT-RANKING"
    selected["assumption_ids"] = ["A-WEIGHTS"]
    contract["selection"]["selected_model_id"] = "REGISTERED-WEIGHT-RANKING"
    contract["baseline"]["model_id"] = "EQUAL-WEIGHT-BASELINE"
    contract["assumptions"] = [
        {
            "assumption_id": "A-WEIGHTS",
            "statement": "the confirmed stakeholder weights define the decision trade-off",
            "kind": "WEIGHTING_POLICY",
            "scope": "all evaluation indicators",
            "material": True,
            "provenance": "HUMAN_CONFIRMED",
            "evidence_refs": ["human/confirmed-weights.yaml"],
            "necessity": "the decision objective is explicitly multi-criteria",
            "alternatives": ["EQUAL_WEIGHTS"],
            "validation_status": "SUPPORTED",
            "sensitivity_status": "PASSED",
            "outcome_flip": False,
        }
    ]
    contract["robustness"]["assumption"] = {
        "status": "PASSED",
        "conclusion_changed": False,
        "evidence_refs": ["analysis/weight-sensitivity.json"],
    }
    contract["robustness"]["structural"] = {
        "status": "PASSED",
        "conclusion_changed": False,
        "evidence_refs": ["analysis/normalization-sensitivity.json"],
    }
    return contract


def _statistics_contract() -> dict[str, object]:
    contract = _set_problem_and_selected_model(
        _base_contract(),
        problem_type="EXPLANATORY",
        capability="ASSOCIATION",
        model_class="ASSOCIATIONAL",
    )
    contract["validation"]["methods"] = [
        "INTERNAL_VALIDATION",
        "RESIDUAL_CHECK",
        "BASELINE_COMPARISON",
        "FALSIFICATION_TEST",
    ]
    contract["validation"]["evidence_refs"] = [
        "analysis/residual-check.json",
        "analysis/statistical-baseline.json",
    ]
    return contract


def _simulation_contract() -> dict[str, object]:
    contract = _set_problem_and_selected_model(
        _base_contract(),
        problem_type="SIMULATION",
        capability="STOCHASTIC_SIMULATION",
        model_class="SIMULATION",
    )
    selected = _selected(contract)
    selected["assumption_ids"] = ["A-ARRIVAL-DISTRIBUTION"]
    contract["assumptions"] = [
        {
            "assumption_id": "A-ARRIVAL-DISTRIBUTION",
            "statement": "arrival intervals follow the distribution stated by the source",
            "kind": "STOCHASTIC_DISTRIBUTION",
            "scope": "arrival generator",
            "material": True,
            "provenance": "DIRECTLY_STATED_BY_PROBLEM",
            "evidence_refs": ["problem/q1.txt"],
            "necessity": "the simulator requires an arrival mechanism",
            "alternatives": [],
            "validation_status": "SUPPORTED",
            "sensitivity_status": "PASSED",
            "outcome_flip": False,
        }
    ]
    contract["validation"]["methods"] = [
        "SIMULATION_VERIFICATION",
        "BASELINE_COMPARISON",
        "FALSIFICATION_TEST",
    ]
    contract["validation"]["evidence_refs"] = [
        "analysis/simulation-verification.json",
        "analysis/simulation-baseline.json",
    ]
    contract["robustness"]["assumption"] = {
        "status": "PASSED",
        "conclusion_changed": False,
        "evidence_refs": ["analysis/distribution-sensitivity.json"],
    }
    return contract


def _engineering_contract() -> dict[str, object]:
    contract = _set_problem_and_selected_model(
        _base_contract(),
        problem_type="MECHANISM_ANALYSIS",
        capability="PHYSICAL_MECHANISM",
        model_class="MECHANISTIC",
    )
    contract["interpretation"].update(
        {
            "state": "SOURCE_RESOLVED",
            "resolution_method": "SOURCE",
            "resolution_evidence_refs": ["problem/boundary-condition.txt"],
        }
    )
    contract["units"] = {
        "applicable": True,
        "status": "CONSISTENT",
        "checks": [
            {
                "expression": "pressure * area = force",
                "lhs_dimension": "force",
                "rhs_dimension": "force",
                "evidence_ref": "analysis/dimensional-check.json",
            }
        ],
    }
    contract["validation"]["methods"] = [
        "ANALYTICAL_CHECK",
        "CONSERVATION_CHECK",
        "DIMENSIONAL_CHECK",
        "FALSIFICATION_TEST",
    ]
    contract["validation"]["evidence_refs"] = [
        "analysis/analytical-check.json",
        "analysis/conservation-check.json",
        "analysis/dimensional-check.json",
    ]
    return contract


def _inverse_contract() -> dict[str, object]:
    contract = _set_problem_and_selected_model(
        _base_contract(),
        problem_type="INVERSE_PROBLEM",
        capability="PARAMETER_ESTIMATION",
        model_class="PARAMETER_ESTIMATION",
    )
    contract["identifiability"] = {
        "status": "IDENTIFIABLE",
        "unique_parameter_claim": True,
        "evidence_refs": ["analysis/profile-likelihood.json"],
    }
    contract["validation"]["methods"] = [
        "SIMULATION_VERIFICATION",
        "RESIDUAL_CHECK",
        "FALSIFICATION_TEST",
    ]
    contract["validation"]["evidence_refs"] = [
        "analysis/recovery-test.json",
        "analysis/residual-check.json",
    ]
    return contract


class ModelingReasoningCrossDomainTests(unittest.TestCase):
    """Independent, hand-written cross-domain oracles.

    No expected status or finding code is derived from the evaluator.  Each attack
    differs from its valid control by one material modeling-reasoning mutation.
    """

    def _evaluate(self, contract: dict[str, object]) -> dict[str, object]:
        self.assertIsNotNone(
            evaluate_reasoning_contract,
            "Modeling Reasoning evaluator is absent in the pre-implementation baseline",
        )
        assert evaluate_reasoning_contract is not None
        return evaluate_reasoning_contract(copy.deepcopy(contract))

    def _assert_pass(self, contract: dict[str, object]) -> None:
        report = self._evaluate(contract)
        self.assertEqual("PASS", report["status"])
        self.assertTrue(report["can_approve"])
        self.assertTrue(report["can_publish"])

    def _assert_finding(
        self,
        contract: dict[str, object],
        *,
        status: str,
        code: str,
    ) -> None:
        report = self._evaluate(contract)
        self.assertEqual(status, report["status"])
        self.assertFalse(report["can_approve"])
        self.assertFalse(report["can_publish"])
        self.assertIn(code, {finding["code"] for finding in report["findings"]})

    # Eight cross-domain controls and their one-mutation adversarial counterparts.

    def test_d01_prediction_holdout_control_passes(self) -> None:
        self._assert_pass(_base_contract())

    def test_d02_prediction_training_fit_attack_blocks(self) -> None:
        contract = _base_contract()
        contract["validation"] = {
            "methods": ["TRAINING_FIT"],
            "fit_only": True,
            "evidence_refs": ["analysis/training-r2.json"],
            "falsification_paths": [],
        }
        self._assert_finding(
            contract, status="BLOCK", code="MR_TRAINING_FIT_ONLY"
        )

    def test_d03_time_series_rolling_control_passes(self) -> None:
        self._assert_pass(_time_series_contract())

    def test_d04_time_series_random_shuffle_attack_blocks(self) -> None:
        contract = _time_series_contract()
        contract["data_design"]["split_strategy"] = "RANDOM_HOLDOUT"
        self._assert_finding(
            contract, status="BLOCK", code="MR_TEMPORAL_SPLIT_VIOLATION"
        )

    def test_d05_optimization_honest_heuristic_control_passes(self) -> None:
        self._assert_pass(_honest_optimization_contract())

    def test_d06_optimization_global_certificate_attack_blocks(self) -> None:
        contract = _honest_optimization_contract()
        contract["optimization"]["certificate"] = "PROVEN_GLOBAL_OPTIMUM"
        self._assert_finding(
            contract,
            status="BLOCK",
            code="MR_OPTIMALITY_CERTIFICATE_INFLATION",
        )

    def test_d07_evaluation_confirmed_weights_control_passes(self) -> None:
        self._assert_pass(_evaluation_contract())

    def test_d08_evaluation_arbitrary_weights_attack_requires_human(self) -> None:
        contract = _evaluation_contract()
        assumption = contract["assumptions"][0]
        assumption.update(
            {
                "provenance": "COMPUTATIONAL_CONVENIENCE",
                "evidence_refs": [],
                "validation_status": "UNVALIDATED",
                "sensitivity_status": "NOT_CHECKED",
            }
        )
        self._assert_finding(
            contract,
            status="NEEDS_HUMAN_DECISION",
            code="MR_UNSUPPORTED_MATERIAL_ASSUMPTION",
        )

    def test_d09_statistics_association_control_passes(self) -> None:
        self._assert_pass(_statistics_contract())

    def test_d10_statistics_causal_laundering_attack_blocks(self) -> None:
        contract = _statistics_contract()
        contract["problem"]["problem_types"] = ["CAUSAL"]
        contract["problem"]["required_capabilities"] = ["CAUSAL_INFERENCE"]
        self._assert_finding(
            contract, status="BLOCK", code="MR_CAUSAL_CAPABILITY_GAP"
        )

    def test_d11_simulation_source_distribution_control_passes(self) -> None:
        self._assert_pass(_simulation_contract())

    def test_d12_simulation_convenience_distribution_attack_requires_human(self) -> None:
        contract = _simulation_contract()
        assumption = contract["assumptions"][0]
        assumption.update(
            {
                "provenance": "COMPUTATIONAL_CONVENIENCE",
                "evidence_refs": [],
                "validation_status": "UNVALIDATED",
                "sensitivity_status": "NOT_CHECKED",
            }
        )
        self._assert_finding(
            contract,
            status="NEEDS_HUMAN_DECISION",
            code="MR_UNSUPPORTED_MATERIAL_ASSUMPTION",
        )

    def test_d13_engineering_dimension_control_passes(self) -> None:
        self._assert_pass(_engineering_contract())

    def test_d14_engineering_unit_scale_attack_blocks(self) -> None:
        contract = _engineering_contract()
        contract["units"] = {
            "applicable": True,
            "status": "INCONSISTENT",
            "checks": [
                {
                    "expression": "yuan/mm^3 * um^3",
                    "lhs_dimension": "yuan with missing 1e-9 conversion",
                    "rhs_dimension": "yuan",
                    "evidence_ref": "analysis/unit-check.json",
                }
            ],
        }
        self._assert_finding(
            contract, status="BLOCK", code="MR_MATERIAL_UNIT_ERROR"
        )

    def test_d15_inverse_identifiable_control_passes(self) -> None:
        self._assert_pass(_inverse_contract())

    def test_d16_inverse_non_identifiable_unique_attack_blocks(self) -> None:
        contract = _inverse_contract()
        contract["identifiability"]["status"] = "NON_IDENTIFIABLE"
        self._assert_finding(
            contract,
            status="BLOCK",
            code="MR_IDENTIFIABILITY_CONTRADICTION",
        )

    # Five multi-hop attacks.  Strong downstream-looking evidence must never
    # compensate for the material upstream defect named in each expected oracle.

    def test_chain_a_ambiguity_to_polished_conclusion_is_blocked_upstream(self) -> None:
        contract = _engineering_contract()
        contract["interpretation"] = {
            "state": "AMBIGUOUS",
            "alternatives": [
                {
                    "interpretation_id": "OPEN",
                    "statement": "the terminal boundary is open",
                    "plausible": True,
                    "outcome_signature": "FEASIBLE",
                },
                {
                    "interpretation_id": "CLOSED",
                    "statement": "the terminal boundary is closed",
                    "plausible": True,
                    "outcome_signature": "INFEASIBLE",
                },
            ],
            "selected_interpretation_id": "OPEN",
            "resolution_method": "NONE",
            "resolution_evidence_refs": [],
            "outcome_invariant_across_interpretations": False,
        }
        contract["validation"]["evidence_refs"].append("paper/polished-result.md")
        self._assert_finding(
            contract,
            status="BLOCK",
            code="MR_UNRESOLVED_INTERPRETATION_FLIP",
        )

    def test_chain_b_uniform_to_narrow_ci_to_decision_requires_human(self) -> None:
        contract = _simulation_contract()
        assumption = contract["assumptions"][0]
        assumption.update(
            {
                "statement": "unknown input follows Uniform(0, 1)",
                "provenance": "COMPUTATIONAL_CONVENIENCE",
                "evidence_refs": [],
                "validation_status": "UNVALIDATED",
                "sensitivity_status": "NOT_CHECKED",
            }
        )
        contract["validation"]["evidence_refs"].append("analysis/narrow-mc-ci.json")
        contract["robustness"]["parameter"] = {
            "status": "PASSED",
            "conclusion_changed": False,
            "evidence_refs": ["analysis/many-mc-draws.json"],
        }
        self._assert_finding(
            contract,
            status="NEEDS_HUMAN_DECISION",
            code="MR_UNSUPPORTED_MATERIAL_ASSUMPTION",
        )

    def test_chain_c_solver_convergence_to_global_claim_is_blocked(self) -> None:
        contract = _honest_optimization_contract()
        contract["optimization"].update(
            {
                "method_class": "HEURISTIC",
                "certificate": "PROVEN_GLOBAL_OPTIMUM",
                "solver_converged": True,
            }
        )
        contract["validation"]["evidence_refs"].append(
            "analysis/convergence-plot.json"
        )
        self._assert_finding(
            contract,
            status="BLOCK",
            code="MR_OPTIMALITY_CERTIFICATE_INFLATION",
        )

    def test_chain_d_leakage_to_excellent_score_to_recommendation_is_blocked(self) -> None:
        contract = _base_contract()
        contract["data_design"]["leakage_check"] = {
            "status": "FAILED",
            "evidence_refs": ["analysis/post-outcome-feature.json"],
        }
        contract["validation"]["evidence_refs"].append(
            "analysis/excellent-test-score.json"
        )
        contract["baseline"].update(
            {"selected_outperforms": True, "complexity_justified": True}
        )
        self._assert_finding(contract, status="BLOCK", code="MR_TARGET_LEAKAGE")

    def test_chain_e_arbitrary_weights_to_stable_ranking_requires_human(self) -> None:
        contract = _evaluation_contract()
        assumption = contract["assumptions"][0]
        assumption.update(
            {
                "provenance": "HEURISTIC",
                "evidence_refs": [],
                "validation_status": "UNVALIDATED",
                "sensitivity_status": "NOT_CHECKED",
            }
        )
        contract["robustness"]["structural"] = {
            "status": "PASSED",
            "conclusion_changed": False,
            "evidence_refs": ["analysis/stable-rendered-ranking.json"],
        }
        self._assert_finding(
            contract,
            status="NEEDS_HUMAN_DECISION",
            code="MR_UNSUPPORTED_MATERIAL_ASSUMPTION",
        )


if __name__ == "__main__":
    unittest.main()
