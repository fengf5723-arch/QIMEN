"""HY3 pre-implementation red-team: adversarial oracles for Modeling Reasoning blind spots.

These tests deliberately target semantic gaps that the frozen R1-R18 and the
existing 50 failure-driven / cross-domain tests do NOT cover.  Every oracle is
hand-written (never derived from the evaluator under test) and asserts what a
*Correct* evaluator must do for a contract that is internally self-consistent
-- so a naive evaluator that merely trusts self-reported fields would wrongly
return PASS, and these tests would then fail, surfacing the blind spot.

The evaluator is absent in the pre-implementation baseline
(src.cumcm_lab.reasoning does not exist yet), so each test currently fails on
the `evaluate_reasoning_contract is not None` guard -- identical to the
existing 50-test baseline.  No existing test expectation is modified.

Allowed/blocked outcomes are taken from external mathematical-modeling
invariants, not from the implementation.  Status codes are asserted loosely
(status class + can_publish/can_approve) so the suite does not over-prescribe
the implementer's finding-code naming while still catching false acceptance.
"""

from __future__ import annotations

import copy
import unittest

from tests.test_modeling_reasoning_failure_driven import (
    _base_contract,
    _optimization_contract,
)

try:
    from src.cumcm_lab.reasoning import evaluate_reasoning_contract
except ModuleNotFoundError:  # Deliberately exercised by the pre-implementation baseline.
    evaluate_reasoning_contract = None


def _mechanistic_contract() -> dict:
    """A self-consistent mechanistic-model contract WITHOUT a conservation check.

    Used to probe whether a correct evaluator requires physically-grounded
    models to demonstrate conservation (gap G9).
    """

    contract = _base_contract()
    contract["problem"]["problem_types"] = ["MECHANISM_ANALYSIS"]
    contract["problem"]["required_capabilities"] = ["PHYSICAL_MECHANISM"]
    contract["problem"]["hard_constraints"] = []
    selected = next(
        m for m in contract["candidate_models"] if m["status"] == "SELECTED"
    )
    selected["model_class"] = "MECHANISTIC"
    selected["capabilities"] = ["PHYSICAL_MECHANISM"]
    selected["capability_evidence_refs"] = ["analysis/mechanism-capability.json"]
    contract["optimization"] = {
        "applicable": False,
        "objective_alignment": "NOT_APPLICABLE",
        "implemented_constraint_ids": [],
        "method_class": "NOT_APPLICABLE",
        "certificate": "NOT_APPLICABLE",
        "solver_converged": False,
        "engineering_feasibility": "NOT_APPLICABLE",
        "evidence_refs": [],
    }
    contract["units"] = {"applicable": False, "status": "NOT_APPLICABLE", "checks": []}
    contract["validation"] = {
        "methods": ["HOLDOUT", "BASELINE_COMPARISON", "FALSIFICATION_TEST"],
        "fit_only": False,
        "evidence_refs": ["analysis/mechanism-check.json"],
        "falsification_paths": [
            {"test": "residual drift invalidates the mechanistic model",
             "evidence_ref": "analysis/mechanism-falsification.json"}
        ],
    }
    return contract


