from __future__ import annotations

import copy
import unittest

from src.cumcm_lab.reasoning import evaluate_reasoning_contract
from tests.test_modeling_reasoning_failure_driven import (
    _base_contract,
    _optimization_contract,
)


class ModelingReasoningSemanticStateTests(unittest.TestCase):
    def _report(self, contract: dict[str, object]) -> dict[str, object]:
        return evaluate_reasoning_contract(copy.deepcopy(contract))

    def _assert_code(self, contract: dict[str, object], code: str) -> None:
        report = self._report(contract)
        self.assertFalse(report['can_publish'])
        self.assertIn(code, {item['code'] for item in report['findings']})

    def test_random_holdout_is_not_leakage_for_tabular_data(self) -> None:
        contract = _base_contract()
        contract['data_design']['split_strategy'] = 'RANDOM_HOLDOUT'
        self.assertEqual('PASS', self._report(contract)['status'])

    def test_causal_claim_cannot_exceed_associational_identification(self) -> None:
        contract = _base_contract()
        contract['claim_semantics'] = {
            'causality': {
                'claim_status': 'CAUSAL_IDENTIFIED',
                'evidence_status': 'ASSOCIATIONAL',
                'evidence_refs': ['analysis/observational-regression.json'],
            }
        }
        self._assert_code(contract, 'MR_CAUSALITY_OVERCLAIM')

    def test_associational_claim_matches_associational_evidence(self) -> None:
        contract = _base_contract()
        contract['claim_semantics'] = {
            'causality': {
                'claim_status': 'ASSOCIATIONAL',
                'evidence_status': 'ASSOCIATIONAL',
                'evidence_refs': ['analysis/observational-regression.json'],
            }
        }
        self.assertEqual('PASS', self._report(contract)['status'])

    def test_claim_strength_cannot_exceed_evidence_strength(self) -> None:
        contract = _base_contract()
        contract['claim_semantics'] = {
            'strength': {
                'claim_status': 'PROVEN',
                'evidence_status': 'EMPIRICAL',
                'evidence_refs': ['analysis/single-holdout.json'],
            }
        }
        self._assert_code(contract, 'MR_CLAIM_EVIDENCE_STRENGTH_MISMATCH')

    def test_equal_claim_and_evidence_strength_passes(self) -> None:
        contract = _base_contract()
        contract['claim_semantics'] = {
            'strength': {
                'claim_status': 'VALIDATED',
                'evidence_status': 'VALIDATED',
                'evidence_refs': ['analysis/independent-validation.json'],
            }
        }
        self.assertEqual('PASS', self._report(contract)['status'])

    def test_certified_global_requires_all_semantic_evidence(self) -> None:
        contract = _optimization_contract()
        contract['optimization'].update(
            {
                'method_class': 'EXACT',
                'certificate': 'PROVEN_GLOBAL_OPTIMUM',
                'engineering_feasibility': 'VERIFIED',
                'evidence_refs': ['analysis/solver-certificate.json'],
                'scope_certificate': {
                    'claim_state': 'PROVEN_GLOBAL_OPTIMUM',
                    'objective_coverage': 'PASS',
                    'domain_coverage': 'PASS',
                    'strictly_better_region': 'PASS',
                    'independent_feasibility': 'VERIFIED',
                    'solver_certificate': 'PROVEN',
                    'evidence_refs': [
                        'analysis/objective-audit.json',
                        'analysis/domain-coverage.json',
                        'analysis/strictly-better-region.json',
                    ],
                    'evidence_escalation': 'NO_STRONGER_CLAIM_NEEDED',
                },
            }
        )
        self.assertEqual('PASS', self._report(contract)['status'])

    def test_exact_zero_gap_without_scope_certificate_is_blocked(self) -> None:
        contract = _optimization_contract()
        contract['optimization'].update(
            {
                'method_class': 'EXACT',
                'certificate': 'PROVEN_GLOBAL_OPTIMUM',
                'engineering_feasibility': 'VERIFIED',
                'evidence_refs': ['analysis/solver-certificate.json'],
            }
        )
        self._assert_code(contract, 'MR_OPTIMALITY_SCOPE_CERTIFICATE_MISSING')

    def test_experiment_binding_mismatch_blocks(self) -> None:
        contract = _base_contract()
        contract['experiment_binding']['source_experiment'] = 'EXP-OTHER'
        self._assert_code(contract, 'MR_EXPERIMENT_BINDING_MISMATCH')

    def test_imbalance_aware_metric_avoids_false_positive(self) -> None:
        contract = _base_contract()
        contract['problem']['problem_types'] = ['CLASSIFICATION']
        contract['problem']['required_capabilities'] = ['CLASSIFICATION']
        contract['candidate_models'][1]['capabilities'] = ['CLASSIFICATION']
        contract['data_design']['metric'] = {
            'primary': 'PR_AUC',
            'alignment': 'ALIGNED',
            'class_balance': 'IMBALANCED',
            'reported_metrics': ['ACCURACY', 'PR_AUC', 'RECALL'],
            'evidence_refs': ['analysis/metric-audit.json'],
        }
        self.assertEqual('PASS', self._report(contract)['status'])

    def test_unknown_semantic_status_fails_closed_at_schema(self) -> None:
        contract = _base_contract()
        contract['claim_semantics'] = {
            'causality': {
                'claim_status': 'CAUSAL_IDENTIFED',
                'evidence_status': 'ASSOCIATIONAL',
                'evidence_refs': ['analysis/observational-regression.json'],
            }
        }
        self._assert_code(contract, 'MR_CONTRACT_SCHEMA_INVALID')

    def test_unique_physical_source_without_rival_mechanism_evidence_is_blocked(self) -> None:
        contract = _base_contract()
        contract['identifiability'] = {
            'status': 'LOCALLY_IDENTIFIABLE',
            'claim_type': 'UNIQUE_PHYSICAL_SOURCE',
            'unique_parameter_claim': True,
            'evidence_refs': ['analysis/model-fit.json'],
        }
        self._assert_code(contract, 'MR_UNIQUE_SOURCE_EVIDENCE_INSUFFICIENT')

    def test_unique_source_with_full_identification_fragment_passes(self) -> None:
        contract = _base_contract()
        contract['identifiability'] = {
            'status': 'GLOBALLY_IDENTIFIABLE',
            'claim_type': 'UNIQUE_PHYSICAL_SOURCE',
            'unique_parameter_claim': True,
            'evidence_refs': ['analysis/source-identification.json'],
            'identification_assessment': {
                'source_uniqueness': 'UNIQUE_SUPPORTED',
                'alternative_mechanism_equivalence': 'EXCLUDED',
                'structural_identifiability': 'GLOBALLY_IDENTIFIABLE',
                'causal_identifiability': 'ASSOCIATIONAL_ONLY',
                'evidence_refs': ['analysis/rival-mechanism-test.json'],
            },
        }
        self.assertEqual('PASS', self._report(contract)['status'])


if __name__ == '__main__':
    unittest.main()
