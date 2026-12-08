"""Synthetic contract fixtures; never a real user/ChatGPT model acceptance."""
import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from cumcm_lab.innovation_structure.modeling_handoff import (
    STAGES, HandoffBlocked, execute_handoff, load_handoff, validate_handoff, require_handoff)
from cumcm_lab.runtime.resources import bundle_resource


def fixture(root):
    data=root/'input.csv';data.write_text('amount\n2\n4\n',encoding='utf-8')
    def envelope(value,origin='USER_CHATGPT_FORMALIZATION'):
        return {'value':value,'provenance':{'origin':origin,'source':'TEST_FIXTURE:synthetic-not-official-or-real-user'}}
    def rows(items,origin='USER_CHATGPT_FORMALIZATION'):
        return envelope([envelope(x,origin) for x in items],origin)
    p={'schema_version':1,'purpose':'TEST_FIXTURE',
       'problem_identity':envelope({'id':'synthetic','title':'contract test','statement_sha256':'0'*64},'OFFICIAL_PROBLEM'),
       'raw_user_insight':envelope('Synthetic test principle.\nNot a real user submission.\n','USER_ORIGINAL'),
       'objects':rows([{'id':'store','description':'abstract state holder'}]),
       'state_variables':rows([{'name':'x','object_id':'store','unit':'unit','initial':2}]),
       'decision_variables':rows([{'name':'u','object_id':'store','unit':'unit','controllable':True,'values':[0,1]}]),
       'observations':rows([]),
       'exogenous_inputs':rows([{'name':'a','unit':'unit'}]),
       'transition_equations':rows([{'state':'x','expression':'x-u+a'}]),
       'constraints':rows([{'id':'nonnegative','phase':'state','expression':'x>=0'},{'id':'budget','phase':'action','expression':'u<=x'},{'id':'positive','phase':'action','expression':'u>=0'}]),
       'objectives':rows([{'id':'remaining','direction':'min','expression':'x'}]),
       'termination_conditions':envelope({'steps':1}),
       'data_bindings':rows([{'parameter':'a','path':'input.csv','sha256':hashlib.sha256(data.read_bytes()).hexdigest(),'field':'amount','rows':2,'encoding':'utf-8','aggregation':'mean'}],'OFFICIAL_DATA'),
       'baseline_definition':envelope({'model_scope':'SAME_MODEL','action':{'u':0},'objective_ids':['remaining'],'constraint_ids':['nonnegative','budget','positive']}),
       'innovation_claims':rows([]), 'ai_supplements':rows([],'AI_SUPPLEMENT'),
       'uncertainties':rows([]),'open_questions':rows([])}
    p['raw_user_insight']['provenance']['content_sha256']=hashlib.sha256(p['raw_user_insight']['value'].encode()).hexdigest()
    return p


class ModelingHandoffTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.p=fixture(self.root)

    def row(self,key,index=0):return self.p[key]['value'][index]['value']
    def validation(self):return validate_handoff(self.p,project=self.root)
    def blocked(self):self.assertFalse(self.validation()['HANDOFF_READY'])

    def test_blank_template_blocks_without_outputs(self):
        p=load_handoff(bundle_resource('templates','QIMEN_MODELING_HANDOFF.json'))
        self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'])
        with self.assertRaises(HandoffBlocked):execute_handoff(p,project=self.root)
        self.assertFalse((self.root/'modeling-handoff').exists())

    def test_valid_fixture_validation_is_read_only(self):
        before=set(self.root.iterdir());v=self.validation()
        self.assertTrue(v['HANDOFF_READY'],v['errors']);self.assertEqual(before,set(self.root.iterdir()))
        self.assertEqual(v['purpose'],'TEST_FIXTURE')

    def test_each_required_field_and_provenance_is_mandatory(self):
        for key in self.p:
            p=copy.deepcopy(self.p);del p[key]
            self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'],key)
        for key in self.p.keys()-{'schema_version','purpose'}:
            p=copy.deepcopy(self.p);del p[key]['provenance']
            self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'],key)

    def test_item_provenance_cannot_hide_behind_section(self):
        del self.p['state_variables']['value'][0]['provenance'];self.blocked()

    def test_chatgpt_formalization_preserved_not_relabelled_original(self):
        v=self.validation();self.assertTrue(v['HANDOFF_READY'])
        r=execute_handoff(self.p,project=self.root)
        saved=load_handoff(Path(r['run_dir'])/'QIMEN_MODELING_HANDOFF.json')
        self.assertEqual(saved,self.p)
        self.assertEqual(saved['state_variables']['value'][0]['provenance']['origin'],'USER_CHATGPT_FORMALIZATION')

    def test_raw_insight_origin_and_hash_are_enforced(self):
        self.p['raw_user_insight']['provenance']['origin']='AI_SUPPLEMENT';self.blocked()
        self.p['raw_user_insight']['provenance']['origin']='USER_ORIGINAL'
        self.p['raw_user_insight']['value']+='changed';self.blocked()

    def test_wrong_data_and_supplement_origins_rejected(self):
        for key in ('data_bindings','ai_supplements','problem_identity'):
            p=copy.deepcopy(self.p);p[key]['provenance']['origin']='USER_ORIGINAL'
            self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'])

    def test_unknown_origins_future_versions_and_extra_fields_rejected(self):
        for change in ('origin','version','extra'):
            p=copy.deepcopy(self.p)
            if change=='origin':p['state_variables']['provenance']['origin']='HUMAN_SEEDED'
            elif change=='version':p['schema_version']=99
            else:p['automatic_model_guess']=True
            self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'])

    def test_undefined_transition_variable(self):
        self.row('transition_equations')['expression']='x-u+missing';self.blocked()

    def test_missing_and_duplicate_state_transitions(self):
        self.p['transition_equations']['value']*=2;self.blocked()

    def test_uncontrolled_action_and_exogenous_collision(self):
        self.row('decision_variables')['controllable']=False;self.blocked()
        self.row('decision_variables')['controllable']=True
        self.row('exogenous_inputs')['name']='u';self.blocked()

    def test_unbound_exogenous_input_and_ambiguous_value(self):
        self.row('exogenous_inputs')['value']=4;self.blocked()
        del self.row('exogenous_inputs')['value'];self.p['data_bindings']['value']=[];self.blocked()

    def test_state_constraint_cannot_depend_on_unavailable_action(self):
        self.row('constraints')['expression']='u>=0';self.blocked()

    def test_uncheckable_constraint_and_uncalculable_objective(self):
        self.row('constraints')['expression']='mystery(x)';self.blocked()
        self.row('constraints')['expression']='x>=0';self.row('objectives')['expression']='1/0';self.blocked()

    def test_executable_limits_never_silently_change_model(self):
        self.p['termination_conditions']['value']['steps']=2;self.blocked()
        self.p['termination_conditions']['value']['steps']=1
        self.p['objectives']['value'].append(copy.deepcopy(self.p['objectives']['value'][0]));self.blocked()

    def test_illegal_initial_state_and_baseline_block(self):
        self.row('state_variables')['initial']=-1;self.blocked()
        self.row('state_variables')['initial']=2
        self.p['baseline_definition']['value']['action']['u']=99;self.blocked()

    def test_same_objectives_and_constraints_required_for_baseline(self):
        for key in ('objective_ids','constraint_ids'):
            p=copy.deepcopy(self.p);p['baseline_definition']['value'][key]=[]
            self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'])

    def test_unresolved_critical_questions_and_uncertainty_block(self):
        row={'value':{'id':'gap','text':'missing rule','blocking':True,'resolution':None},'provenance':{'origin':'USER_CHATGPT_FORMALIZATION','source':'TEST_FIXTURE'}}
        for field in ('open_questions','uncertainties'):
            p=copy.deepcopy(self.p);p[field]['value']=[row]
            self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'])
        row['value']['blocking']=False;self.p['open_questions']['value']=[row]
        self.assertTrue(self.validation()['HANDOFF_READY']);self.assertTrue(self.validation()['warnings'])

    def test_unused_data_is_not_counted_as_binding(self):
        self.row('transition_equations')['expression']='x-u';self.blocked()

    def test_field_hash_and_numeric_data_verified(self):
        self.row('data_bindings')['field']='unknown';self.blocked()
        self.row('data_bindings')['field']='amount'
        (self.root/'input.csv').write_text('amount\n99\n',encoding='utf-8');self.blocked()

    def test_data_cannot_escape_project(self):
        for path in ('../outside.csv',str(self.root/'input.csv')):
            self.row('data_bindings')['path']=path;self.blocked()

    def test_stored_pass_cannot_authorize_changed_data(self):
        self.assertTrue(self.validation()['HANDOFF_READY'])
        (self.root/'input.csv').write_text('amount\n9\n',encoding='utf-8')
        with self.assertRaises(HandoffBlocked):execute_handoff(self.p,project=self.root)
        self.assertFalse((self.root/'modeling-handoff').exists())

    def test_all_formal_downstream_stages_revalidate(self):
        del self.p['transition_equations']
        for stage in STAGES:
            with self.subTest(stage=stage),self.assertRaises(HandoffBlocked):require_handoff(self.p,project=self.root,stage=stage)

    def test_experiment_and_declared_baseline_use_same_transition_and_data(self):
        r=execute_handoff(self.p,project=self.root)
        self.assertTrue(r['MODEL_EXECUTABLE']);self.assertTrue(r['DATA_CONSUMED_BY_MODEL'])
        self.assertEqual([x['post_state']['x'] for x in r['evaluation']['traces']],[5,4])
        self.assertEqual(r['baseline'],r['evaluation']['traces'][0])
        self.assertFalse(r['QIMEN_READY_FOR_FREEZE']);self.assertFalse(r['QIMEN_DOWNSTREAM_PIPELINE_READY'])
        for stage in ('ablation','Trust','Paper','DOCX','PDF'):self.assertEqual(r['downstream'][stage],'NOT_RUN')
        self.assertEqual((Path(r['run_dir'])/'RAW_USER_INSIGHT.txt').read_bytes(),self.p['raw_user_insight']['value'].encode())

    def test_run_collision_and_path_traversal_do_not_overwrite(self):
        execute_handoff(self.p,project=self.root)
        with self.assertRaises(HandoffBlocked):execute_handoff(self.p,project=self.root)
        with self.assertRaises(HandoffBlocked):execute_handoff(self.p,project=self.root,run_id='../escape')

    def test_duplicate_json_and_nonfinite_numbers_block(self):
        p=self.root/'bad.json'
        for text in ('{"a":1,"a":2}','{"a":NaN}'):
            p.write_text(text)
            with self.assertRaises(ValueError):load_handoff(p)
        self.row('state_variables')['initial']=float('inf');self.blocked()

    def test_baseline_action_must_match_declared_control_schema(self):
        self.p['baseline_definition']['value']['action']={'arrival':0};self.blocked()

    def test_unbound_innovation_claim_cannot_enter(self):
        self.p['innovation_claims']['value']=[{'value':{'id':'c','text':'synthetic','status':'UNTESTED','mechanism_refs':['missing']},'provenance':{'origin':'USER_CHATGPT_FORMALIZATION','source':'TEST_FIXTURE'}}]
        self.blocked()

    def test_cli_validation_blocks_and_never_runs_pipeline(self):
        from cumcm_lab.cli import main
        p=self.root/'handoff.json';p.write_text(json.dumps(self.p),encoding='utf-8')
        argv=['qimen','solve','--project',str(self.root),'--modeling-handoff',str(p),'--handoff-validate-only']
        with patch.object(sys,'argv',argv),patch('builtins.print'):
            self.assertEqual(main(),0)
        self.assertFalse((self.root/'modeling-handoff').exists())
        del self.p['constraints'];p.write_text(json.dumps(self.p),encoding='utf-8')
        with patch.object(sys,'argv',argv),patch('builtins.print'):
            self.assertNotEqual(main(),0)

    def test_cli_rejects_ambiguous_inline_inputs(self):
        from cumcm_lab.cli import main
        p=self.root/'handoff.json';p.write_text(json.dumps(self.p),encoding='utf-8')
        argv=['qimen','solve','--project',str(self.root),'--modeling-handoff',str(p),'--insight-text','different']
        with patch.object(sys,'argv',argv),patch('builtins.print'):self.assertNotEqual(main(),0)