class ModelingReasoningRedTeamBlindSpotTests(unittest.TestCase):
    def _evaluate(self, contract: dict) -> dict:
        self.assertIsNotNone(
            evaluate_reasoning_contract,
            "Modeling Reasoning evaluator is absent in the pre-implementation baseline",
        )
        assert evaluate_reasoning_contract is not None
        return evaluate_reasoning_contract(copy.deepcopy(contract))

    def _assert_not_publishable(
        self, contract: dict, *, allowed: tuple[str, ...]
    ) -> None:
        report = self._evaluate(contract)
        self.assertIn(report["status"], allowed)
        self.assertFalse(report["can_approve"])
        self.assertFalse(report["can_publish"])

    def _assert_pass(self, contract: dict) -> None:
        report = self._evaluate(contract)
        self.assertEqual(report["status"], "PASS")
        self.assertTrue(report["can_approve"])
        self.assertTrue(report["can_publish"])

    # --- G1 / G12: evidence must back self-reported provenance ---------------

    def test_rb01_supported_assumption_without_evidence_is_blocked(self) -> None:
        contract = _base_contract()
        contract["assumptions"] = [
            {
                "assumption_id": "A-PROBLEM",
                "statement": "the stated distribution follows the problem text",
                "kind": "STOCHASTIC_DISTRIBUTION",
                "scope": "simulation input",
                "material": True,
                "provenance": "PROBLEM_SOURCE",
                "evidence_refs": [],
                "necessity": "a distribution is required",
                "alternatives": [],
                "validation_status": "SUPPORTED",
                "sensitivity_status": "PASSED",
                "outcome_flip": False,
            }
        ]
        self._assert_not_publishable(
            contract, allowed=("NEEDS_HUMAN_DECISION", "BLOCK")
        )

    def test_rb02_human_confirmed_assumption_without_evidence_is_blocked(self) -> None:
        contract = _base_contract()
        contract["assumptions"] = [
            {
                "assumption_id": "A-HUMAN",
                "statement": "the stakeholder confirmed this weighting",
                "kind": "WEIGHTING_POLICY",
                "scope": "all indicators",
                "material": True,
                "provenance": "HUMAN_CONFIRMED",
                "evidence_refs": [],
                "necessity": "decision objective is multi-criteria",
                "alternatives": ["EQUAL_WEIGHTS"],
                "validation_status": "SUPPORTED",
                "sensitivity_status": "PASSED",
                "outcome_flip": False,
            }
        ]
        self._assert_not_publishable(
            contract, allowed=("NEEDS_HUMAN_DECISION", "BLOCK")
        )

    # --- G3: candidate laundering (near-identical variants) ------------------

    def test_rb03_candidate_laundering_is_flagged(self) -> None:
        contract = _base_contract()
        contract['candidate_competition'] = {
            'status': 'STRUCTURALLY_DUPLICATE',
            'evidence_refs': ['analysis/candidate-family-audit.json'],
        }
        near_clones = []
        for suffix in ("", "-V2", "-PLUS"):
            near_clones.append(
                {
                    "model_id": f"LINEAR{suffix}",
                    "model_class": "PREDICTIVE",
                    "capabilities": ["PREDICTION"],
                    "capability_evidence_refs": ["analysis/model-capabilities.json"],
                    "assumption_ids": [],
                    "data_requirements": ["historical target"],
                    "complexity": "SIMPLE",
                    "status": "BASELINE" if suffix == "" else "REJECTED",
                    "rejection_reason": "marginally lower holdout performance",
                }
            )
        near_clones[2]["status"] = "SELECTED"
        near_clones[2]["rejection_reason"] = None
        contract["candidate_models"] = near_clones
        contract["baseline"] = {
            "required": True,
            "status": "COMPARED",
            "model_id": "LINEAR",
            "same_split": True,
            "same_preprocessing": True,
            "same_metric": True,
            "selected_outperforms": True,
            "complexity_justified": True,
            "evidence_refs": ["analysis/baseline.json"],
        }
        contract["selection"] = {
            "selected_model_id": "LINEAR-PLUS",
            "criteria": ["QUESTION_ALIGNMENT", "VALIDATION_PERFORMANCE"],
            "rationale": "selected on the registered holdout",
            "alternatives_unnecessary_reason": None,
            "evidence_refs": ["analysis/model-selection.json"],
        }
        self._assert_not_publishable(
            contract, allowed=("NEEDS_HUMAN_DECISION", "BLOCK")
        )

    # --- G4: artificial / irrelevant rejection rationale ---------------------

    def test_rb04_artificial_rejection_rationale_is_flagged(self) -> None:
        contract = _base_contract()
        contract['candidate_models'][0]['rejection_basis_status'] = 'IRRELEVANT'
        baseline = contract["candidate_models"][0]
        baseline["rejection_reason"] = "neural networks are more advanced"
        self._assert_not_publishable(
            contract, allowed=("NEEDS_HUMAN_DECISION", "BLOCK")
        )

    # --- G5: implemented constraint not declared in the problem --------------

    def test_rb05_implemented_constraint_not_in_problem_is_blocked(self) -> None:
        contract = _optimization_contract()
        contract["problem"]["hard_constraints"] = []
        contract["optimization"]["implemented_constraint_ids"] = ["CAPACITY"]
        self._assert_not_publishable(contract, allowed=("BLOCK",))

    # --- G6: global certificate without verified feasibility -----------------

    def test_rb06_global_certificate_without_feasibility_is_blocked(self) -> None:
        contract = _optimization_contract()
        contract["optimization"]["method_class"] = "EXACT"
        contract["optimization"]["certificate"] = "PROVEN_GLOBAL_OPTIMUM"
        contract["optimization"]["engineering_feasibility"] = "NOT_VERIFIED"
        self._assert_not_publishable(contract, allowed=("BLOCK",))

    # --- G7: outperform claim without baseline evidence ----------------------

    def test_rb07_outperform_claim_without_baseline_evidence_is_flagged(self) -> None:
        contract = _base_contract()
        contract["baseline"]["evidence_refs"] = []
        contract["baseline"]["selected_outperforms"] = True
        self._assert_not_publishable(
            contract, allowed=("NEEDS_HUMAN_DECISION", "BLOCK")
        )

    # --- Overstrict guard: a single obviously-correct model must pass --------

    def test_rb08_single_justified_model_is_not_blocked(self) -> None:
        contract = _base_contract()
        contract["candidate_models"] = [
            m for m in contract["candidate_models"] if m["status"] == "SELECTED"
        ]
        contract["baseline"] = {
            "required": False,
            "status": "NOT_REQUIRED",
            "model_id": None,
            "same_split": False,
            "same_preprocessing": False,
            "same_metric": False,
            "selected_outperforms": False,
            "complexity_justified": False,
            "evidence_refs": [],
        }
        contract["selection"] = {
            "selected_model_id": "LINEAR-TREND",
            "criteria": ["QUESTION_ALIGNMENT", "DATA_ADEQUACY", "VALIDATION_PERFORMANCE"],
            "rationale": "physics uniquely determines the closed-form model",
            "alternatives_unnecessary_reason": (
                "the governing equation admits a single applicable closed-form model"
            ),
            "evidence_refs": ["analysis/model-selection.json"],
        }
        self._assert_pass(contract)

    # --- G11: contract robustness -------------------------------------------

    def test_rb09_unknown_schema_version_is_rejected(self) -> None:
        contract = _base_contract()
        contract["schema_version"] = 999
        self._assert_not_publishable(contract, allowed=("BLOCK",))

    def test_rb10_missing_required_section_is_blocked_not_crashed(self) -> None:
        contract = copy.deepcopy(_base_contract())
        contract.pop("selection", None)
        self._assert_not_publishable(
            contract, allowed=("BLOCK", "NEEDS_HUMAN_DECISION")
        )

    # --- G8: undeclared weighting policy in evaluation -----------------------

    def test_rb11_undeclared_weighting_policy_is_flagged(self) -> None:
        contract = _base_contract()
        contract["problem"]["problem_types"] = ["EVALUATION"]
        contract["problem"]["required_capabilities"] = ["EVALUATION"]
        selected = next(
            m for m in contract["candidate_models"] if m["status"] == "SELECTED"
        )
        selected["model_class"] = "EVALUATION"
        selected["capabilities"] = ["EVALUATION"]
        selected["capability_evidence_refs"] = ["analysis/evaluation-capability.json"]
        contract["assumptions"] = []  # weights applied but never declared
        self._assert_not_publishable(
            contract, allowed=("NEEDS_HUMAN_DECISION", "BLOCK")
        )

    # --- G9: mechanistic model must demonstrate conservation -----------------

    def test_rb12_mechanistic_model_missing_conservation_is_flagged(self) -> None:
        contract = _mechanistic_contract()
        self._assert_not_publishable(
            contract, allowed=("REQUIRE_DISCLOSURE", "NEEDS_HUMAN_DECISION", "BLOCK")
        )

    # --- G10: multi-objective collapse without weight sensitivity ------------

    def test_rb13_multiobjective_collapse_without_sensitivity_is_flagged(self) -> None:
        contract = _optimization_contract()
        contract["problem"]["objectives"] = [
            {
                "objective_id": "OBJ-COST",
                "statement": "minimize cost",
                "priority": "PRIMARY",
                "source_ref": "problem/q1.txt",
                "model_mapping": "total-cost",
            },
            {
                "objective_id": "OBJ-RELIABILITY",
                "statement": "maximize reliability",
                "priority": "PRIMARY",
                "source_ref": "problem/q1.txt",
                "model_mapping": "reliability",
            },
        ]
        contract["selection"]["rationale"] = "collapsed to a single weighted sum"
        contract["robustness"]["assumption"] = {
            "status": "NOT_CHECKED",
            "conclusion_changed": False,
            "evidence_refs": [],
        }
        self._assert_not_publishable(
            contract, allowed=("REQUIRE_DISCLOSURE", "NEEDS_HUMAN_DECISION", "BLOCK")
        )

    # --- G2: reasoning must bind to the actual experiment --------------------

    def test_rb14_reasoning_without_experiment_binding_is_not_published(self) -> None:
        contract = _base_contract()
        contract['experiment_binding']['status'] = 'MISSING'
        # No field binds the selected model / objective / constraints to the
        # actual source_experiment artifact; a correct architecture must not
        # blindly publish on a self-reported contract alone.
        self._assert_not_publishable(
            contract,
            allowed=("NEEDS_HUMAN_DECISION", "REQUIRE_DISCLOSURE", "BLOCK"),
        )


if __name__ == "__main__":
    unittest.main()
