"""Grounding, execution and abstention across unfamiliar source vocabularies."""
import copy
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cumcm_lab.innovation_structure.structural_model import (
    extract_domain_structure, build_structural_model, capability_applicability)
from cumcm_lab.innovation_structure.execution import evaluate_model, expression
from cumcm_lab.innovation_structure.geometry import translate_geometry
from cumcm_lab.innovation_structure.coverage import coverage_efficiency
from cumcm_lab.innovation_structure.active import active_sensing
from cumcm_lab.innovation_structure.pipeline import solve_innovation_structure
from cumcm_lab.innovation_structure.backward import backward_goal
from cumcm_lab.contracts.context_state import portable, local_path, refresh, check


def grounded_fixture():
    # Explicitly supplied formalization, never claimed as automatic NLP success.
    problem='entity: reservoir; initial stock=2; controller chooses release in {0,1}; next stock=stock-release+inflow; stock>=0; release>=0; release<=stock; minimize stock.'
    definitions={
        'dynamic_quantities':[{'name':'stock','initial':2}],
        'actions':[{'release':0},{'release':1}],
        'transitions':[{'state':'stock','expression':'stock-release+inflow'}],
        'constraints':[{'phase':'state','expression':'stock>=0'}, {'phase':'action','expression':'release>=0'}, {'phase':'action','expression':'release<=stock'}],
        'objectives':[{'expression':'stock','direction':'min'}]}
    domain={'entities':[{'id':'entity','name':'reservoir','verified':True,'formal_candidate':{'name':'reservoir'}}]}
    for key,values in definitions.items():
        domain[key]=[{'id':key+str(i),'verified':True,'formal_candidate':value} for i,value in enumerate(values)]
    for rows in domain.values():
        for row in rows:row.update(origin='AI_FORMALIZATION',source_span={'start':0,'end':len(problem),'text':problem})
    model=build_structural_model(problem,'Use only decision-critical information.',domain=domain)
    definition={'schema_version':1,**definitions,'parameters':{'inflow':1}}
    return problem, domain, model, definition


