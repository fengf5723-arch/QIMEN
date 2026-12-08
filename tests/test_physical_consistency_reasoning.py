"""Regression fixtures abstracted from the 2022-A Q3/Q4 real failure."""
from __future__ import annotations

import unittest

import numpy as np

from src.cumcm_lab.reasoning import (
    assess_model_agreement,
    check_conservation_closure,
    check_conservative_force_integrability,
    check_coordinate_contract,
    check_dimension_balance,
    check_limiting_case,
    check_mass_matrix,
    check_oracle_term_coverage,
    check_potential_force_consistency,
    select_applicable_invariants,
    semantic_matrix_max_abs,
)


class PhysicalConsistencyReasoningTests(unittest.TestCase):
    def test_p1_individually_plausible_gravity_terms_fail_integrability(self) -> None:
        # Coordinates (s,phi): legacy cross partials have opposite signs.
        legacy_jacobian = np.array([[0.0, 7.0], [-7.0, 0.0]])
        result = check_conservative_force_integrability(legacy_jacobian)
        self.assertEqual("FAIL", result.status)
        self.assertGreater(result.metric, 0.0)

    def test_corrected_gravity_field_passes_integrability(self) -> None:
        corrected_jacobian = np.array([[0.0, 7.0], [7.0, 0.0]])
        self.assertEqual(
            "PASS", check_conservative_force_integrability(corrected_jacobian).status
        )

    def test_p2_shared_wrong_sign_agreement_is_not_physical_validation(self) -> None:
        physical = check_conservative_force_integrability(
            np.array([[0.0, 7.0], [-7.0, 0.0]])
        )
        assessment = assess_model_agreement(
            1e-12, agreement_tolerance=1e-6,
            independent_physical_checks=[physical],
        )
        self.assertEqual("FAIL", assessment.status)

    def test_p3_equal_raw_arrays_with_swapped_semantics_are_caught(self) -> None:
        expected = np.array([[1.0, 2.0], [3.0, 4.0]])
        raw_equal = expected.copy()
        error = semantic_matrix_max_abs(
            expected, ["position", "velocity"],
            raw_equal, ["velocity", "position"],
        )
        self.assertGreater(error, 0.0)

    def test_p4_model_agreement_without_physical_oracle_is_diagnostic(self) -> None:
        assessment = assess_model_agreement(0.0, agreement_tolerance=1e-9)
        self.assertEqual("DIAGNOSTIC", assessment.status)

    def test_p5_missing_added_inertia_in_energy_oracle_is_caught(self) -> None:
        result = check_oracle_term_coverage(
            {"float_kinetic", "added_mass", "added_inertia", "oscillator_kinetic"},
            {"float_kinetic", "added_mass", "oscillator_kinetic"},
        )
        self.assertEqual("FAIL", result.status)
        self.assertIn("added_inertia", result.reason)

    def test_coordinate_contract_requires_orientation_and_output_mapping(self) -> None:
        incomplete = {
            "coordinates": [{"name": "phi", "meaning": "angle", "unit": "rad"}],
            "kinematics": {"x": "s*sin(phi)"},
            "state_semantics": {"2": "phi"},
        }
        self.assertEqual("FAIL", check_coordinate_contract(incomplete).status)
        complete = {
            "coordinates": [{
                "name": "phi", "meaning": "absolute shaft angle",
                "positive_direction": "clockwise from upward vertical", "unit": "rad",
            }],
            "kinematics": {"x": "s*sin(phi)", "z": "z0+s*cos(phi)"},
            "state_semantics": {"2": "phi"},
            "output_semantics": {"oscillator_theta": "phi"},
        }
        self.assertEqual("PASS", check_coordinate_contract(complete).status)

    def test_mass_matrix_mutations_are_caught(self) -> None:
        control = check_mass_matrix(np.array([[2.0, 0.2], [0.2, 1.0]]))
        self.assertTrue(all(item.status == "PASS" for item in control.values()))
        asymmetric = check_mass_matrix(np.array([[2.0, 0.4], [0.2, 1.0]]))
        self.assertEqual("FAIL", asymmetric["symmetry"].status)
        indefinite = check_mass_matrix(np.array([[1.0, 2.0], [2.0, 1.0]]))
        self.assertEqual("FAIL", indefinite["positive_definite"].status)

    def test_dimension_mutation_is_caught(self) -> None:
        force = {"mass": 1, "length": 1, "time": -2}
        self.assertEqual("PASS", check_dimension_balance(force, force).status)
        energy = {"mass": 1, "length": 2, "time": -2}
        self.assertEqual("FAIL", check_dimension_balance(force, energy).status)

    def test_damping_zero_limit_must_remove_damping_term(self) -> None:
        expected_acceleration = np.array([-2.0, -4.0])
        self.assertEqual(
            "PASS",
            check_limiting_case(expected_acceleration, expected_acceleration).status,
        )
        retained_damping_mutation = np.array([-2.2, -4.4])
        self.assertEqual(
            "FAIL",
            check_limiting_case(retained_damping_mutation, expected_acceleration).status,
        )

    def test_conservation_sign_mutation_is_caught(self) -> None:
        control = check_conservation_closure(
            initial_quantity=10.0,
            final_quantity=8.0,
            dissipated_quantity=2.0,
        )
        mutation = check_conservation_closure(
            initial_quantity=10.0,
            final_quantity=12.0,
            dissipated_quantity=2.0,
        )
        self.assertEqual("PASS", control.status)
        self.assertEqual("FAIL", mutation.status)

    def test_direct_potential_force_sign_mutation_is_caught(self) -> None:
        gradient = np.array([3.0, -2.0])
        self.assertEqual(
            "PASS",
            check_potential_force_consistency(-gradient, gradient).status,
        )
        self.assertEqual(
            "FAIL",
            check_potential_force_consistency(gradient, gradient).status,
        )

    def test_invariant_selection_is_feature_specific(self) -> None:
        selected = select_applicable_invariants(
            has_equations=True,
            has_time_evolution=True,
            has_limit_parameters=True,
            claims_conservative_force=True,
            has_conservation_balance=True,
        )
        self.assertIn("DIMENSION_BALANCE", selected)
        self.assertIn("POTENTIAL_FORCE_CONSISTENCY", selected)
        self.assertIn("INDEPENDENT_INTEGRATOR_OR_ANALYTIC_ORACLE", selected)
        minimal = select_applicable_invariants(has_equations=True)
        self.assertEqual(minimal, ("DIMENSION_BALANCE",))


if __name__ == "__main__":
    unittest.main()
