"""Bounded generic closure tests; no fixture counts as real-task acceptance."""
import copy
import hashlib
from pathlib import Path
import tempfile
import unittest
from cumcm_lab.innovation_structure.derivation import (
    HumanSeed,DerivationLoop,dimensions,close_capacity,contradictions,
    conservative_flow_closure,observation_allocation,parameter_route)
from cumcm_lab.innovation_structure.dynamic_execution import evaluate_dynamic,scalar
from cumcm_lab.innovation_structure.seed_modeling import derive_from_seed

def storage_fixture():
    return {'schema_version':2,'horizon':3,'dt':1,'initial':{'stock':2,'served':0},
        'parameters':{'capacity':2},'exogenous':{'supply':[1,0,0]},
        'action_bounds':{'fraction':[0,1]},'delays':{'delivery':{'kernel':[[1,1.]],'prehistory':[0.], 'source':'release'}},
        'algebra':{'release':'min(stock + supply, capacity * fraction * dt)'},
        'transition':{'stock':'max(0, stock + supply - release)','served':'served + delivery'},
        'state_constraints':['stock >= 0','served >= 0'],'action_constraints':['fraction >= 0','fraction <= 1'],
        'stage_objective':'stock * dt','terminal_objective':'stock * 2 + served * 0',
        'terminal_accounted':['stock','served'],'terminal_delays_accounted':['delivery'],
        'terminal_delay_cost':{'delivery':2},'termination':'stock + served < 0'}

class SeedDerivationTests(unittest.TestCase):
    def setUp(self):
        self.units={'q':{'amount':1},'e':{'amount':1},'z':{'amount':1},'c':{'amount':1,'time':-1},'g':{},'dt':{'time':1},'tail':{'time':1}}
    def test_missing_delta_t_fixed_and_idempotent(self):
        fixed,changed=close_capacity('c*g',self.units,{'amount':1},'dt')
        self.assertTrue(changed);self.assertEqual(dimensions(fixed,self.units),{'amount':1})
        self.assertEqual(close_capacity(fixed,self.units,{'amount':1},'dt'),(fixed,False))
    def test_incompatible_units_not_repaired_by_guess(self):
        with self.assertRaises(ValueError):close_capacity('q+dt',self.units,{'amount':1},'dt')
    def test_generic_balance_and_nonduplicated_propagation(self):
        r=conservative_flow_closure(stock='q',external_sources=[{'physical_id':'boundary','symbol':'e'}],internal_delays=[{'physical_id':'upstream','symbol':'z'}],sinks=[],capacity='c*g',units=self.units,dt='dt',terminal_time='tail')
        self.assertEqual(r['arrival'],'e + z');self.assertTrue(r['capacity_repaired'])
        values={'q':4,'e':1,'z':2,'c':2,'g':.5,'dt':2,'tail':3}
        self.assertEqual(scalar(r['transition'],values),5)
    def test_duplicate_internal_and_source_sink_detected(self):
        for kinds in [('internal','external_source'),('external_source','external_sink')]:
            self.assertIn('DUPLICATE_PHYSICAL_FLOW',contradictions({'flows':[{'physical_id':'same','kind':k} for k in kinds]}))
    def test_observation_state_and_control_conflation(self):
        r=contradictions({'roles':{'state':['x'],'observation':['x'],'control':['a'],'exogenous':['a'],'hidden':['h'],'truth':['h']}})
        self.assertEqual(len(r),3)
    def test_hidden_partition_not_ground_truth(self):
        r=observation_allocation('y',['l','s','r'],{k:{'amount':1} for k in ['y','l','s','r']})
        self.assertFalse(r['identifiable_from_total_alone']);self.assertTrue(r['unresolved_dependencies'])
    def test_incomplete_transition_and_initial_terminal(self):
        r=contradictions({'states':['q']})
        self.assertEqual(set(r),{'INCOMPLETE_TRANSITION','MISSING_INITIAL_STATE','MISSING_TERMINAL_ACCOUNTING'})
    def test_index_mismatch(self):
        self.assertIn('INCOMPATIBLE_INDEX_SETS',contradictions({'index_sets':[['a'],['b']]}))
    def test_parameters_route_without_human_question(self):
        self.assertFalse(parameter_route()['HUMAN_REQUIRED'])
        self.assertEqual(parameter_route(sensitivity=[1,2])['origin'],'AI_FORMALIZATION')
        self.assertEqual(parameter_route(literature={'doi':'example'},sensitivity=[1,2])['origin'],'LITERATURE_SUPPORTED')
    def test_seed_bytes_and_hash(self):
        raw=b'Unchanged\r\n';s=HumanSeed.receive(raw,'USER_TRANSFERRED_PRINCIPLE')
        self.assertEqual(s.raw,raw)
        with self.assertRaises(ValueError):HumanSeed.receive(raw,'AI_FORMALIZATION')
        with self.assertRaises(ValueError):HumanSeed.receive(raw,'USER_ORIGINAL','0'*64)
    def test_dag_invalidation_is_downstream_only(self):
        loop=DerivationLoop(HumanSeed.receive(b's','USER_ORIGINAL'),{}, {'seed':[],'capacity':[],'departure':['capacity'],'queue':['departure'],'objective':['queue']})
        loop.nodes={k:{} for k in loop.dependencies}
        self.assertEqual(loop.invalidate('capacity'),{'capacity','departure','queue','objective'})
        self.assertIn('seed',loop.nodes)
    def test_dag_cycles_and_missing_dependency(self):
        for dag in [{'a':['a']},{'a':['missing']}]:
            with self.assertRaises(ValueError):DerivationLoop(HumanSeed.receive(b's','USER_ORIGINAL'),{},dag)
    def test_grounding_and_provenance_not_self_asserted(self):
        loop=DerivationLoop(HumanSeed.receive(b's','USER_ORIGINAL'),{'p':'A conserved amount'}, {'state':[]})
        c={'value':'x','provenance':'AI_FORMALIZATION','source':'p','reason':'conservation','dependency':[],
           'units':{'amount':1},'alternative_considered':[],'rejection_reason':'none','confidence':.8,'unresolved_dependencies':[],
           'evidence':[{'source':'p','quote':'conserved amount','source_hash':hashlib.sha256(b'A conserved amount').hexdigest()}],'semantic_signature':'x'}
        bad=copy.deepcopy(c);bad['provenance']='USER_ORIGINAL'
        self.assertIsNone(loop.derive('state',lambda p:[bad],lambda c:[]))
        self.assertIsNotNone(loop.derive('state',lambda p:[c],lambda c:[]))
    def test_real_scientific_checker_can_reject_grounded_quote(self):
        loop=DerivationLoop(HumanSeed.receive(b's','USER_ORIGINAL'),{}, {'state':[]})
        self.assertIsNone(loop.derive('state',lambda p:[],lambda c:[]))
        self.assertFalse(loop.structure_card()['STRUCTURE_READY'])
    def test_ordinary_gap_never_human_required(self):
        loop=DerivationLoop(HumanSeed.receive(b's','USER_ORIGINAL'),{'p':'source'}, {})
        with self.assertRaises(ValueError):loop.human_required('MISSING_EQUATION',['p'])
        with self.assertRaises(ValueError):loop.human_required('CORE_MODEL_CHOICE',['p'],['one'])
        self.assertTrue(loop.human_required('CORE_MODEL_CHOICE',['p'],['precise','sufficient'])['HUMAN_REQUIRED'])
    def test_keywords_cannot_activate_geometry_or_acceptance(self):
        with tempfile.TemporaryDirectory() as td:
            r=derive_from_seed(problem='geometry coverage queue state',seed=b'seed\r\n',origin='USER_ORIGINAL',project=Path(td),run_id='test')
            self.assertFalse(r['STRUCTURE_READY']);self.assertFalse(r['HUMAN_REQUIRED'])
            self.assertEqual((Path(r['run_directory'])/'HUMAN_SEED.bin').read_bytes(),b'seed\r\n')
            with self.assertRaises(FileExistsError):derive_from_seed(problem='x',seed=b's',origin='USER_ORIGINAL',project=Path(td),run_id='test')