class GroundingTests(unittest.TestCase):
    def test_entity_extraction_binds_exact_source_without_fixed_domain(self):
        p='entity: bioreactor; entity: reagent; 每个工作单元的状态随时间变化。'
        d=extract_domain_structure(p)
        self.assertIn('bioreactor',[x['name'] for x in d['entities']])
        for x in d['entities']:
            s=x['source_span'];self.assertEqual(p[s['start']:s['end']],s['text'])

    def test_relation_cue_has_evidence_but_unresolved_endpoints(self):
        d=extract_domain_structure('entity: vessel; reagent flows to vessel;')
        self.assertTrue(d['relations']);self.assertIsNone(d['relations'][0]['subject'])
        self.assertEqual(d['relations'][0]['confidence'],'CANDIDATE_ONLY')

    def test_arrival_and_passive_observation_are_not_control(self):
        d=extract_domain_structure('车辆到达路口，监控设备记录行驶方向，流量变化。')
        self.assertTrue(d['events']);self.assertTrue(d['observations']);self.assertEqual(d['actions'],[])

    def test_unfamiliar_problem_has_no_search_placeholders(self):
        m=build_structural_model('entity: incubator; temperature is observed.','Feasibility first.')
        self.assertEqual(m['transitions'],[]);self.assertEqual(m['actions'],[])
        self.assertNotIn('position',m['state_variables']);self.assertFalse(m['executable'])

    def test_forged_source_blocks_grounding(self):
        p,d,_,_=grounded_fixture();d['transitions'][0]['source_span']['text']='invented'
        m=build_structural_model(p,'same',domain=d)
        self.assertFalse(m['grounding']['STRUCTURAL_MODEL_GROUNDED'])

    def test_missing_constraint_formalization_blocks_grounding(self):
        p,d,_,_=grounded_fixture();d['constraints'][0]['formal_candidate']=None
        self.assertFalse(build_structural_model(p,'same',domain=d)['grounding']['STRUCTURAL_MODEL_GROUNDED'])

    def test_objective_not_default_distance_or_coverage(self):
        d=extract_domain_structure('管理者选择分配策略，使总等待成本最小。')
        self.assertTrue(d['objectives']);self.assertIsNone(d['objectives'][0]['formal_candidate'])
        _,_,m,s=grounded_fixture();s['objectives'][0]['direction']='weighted'
        self.assertFalse(evaluate_model(m,s)['MODEL_EXECUTABLE'])

    def test_geometry_direction_is_not_bearing_measurement(self):
        m=build_structural_model('监控设备记录车辆方向。','先保证可行。')
        g=translate_geometry('监控设备记录车辆方向。','先保证可行。',model=m)
        self.assertEqual(g['status'],'NOT_APPLICABLE');self.assertEqual(g['translations'],[])

    def test_coverage_of_records_is_not_search_coverage(self):
        r=coverage_efficiency('数据覆盖整个月。','优先可行。')
        self.assertEqual(r['status'],'CANDIDATE_ONLY');self.assertEqual(r['metrics'],[])

    def test_passive_observation_is_not_active_sensing(self):
        r=active_sensing('记录观测结果。','优先可行。',{})
        self.assertNotEqual(r['status'],'PASS');self.assertEqual(r['loop'],[])

    def test_position_is_not_path_planning(self):
        m=build_structural_model('设备位置已知。','先保证可行。')
        self.assertEqual(capability_applicability(m)['path']['status'],'NOT_APPLICABLE')

    def test_mechanism_requires_both_semantics_and_downstream_use(self):
        _,_,m,_=grounded_fixture()
        m['domain_structure']['mechanisms']={'scheduling':{'semantics':['controllable_service','resource_conflict'],'downstream_use':['missing']}}
        self.assertEqual(capability_applicability(m)['scheduling']['status'],'CANDIDATE_ONLY')
        m['domain_structure']['mechanisms']['scheduling']['downstream_use']=['actions0']
        self.assertEqual(capability_applicability(m)['scheduling']['status'],'APPLICABLE')

    def test_illegal_initial_state_and_no_legal_action_block(self):
        for change in ('initial','actions'):
            p,d,_,s=grounded_fixture()
            if change=='initial':d['dynamic_quantities'][0]['formal_candidate']['initial']=-1
            else:
                for row in d['actions']:row['formal_candidate']['release']=20
            m=build_structural_model(p,'same',domain=d)
            for k in ('dynamic_quantities','actions'):s[k]=[x['formal_candidate'] for x in d[k]]
            self.assertFalse(evaluate_model(m,s)['MODEL_EXECUTABLE'])

    def test_simultaneous_transition_and_objective_actually_calculated(self):
        _,_,m,s=grounded_fixture();r=evaluate_model(m,s)
        self.assertTrue(r['MODEL_EXECUTABLE'])
        self.assertEqual([x['post_state']['stock'] for x in r['traces']],[3,2])
        self.assertEqual([x['objective'] for x in r['traces']],[3,2])
        m['forced_generic_state']=False
        self.assertNotIn('execution region',backward_goal('reservoir','same principle',m)['sufficient_knowledge'])

    def test_definition_mutation_cannot_escape_grounding(self):
        _,_,m,s=grounded_fixture();s=copy.deepcopy(s);s['transitions'][0]['expression']='999'
        self.assertFalse(evaluate_model(m,s)['MODEL_EXECUTABLE'])

    def test_arbitrary_code_and_nonfinite_are_rejected(self):
        for e in ('__import__("os")','a.__class__','[1][0]','2**10000','1e309'):
            with self.subTest(e=e),self.assertRaises((ValueError,SyntaxError)):expression(e,{})

    def test_data_read_is_not_model_consumption(self):
        _,_,m,s=grounded_fixture()
        r=evaluate_model(m,s,bindings=[{'parameter':'irrelevant','path':'does-not-exist'}])
        self.assertTrue(r['MODEL_EXECUTABLE']);self.assertFalse(r['DATA_CONSUMED_BY_MODEL'])

    def test_actual_csv_binding_changes_transition_and_audits_rows(self):
        with tempfile.TemporaryDirectory() as folder:
            f=Path(folder)/'data.csv';f.write_text('amount\n2\n4\n',encoding='utf-8')
            b={'parameter':'inflow','path':str(f),'sha256':hashlib.sha256(f.read_bytes()).hexdigest(),'field':'amount','rows':2,'encoding':'utf-8','aggregation':'mean'}
            _,_,m,s=grounded_fixture();r=evaluate_model(m,s,bindings=[b])
            self.assertTrue(r['DATA_CONSUMED_BY_MODEL']);self.assertEqual(r['baseline']['post_state']['stock'],5)
            self.assertEqual(r['data_consumption'][0]['rows_used'],2)
            f.write_text('amount\n9\n',encoding='utf-8')
            self.assertIn('STALE_DATA_HASH',evaluate_model(m,s,bindings=[b])['blockers'])

    def test_unexecutable_gate_blocks_toy_baseline_and_experiment(self):
        with tempfile.TemporaryDirectory() as folder,patch('cumcm_lab.innovation_structure.pipeline._toy_experiment') as toy:
            r=solve_innovation_structure(project=Path(folder),problem='未知区域覆盖。',insight='可行优先。',insight_origin='USER_TRANSFERRED_PRINCIPLE')
            toy.assert_not_called();self.assertFalse(r['model_executable'])
            self.assertEqual(r['scores']['BASELINE'],'NOT_RUN');self.assertEqual(r['experiment_status'],'NOT_RUN')
            self.assertEqual(r['insight_origin'],'USER_TRANSFERRED_PRINCIPLE')

    def test_explicit_unfamiliar_definition_is_executed_by_native_entry(self):
        p,d,_,s=grounded_fixture()
        with tempfile.TemporaryDirectory() as folder:
            r=solve_innovation_structure(project=Path(folder),problem=p,insight='Use only decision-critical information.',
                insight_origin='USER_TRANSFERRED_PRINCIPLE',domain_structure=d,execution_definition=s)
            self.assertTrue(r['model_executable']);self.assertEqual(r['experiment_status'],'RAN_MINIMAL')
            self.assertEqual(r['insight_validation'],'NOT_EVALUATED')
            # Running a supplied formalization is not autonomous NLP or principle validation.
            self.assertEqual(r['status'],'PARTIAL')

    def test_locked_problem_smoke_has_no_false_certification(self):
        # Structural smoke, not a solution assertion or dedicated runtime adapter.
        p='监控设备记录每个交叉口四个方向的车流数据，并不知道左转、直行还是右转。对所有交叉口的信号灯进行优化配置，使车流平均速度最大。'
        d=extract_domain_structure(p)
        self.assertTrue(d['observations']);self.assertTrue(d['uncertainties']);self.assertTrue(d['actions']);self.assertTrue(d['objectives'])
        self.assertEqual(d['transitions'],[])


