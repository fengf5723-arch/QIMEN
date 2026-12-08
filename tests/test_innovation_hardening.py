"""Adversarial checks of the physical model and evidence boundaries."""
import copy
import unittest
from cumcm_lab.innovation_structure.hardening_rgv import Rules, POLICIES, simulate, verify_trace
from cumcm_lab.innovation_structure.hardening_police import compare, independent_coverage_check
from cumcm_lab.innovation_structure.ledger import build_ledger


class RgvHardeningTests(unittest.TestCase):
    def setUp(self):
        self.rules = Rules((0, 20, 33, 46), 560, 400, 378, 28, 31, 25)

    def test_conservation_and_order_all_policies(self):
        for policy in POLICIES:
            for stages, two in [((1, 2, 1, 2), True), ((1,)*8, False), ((1, 2)*4, True)]:
                r = simulate(self.rules, stages, policy=policy, two_stage=two)
                self.assertEqual(verify_trace(r, self.rules)['status'], 'PASS')
                m = r['metrics']
                self.assertLess(m['finished_products'], m['rgv_service_count'])
                self.assertLessEqual(m['finished_products'], m['stage2_completed'] if two else m['stage1_completed'])
                self.assertAlmostEqual(m['idle_time'], m['blocking_time']+m['starvation_time'])

    def test_hand_calculated_single_stage(self):
        rules = Rules((0, 1, 2, 3), 5, 5, 5, 2, 2, 3)
        r = simulate(rules, (1, 1), policy='B0_fixed', horizon=12, two_stage=False)
        # loads at 2,4; first unload at 9; cleaning ends exactly at 12.
        self.assertEqual(r['metrics']['finished_products'], 1)
        self.assertEqual(r['parts'][0]['finished'], 12)
        self.assertEqual(verify_trace(r, rules)['status'], 'PASS')
        short = simulate(rules, (1, 1), policy='B0_fixed', horizon=11, two_stage=False)
        self.assertEqual(short['metrics']['finished_products'], 0)

    def test_hand_calculated_two_stage(self):
        rules = Rules((0, 1, 2, 3), 5, 5, 5, 2, 2, 3)
        r = simulate(rules, (1, 2), policy='B0_fixed', horizon=23)
        # first load 2; stage1 ready7/unload9; stage2 load11/ready16;
        # next stage1 unload16; stage2 unload18; cleaning21.
        self.assertEqual(r['parts'][0]['stage1_unload'], 9)
        self.assertEqual(r['parts'][0]['stage2_load'], 11)
        self.assertEqual(r['parts'][0]['finished'], 21)
        self.assertEqual(verify_trace(r, rules)['status'], 'PASS')

    def test_mutated_trace_rejected(self):
        r = simulate(self.rules, (1, 2, 1, 2), policy='B3_human', horizon=3600)
        broken = copy.deepcopy(r)
        broken['metrics']['finished_products'] += 1
        self.assertEqual(verify_trace(broken, self.rules)['status'], 'FAIL')
        broken = copy.deepcopy(r)
        action = next(a for a in broken['actions'] if a['action'] == 'load_unload' and a['stage'] == 2)
        action['loaded'] = 99999
        self.assertEqual(verify_trace(broken, self.rules)['status'], 'FAIL')
        broken = copy.deepcopy(r)
        next(a for a in broken['actions'] if a['action'] == 'cleaning')['end'] += 1
        self.assertEqual(verify_trace(broken, self.rules)['status'], 'FAIL')
        broken = copy.deepcopy(r)
        broken['parts'][0]['stage1_done'] += 1
        self.assertEqual(verify_trace(broken, self.rules)['status'], 'FAIL')

    def test_no_tools_or_nonfinite_inputs_rejected(self):
        with self.assertRaises(ValueError):
            simulate(self.rules, (1,)*8, policy='B3_human')
        with self.assertRaises(ValueError):
            simulate(self.rules, (1, 2), policy='B3_human', horizon=float('nan'))


class PoliceHardeningTests(unittest.TestCase):
    def test_network_not_euclidean_and_disconnection(self):
        g = {0: {1: 2}, 1: {0: 2, 2: 2}, 2: {1: 2}, 3: {}}
        r = compare(g, [0], radius=3, budget=1)
        self.assertIn(2, r['holes_before'])
        self.assertTrue(independent_coverage_check(g, [0], r))

    def test_reduction_recomputed_after_radius_change(self):
        g = {i: {} for i in range(6)}
        for i in range(5):
            g[i][i+1] = g[i+1][i] = 1
        base = compare(g, [0], radius=3, budget=2)
        stressed = compare(g, [0], radius=.5, budget=2, frozen_candidates=base['critical_candidates'])
        self.assertTrue(independent_coverage_check(g, [0], stressed))
        self.assertLess(stressed['variants']['STALE_REDUCTION']['covered_nodes'], stressed['variants']['REDUCED_CRITICAL_SET_GREEDY']['covered_nodes'])

    def test_untrusted_origin_rejected(self):
        with self.assertRaises(ValueError):
            build_ledger(insight='x', insight_sha256='x', formalization='x', certificates={}, baselines={}, ablation={}, geometry={}, insight_origin='AI_UNKNOWN')