class DynamicTests(unittest.TestCase):
    def run_fixture(self,**changes):
        d=storage_fixture();d.update(changes)
        return evaluate_dynamic(d,[{'fraction':.5}]*3)
    def test_storage_vector_delay_and_terminal_accounting(self):
        r=self.run_fixture();self.assertTrue(r['MODEL_EXECUTABLE'],r)
        self.assertEqual(r['final_state'],{'stock':0,'served':2})
        self.assertEqual(r['pending_delays'],{'delivery':1})
        self.assertEqual(r['objective'],7)  # stocks 2+2+1, plus one in transit * 2
        self.assertFalse(r['DATA_CONSUMED_BY_MODEL'])
    def test_continuous_action_outside_bounds(self):
        r=evaluate_dynamic(storage_fixture(),[{'fraction':1.01}]*3)
        self.assertIn('INVALID_CONTINUOUS_ACTION',r['errors'])
    def test_transition_missing(self):
        self.assertFalse(self.run_fixture(transition={'stock':'stock'})['MODEL_EXECUTABLE'])
    def test_missing_terminal_stock_and_pending_mass(self):
        for edit in [{'terminal_accounted':[]},{'terminal_objective':'0'},{'terminal_delays_accounted':[]}]:
            self.assertFalse(self.run_fixture(**edit)['MODEL_EXECUTABLE'])
    def test_delay_history_and_causality(self):
        for spec in [{'kernel':[[0,1]],'prehistory':[0],'source':'release'},{'kernel':[[2,1]],'prehistory':[0],'source':'release'}]:
            self.assertFalse(self.run_fixture(delays={'delivery':spec})['MODEL_EXECUTABLE'])
    def test_unsafe_code_fails_closed(self):
        for expr in ['__import__("os")','stock.__class__','[stock][0]','max(stock, **{})']:
            self.assertFalse(self.run_fixture(stage_objective=expr)['MODEL_EXECUTABLE'])
    def test_nonfinite_and_missing_parameter(self):
        for edit in [{'parameters':{}},{'parameters':{'capacity':float('nan')}},{'dt':0}]:
            self.assertFalse(self.run_fixture(**edit)['MODEL_EXECUTABLE'])
    def test_constraints_checked(self):
        self.assertFalse(self.run_fixture(state_constraints=['stock >= 4'])['MODEL_EXECUTABLE'])
    def test_end_condition(self):
        r=self.run_fixture(termination='served >= 1');self.assertTrue(r['MODEL_EXECUTABLE']);self.assertEqual(r['steps'],2)

if __name__=='__main__':unittest.main()
