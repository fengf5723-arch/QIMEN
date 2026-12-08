"""Serialization and real callback execution, using a non-domain queue fixture."""
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
import yaml
from cumcm_lab.innovation_structure.modeling_handoff import load_handoff,validate_handoff,execute_handoff,HandoffBlocked,require_handoff
from cumcm_lab.innovation_structure.sequential_handoff import canonical_json,validate_action,measurement_contains,reported_bound

class QueueRuntime:
    def initialize(self,data): self.demand=json.loads(data['demand']);self.i=0;self.observed=0;return {'served':0}
    def next_action(self,state): return {'amount':1} if self.i<len(self.demand) else None
    def observe(self,action): self.observed+=1;return {'demand':self.demand[self.i],'consumed_binding_ids':['demand']}
    def update(self,state,action,observation): self.i+=1;return {'served':state['served']+action['amount']*observation['demand']}
    def cost(self,state,action,observation,next_state): return float(observation['demand'])
    def certificate(self,state,action,observation,next_state):return next_state['served']==state['served']+observation['demand']
    def terminated(self,state):return self.i==len(self.demand)
    def close(self): pass

def fixture(root):
    impl=root/'implementation.txt';impl.write_text('trusted queue callback binding')
    data=root/'data.json';data.write_text('[2, 3, 4]')
    document={'raw_user_insights':[{'text':'Serve one job at a time.','provenance':'USER_ORIGINAL'}],'model':'accumulate observed work without future policy input'}
    bindings=[dict(id=i,path=p.name,sha256=hashlib.sha256(p.read_bytes()).hexdigest(),role=r,provenance='TEST_FIXTURE') for i,p,r in [('code',impl,'implementation'),('demand',data,'data')]]
    process={k:dict(description='queue '+k,binding_ids=['code']) for k in ['state','observation','action','exogenous_input','update','constraints','objective','termination','certificate','data_binding']}
    process.update(max_steps=8,action_constraints=[dict(kind='interval',field='amount',lower=1,upper=1)],measurement_adapters=[])
    return dict(schema_version='2.0',kind='SEQUENTIAL_DECISION_PROCESS',purpose='TEST_FIXTURE',source_document=document,source_document_sha256=hashlib.sha256(canonical_json(document).encode()).hexdigest(),provenance=dict(origin='TEST_FIXTURE',source='synthetic queue',original_sha256='0'*64,normalization_diff='identity'),bindings=bindings,process=process)

