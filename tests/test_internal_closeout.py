import json
from pathlib import Path
import tempfile
import unittest
from dataclasses import fields
from unittest.mock import patch
from types import SimpleNamespace
from cumcm_lab.agent.context_selection import ContextSelection,Fragment
from cumcm_lab.agent.efficiency import file_hash, CacheBlocked
from cumcm_lab.contracts.context_state import refresh,check,resolve_facts
from cumcm_lab.paper_agent.incremental import memoized_handler,material

class CloseoutTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
    def write(self,name,value):
        p=self.root/name;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(value if isinstance(value,str) else json.dumps(value),encoding='utf-8');return p
    def state(self):
        return dict(CURRENT_GOAL='specific rule',CURRENT_BLOCKER='rule missing',CHANGED_FILES=[],RELEVANT_DOMAIN='model',REQUIRED_EVIDENCE=['result'],FORBIDDEN_AREAS=['frozen'])
    def fragment(self,name,**kw):
        p=self.write(name+'.txt','official rule\n')
        return Fragment(name,p.name,file_hash(p),1,1,name,**kw)
    def test_undeclared_critical_dependency_blocks_even_host_true(self):
        a=self.fragment('result',provides=('result',));b=self.fragment('rule')
        s=ContextSelection(root=self.root,state=self.state(),catalog=[a,b],critical_dependencies={'result':('rule',)})
        s.initial();v=s.verdict(sufficient=True,missing=[],reason='test premature host')
        self.assertFalse(v['SUFFICIENT_CONTEXT']);self.assertIn('UNDECLARED_CRITICAL_DEPENDENCY:rule',v['MISSING_CONTEXT'])
    def test_ambiguous_chinese_never_blind_searches_or_accepts_true(self):
        state={**self.state(),'CURRENT_GOAL':'为什么奇门这块效果不好？','RELEVANT_DOMAIN':'','REQUIRED_EVIDENCE':[]}
        s=ContextSelection(root=self.root,state=state,catalog=[self.fragment('random',active_module=True)])
        self.assertEqual(s.initial()['fragments'],[])
        self.assertFalse(s.verdict(sufficient=True,missing=[],reason='guess')['SUFFICIENT_CONTEXT'])
        self.assertEqual(len(s.pending),4);self.assertEqual(s.expand()['stop_reason'],'CLARIFICATION_REQUIRED')
        self.assertEqual(s.metrics()['FILES_READ'],0)
    def test_superseded_history_blocks_with_or_without_catalog_label(self):
        p=self.write('old.md','> SUPERSEDED by canonical audit\nold 20 -> 2\n')
        old=Fragment('old',p.name,file_hash(p),2,2,'official result',provides=('result',))
        with self.assertRaisesRegex(CacheBlocked,'SUPERSEDED_CONTEXT'):
            ContextSelection(root=self.root,state=self.state(),catalog=[old]).initial()
        labelled=Fragment('old',p.name,file_hash(p),2,2,'official result',provides=('result',),superseded_by='new')
        s=ContextSelection(root=self.root,state=self.state(),catalog=[labelled]);self.assertEqual(s.initial()['fragments'],[])
        self.assertFalse(s.verdict(sufficient=True,missing=[],reason='try')['SUFFICIENT_CONTEXT'])
    def test_task_and_derived_state_cannot_be_mutated_by_public_views(self):
        s=ContextSelection(root=self.root,state=self.state(),catalog=[self.fragment('result',provides=('result',))])
        packet=s.initial();packet['fragments'][0]['provides']=[]
        s.state['REQUIRED_EVIDENCE'].append('fake');s.loaded.clear()
        self.assertEqual(s.gaps(),[])
        with self.assertRaises(AttributeError):s.closed=True
        with self.assertRaises(TypeError):s.catalog['new']=self.fragment('x')
    def fixture_snapshot(self):
        self.write('CANONICAL_MANIFEST.json',{'files':[]});self.write('key.py','code');self.write('audit.json',{'verdict':'PASS'});self.write('freeze.json',{'identity':'frozen'})
        matrix={'schema_version':1,'facts':[{'fact_id':'verdict','canonical_source':{'path':'audit.json','pointer':'/verdict'}}]}
        self.write('matrix.json',matrix)
        return refresh(self.root,matrix_path='matrix.json',latest_audit='audit.json',key_sources=['key.py'],frozen_identities=['freeze.json'],frozen_paths=['protected'],next_action='stop')
    def test_stale_snapshot_all_six_triggers_and_render_drift(self):
        for name,target,value in [('manifest','CANONICAL_MANIFEST.json',{'files':['new']}),('key','key.py','changed'),('audit','audit.json',{'verdict':'FAIL'}),('freeze','freeze.json',{'identity':'new'}),('matrix','matrix.json',{}),('view','CURRENT_STATE.md','wrong')]:
            with self.subTest(name=name),patch('cumcm_lab.contracts.context_state.head',return_value='HEAD1'):
                self.fixture_snapshot();self.assertFalse(check(self.root)['CURRENT_STATE_STALE'])
                self.write(target,value);self.assertTrue(check(self.root)['CURRENT_STATE_STALE'])
        with patch('cumcm_lab.contracts.context_state.head',return_value='HEAD1'):self.fixture_snapshot()
        with patch('cumcm_lab.contracts.context_state.head',return_value='HEAD2'):self.assertIn('HEAD_CHANGED',check(self.root)['reasons'])
    def test_major_verdict_changed_in_independent_canonical_source(self):
        with patch('cumcm_lab.contracts.context_state.head',return_value='h'):
            self.fixture_snapshot();self.write('facts.json',{'v':True});m={'schema_version':1,'facts':[{'fact_id':'v','canonical_source':{'path':'facts.json','pointer':'/v'}}]};self.write('matrix.json',m)
            refresh(self.root,matrix_path='matrix.json',latest_audit='audit.json',key_sources=['key.py'],frozen_identities=['freeze.json'],frozen_paths=[],next_action='stop')
            self.write('facts.json',{'v':False});self.assertIn('MAJOR_VERDICT_OR_AUTHORITY_CHANGED',check(self.root)['reasons'])
    def test_conflicting_authority_and_mirror_are_blocked(self):
        self.write('a.json',{'v':1});self.write('b.json',{'v':2})
        row={'fact_id':'v','canonical_source':{'path':'a.json','pointer':'/v'}}
        with self.assertRaisesRegex(ValueError,'CONFLICTING_SOURCE'):resolve_facts(self.root,{'schema_version':1,'facts':[row,row]})
        row['other_sources']=[{'path':'b.json','pointer':'/v','role':'mirror'}]
        with self.assertRaisesRegex(ValueError,'CONFLICTING_SOURCE'):resolve_facts(self.root,{'schema_version':1,'facts':[row]})
        row['other_sources'][0]['role']='historical_snapshot';self.assertEqual(resolve_facts(self.root,{'schema_version':1,'facts':[row]})['v']['value'],1)
    def test_cache_config_source_and_unchanged_abstract_output(self):
        self.write('paper/candidate.md','candidate');self.write('paper/abstract-final.md','same abstract')
        mat={'insight':{},'numbers':{},'source_inputs':{}}
        calls=[]
        def handler(req):
            calls.append(1);return {'status':'SUCCESS','evidence':[{'path':'paper/candidate.md'}]}
        with patch('cumcm_lab.paper_agent.incremental_cache.material',return_value=mat),patch('cumcm_lab.paper_agent.incremental_cache.source_identity',return_value='code1'):
            fn=memoized_handler('paper.content',handler,mode='FAST_MODE')
            req=SimpleNamespace(inputs={'run_dir':str(self.root),'style':'one'},step_id='paper.content')
            fn(req);fn(req);self.assertEqual(len(calls),1)
            req.inputs['style']='two';fn(req);self.assertEqual(len(calls),2)
        with patch('cumcm_lab.paper_agent.incremental_cache.material',return_value=mat),patch('cumcm_lab.paper_agent.incremental_cache.source_identity',return_value='code2'):
            fn(req);self.assertEqual(len(calls),3)
            self.write('paper/abstract-final.md','corrupted old abstract')
            with self.assertRaisesRegex(CacheBlocked,'STALE_CACHE_OUTPUT'):fn(req)
    def test_direct_review_and_typesetter_key_binds_figure_bytes(self):
        aux={k:{} for k in ('insight','formal','pack','numbers','robustness','literature','generated','equations')};aux['figures']=[]
        with patch('cumcm_lab.paper_agent.material._aux',return_value=aux):
            self.write('figures/figure.svg','old')
            before=material(self.root,'typesetter.render');self.write('figures/figure.svg','changed')
            self.assertNotEqual(before,material(self.root,'typesetter.render'))
    def test_nature_available_is_not_model_usage(self):
        from cumcm_lab.agent.types import InvocationResult
        from cumcm_lab.contracts.capability import ProviderAvailability
        from cumcm_lab.agent.invocation import NatureHandoffInvoker
        available=ProviderAvailability('nature-skills','AVAILABLE')
        self.assertTrue(available.usable)
        result=InvocationResult('id','nature-skills','review.mock-peer-review','SUCCESS')
        self.assertNotIn('input_tokens',{x.name for x in fields(result)})
        self.assertIn('raw_output',NatureHandoffInvoker.__doc__)
        self.assertEqual(result.tool_calls,0)

    def test_cache_schema_revision_cannot_reuse_old_payload(self):
        from cumcm_lab.agent.efficiency import ArtifactCache
        cache=ArtifactCache(self.root/'schema-cache');calls=[]
        def run():
            return cache.call('experiment',{'config':1},version='code',provenance='verified-input',environment={},compute=lambda:calls.append(1) or {'value':3},verify=lambda p:p=={'value':3})
        run();run();self.assertEqual(len(calls),1)
        with patch('cumcm_lab.agent.efficiency.SCHEMA',2):run()
        self.assertEqual(len(calls),2)

if __name__=='__main__':unittest.main()