class PortableContextTests(unittest.TestCase):
    def test_portable_paths_roundtrip_without_personal_prefix(self):
        root=Path.cwd();home=Path.home()/'private'/'record.json'
        result=portable(root,{'path':str(home),'source':str(root/'src'/'x.py')})
        self.assertNotIn(str(Path.home()),json.dumps(result))
        self.assertEqual(local_path(root,result['path']),home)
        self.assertEqual(local_path(root,result['source']),root/'src'/'x.py')

    def test_portable_snapshot_preserves_stale_detection(self):
        with tempfile.TemporaryDirectory() as folder,patch('cumcm_lab.contracts.context_state.head',return_value='h'):
            root=Path(folder)
            for name,value in [('CANONICAL_MANIFEST.json',{}),('fact.json',{'v':str(Path.home()/'private')}),('matrix.json',{'schema_version':1,'facts':[{'fact_id':'v','canonical_source':{'path':str(root/'fact.json'),'pointer':'/v'}}]})]:
                (root/name).write_text(json.dumps(value),encoding='utf-8')
            refresh(root,matrix_path='matrix.json',latest_audit='fact.json',key_sources=[],frozen_identities=[],frozen_paths=[str(Path.home()/'cache')],next_action='stop')
            self.assertEqual(check(root)['status'],'PASS')
            self.assertNotIn(str(Path.home()),(root/'CONTEXT_INDEX.json').read_text())
            refresh(root,matrix_path='<REPO_ROOT>/matrix.json',latest_audit='<REPO_ROOT>/fact.json',key_sources=['<REPO_ROOT>/fact.json'],frozen_identities=['<REPO_ROOT>/CANONICAL_MANIFEST.json'],frozen_paths=['<USER_HOME>/cache'],next_action='stop')
            self.assertEqual(check(root)['status'],'PASS')
            (root/'fact.json').write_text('{"v":42}')
            self.assertEqual(check(root)['status'],'BLOCK')