class SequentialHandoffTests(unittest.TestCase):
    def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.root=Path(self.tmp.name);self.p=fixture(self.root)
    def tearDown(self):self.tmp.cleanup()
    def test_yaml_json_roundtrip_and_original_preserved(self):
        a=self.root/'a.yaml';b=self.root/'b.json';a.write_text(yaml.safe_dump(self.p,allow_unicode=True),encoding='utf-8');b.write_text(canonical_json(self.p),encoding='utf-8')
        self.assertEqual(load_handoff(a),load_handoff(b));self.assertEqual(load_handoff(a),self.p)
    def test_malformed_duplicate_alias_nonfinite_rejected(self):
        for content in ['a: 1\na: 2','a: [\n','a: &x []\nb: *x','a: .nan','a:\n - X\n rules: []','{1: x}','[1, 2]']:
            with self.subTest(content=content):
                p=self.root/'bad.yaml';p.write_text(content)
                with self.assertRaises(ValueError):load_handoff(p)
    def test_non_b_sequential_execution_consumes_exogenous_data(self):
        original=copy.deepcopy(self.p);r=execute_handoff(self.p,project=self.root,run_id='queue',runtime=QueueRuntime())
        self.assertTrue(r['MODEL_EXECUTABLE']);self.assertTrue(r['DATA_CONSUMED_BY_MODEL']);self.assertEqual(r['steps'],3);self.assertEqual(r['total_cost'],9);self.assertEqual(self.p,original)
        trace=[json.loads(x) for x in (self.root/'modeling-handoff/queue/trace.jsonl').read_text().splitlines()]
        self.assertEqual(trace[-1]['next_state']['served'],9)
    def test_invalid_action_blocked_before_observation(self):
        rt=QueueRuntime();rt.next_action=lambda state:{'amount':2}
        r=execute_handoff(self.p,project=self.root,run_id='invalid',runtime=rt)
        self.assertFalse(r['MODEL_EXECUTABLE']);self.assertEqual(rt.observed,0);self.assertIn('ACTION_INTERVAL',r['error'])
    def test_rejected_certificate_and_false_finish(self):
        for name,method in [('certificate',lambda *args:False),('terminated',lambda *args:False)]:
            rt=QueueRuntime();setattr(rt,name,method)
            self.assertFalse(execute_handoff(self.p,project=self.root,run_id=name,runtime=rt)['MODEL_EXECUTABLE'])
    def test_budget_is_not_termination(self):
        self.p['process']['max_steps']=2
        r=execute_handoff(self.p,project=self.root,run_id='budget',runtime=QueueRuntime());self.assertIn('BUDGET',r['error'])
    def test_hash_future_version_and_traversal_rejected(self):
        for mutate in [lambda p:p.update(schema_version='9.0'),lambda p:p.update(source_document_sha256='1'*64),lambda p:p['bindings'][0].update(path='../escape')]:
            p=copy.deepcopy(self.p);mutate(p);self.assertFalse(validate_handoff(p,project=self.root)['HANDOFF_READY'])
    def test_runtime_missing_cannot_claim_execution(self):
        with self.assertRaises(HandoffBlocked):execute_handoff(self.p,project=self.root)
    def test_cost_and_data_receipt_fail_closed(self):
        for name,fn in [('cost',lambda *a:float('nan')),('observe',lambda *a:{'demand':2,'consumed_binding_ids':['invented']})]:
            rt=QueueRuntime();setattr(rt,name,fn);self.assertFalse(execute_handoff(self.p,project=self.root,run_id=name,runtime=rt)['MODEL_EXECUTABLE'])
    def test_ball_boundary_and_missing_nonfinite(self):
        rule=[dict(kind='ball',field='point',center=[0,0],radius=2)]
        validate_action({'point':[2,0]},rule)
        for action in [{'point':[2.000001,0]},{'point':[float('inf'),0]},{}]:
            with self.assertRaises(ValueError):validate_action(action,rule)
    def test_quantization_wrap_and_physical_separation(self):
        adapter=dict(physical_error=1.,quantization_step=.01,rounding='nearest',period=360.)
        self.assertEqual(reported_bound(1.,.01),1.005);self.assertEqual(adapter['physical_error'],1.)
        self.assertTrue(measurement_contains(.004,359.,adapter));self.assertFalse(measurement_contains(.006,359.,adapter))
        with self.assertRaises(ValueError):reported_bound(1.,-.01)
    def test_structural_pass_does_not_authorize_paper(self):
        with self.assertRaisesRegex(HandoffBlocked,'DOWNSTREAM_EVIDENCE'):
            require_handoff(self.p,project=self.root,stage='Paper')

    def test_execution_record_required_and_tamper_detected(self):
        execute_handoff(self.p,project=self.root,run_id='record',runtime=QueueRuntime())
        record=Path('modeling-handoff/record/RESULT.json')
        report=require_handoff(self.p,project=self.root,stage='Paper',execution_record=record)
        self.assertTrue(report['execution_record_verified']);self.assertFalse(report['publication_approved'])
        trace=self.root/record.parent/'trace.jsonl';rows=[json.loads(x) for x in trace.read_text().splitlines()]
        rows[1]['state']['served']=99
        trace.write_text('\n'.join(json.dumps(x) for x in rows))
        with self.assertRaisesRegex(HandoffBlocked,'DISCONTINUITY'):
            require_handoff(self.p,project=self.root,stage='Paper',execution_record=record)

    def test_json_duplicate_and_nonfinite_rejected(self):
        for raw in ['{"a":1,"a":2}','{"a":NaN}','{"a":Infinity}']:
            p=self.root/'bad.json';p.write_text(raw)
            with self.assertRaises(ValueError):load_handoff(p)

    def test_data_revision_is_detected(self):
        (self.root/'data.json').write_text('[8]');self.assertFalse(validate_handoff(self.p,project=self.root)['HANDOFF_READY'])

if __name__=='__main__':unittest.main()
