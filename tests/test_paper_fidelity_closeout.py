"""Adoption and read-only clearance audit regressions."""
import copy, unittest, json
from cumcm_lab.paper_agent.section_contracts import plan_sections
from cumcm_lab.paper_agent.fidelity import argument_report,digest,run_independent_check
from cumcm_lab.paper_agent.safe_clear_audit import check_saved_polygon
from tests.test_paper_fidelity import build,weighted,hand_two,confirm_and_check

def fixture():
 c='该两项算例结果为3'
 t=dict(idea_id='A1',source='AI_SUPPLEMENT',original_text='设计加权模型',adoption_status='ADOPTED_CORE',reason='独立算例',paper_usage='analysis',evidence_status='VERIFIED',formalization='两项加权和',model_component_changed='权重',claim=c,mechanism='按权重相加',required_evidence=['EXP1'],experiment_id='EXP1',result=3,failure_or_limit='只限该算例',paper_section='analysis',paper_sentence_or_claim_id='C1',claim_id='C1')
 ck=run_independent_check(claim_id='C1',kind='HAND_CALC_SMALL_CASE',production=weighted,verifier=hand_two,inputs={'values':[2,4],'weights':[.5,.5]})
 p,s=build(formalization={'structural_claim':c},idea_argument_trace=[t],scientific_checks=[ck],experiment_records=[{'experiment_id':'EXP1','result':3}]);confirm_and_check(p)
 from cumcm_lab.paper_agent.longform import build_longform
 from cumcm_lab.paper_agent.longform_generic import _eq_registry
 return p,build_longform(insight={'raw_user_insight':p['user_insight']},formal={},numbers={},equations=_eq_registry(p),pack=p)
def report(p,s):return argument_report(p,original=p['user_insight'],sections=s,engineering_ready=True)
def unused(p,status):return dict(idea_id='U1',source='USER_ORIGINAL',original_text=p['user_insight'],adoption_status=status,reason='未启用',paper_usage='LEDGER_ONLY',evidence_status='NOT_EVALUATED')

class AdoptionTests(unittest.TestCase):
 def test_unused_not_blocking(self):
  for status in ['NOT_ADOPTED','NOT_EVALUATED']:
   p,s=fixture();p['user_idea_ledger']=[unused(p,status)];r=report(p,s)
   self.assertTrue(r['PAPER_READY'],r['findings']);self.assertEqual(r['INDEPENDENT_SCIENTIFIC_CHECKS'],'PASS')
 def test_unused_in_abstract_blocks(self):
  p,s=fixture();p['user_idea_ledger']=[unused(p,'NOT_ADOPTED')];s['abstract']+=p['user_insight']
  self.assertFalse(report(p,s)['PAPER_READY'])
 def test_supporting_partial_no_ablation_required(self):
  p,s=fixture();c=copy.deepcopy(p['scientific_checks'][0]);c.update(claim_id='CS',status='PARTIAL');c['receipt_sha256']=digest({k:v for k,v in c.items() if k!='receipt_sha256'});p['scientific_checks'].append(c)
  p['idea_argument_trace'].append(dict(idea_id='S1',source='AI_FORMALIZATION',adoption_status='ADOPTED_SUPPORTING',reason='结构支撑',paper_usage='derivation',evidence_status='PARTIAL',formalization='条件关系',model_component_changed='停止判据',claim='仅在包含前提下成立',mechanism='集合包含',required_evidence=['EXP1'],result=3,failure_or_limit='边界未完全认证',paper_section='derivation',paper_sentence_or_claim_id='CS',claim_id='CS',claim_strength='CONDITIONAL'))
  confirm_and_check(p,'CS');p['scientific_checks'][-1]['status']='PARTIAL';p['scientific_checks'][-1]['receipt_sha256']=digest({k:v for k,v in p['scientific_checks'][-1].items() if k!='receipt_sha256'})
  s['derivation']='仅在包含前提下成立';s['limitations']+='边界未完全认证';s['_section_contract']=json.dumps(plan_sections(p));self.assertTrue(report(p,s)['ARGUMENT_READY'],report(p,s)['findings'])
  p['idea_argument_trace'][-1]['claim_strength']='STRONG';self.assertFalse(report(p,s)['ARGUMENT_READY'])
 def test_critical_failed_cannot_hide(self):
  p,s=fixture();p['scientific_checks'].append(dict(claim_id='unused',status='FAILED',critical=True))
  self.assertFalse(report(p,s)['ARGUMENT_READY']);self.assertEqual(report(p,s)['INDEPENDENT_SCIENTIFIC_CHECKS'],'FAIL')
 def test_rejected_failed_experiment_preserved(self):
  p,s=fixture();p['experiment_records'].append(dict(experiment_id='REJECT',result='worse'))
  p['idea_argument_trace'].append(dict(idea_id='R1',source='AI_SUPPLEMENT',original_text='失败设想',adoption_status='TESTED_REJECTED',reason='成本更高',paper_usage='FAILURE_ANALYSIS_ONLY',evidence_status='FAILED',experiment_id='REJECT',result='worse',claim_id='CR'))
  p['scientific_checks'].append(dict(claim_id='CR',status='FAILED'));s['_section_contract']=json.dumps(plan_sections(p));self.assertTrue(report(p,s)['ARGUMENT_READY'])
  s['advantages']='CR 是主要贡献';self.assertFalse(report(p,s)['ARGUMENT_READY'])
 def test_cannot_drop_raw_original(self):
  p,s=fixture();u=unused(p,'NOT_ADOPTED');u['original_text']='原话已被替换';p['user_idea_ledger']=[u];self.assertFalse(report(p,s)['ARGUMENT_READY'])
 def test_core_requires_evidence_and_unique_location(self):
  p,s=fixture();p['experiment_records']=[];self.assertFalse(report(p,s)['ARGUMENT_READY'])
  p,s=fixture();s['analysis']+=p['idea_argument_trace'][0]['claim'];self.assertFalse(report(p,s)['ARGUMENT_READY'])
 def test_no_mutation(self):
  p,s=fixture();p['user_idea_ledger']=[unused(p,'NOT_ADOPTED')];saved=copy.deepcopy(p);report(p,s);self.assertEqual(p,saved)

class ClearanceTests(unittest.TestCase):
 def audit(self,poly,q=(0,0),g=(0,0)):return check_saved_polygon(polygon=poly,clear_point=list(q),truth=list(g))
 def test_hull_order_does_not_matter(self):self.assertEqual(self.audit([[-1,-1],[1,1],[1,-1],[-1,1]])['status'],'VERIFIED')
 def test_truth_outside_fails(self):self.assertEqual(self.audit([[-1,-1],[1,-1],[1,1],[-1,1]],g=(2,0))['checks']['A_truth_in_outer_envelope'],'FAILED')
 def test_far_vertex_fails(self):self.assertEqual(self.audit([[-1,-1],[21,0],[-1,1]])['checks']['B_all_envelope_points_within_20'],'FAILED')
 def test_actual_source_distance_fails(self):self.assertEqual(self.audit([[29,-1],[31,-1],[31,1],[29,1]],g=(30,0))['checks']['C_actual_source_within_20'],'FAILED')
 def test_roundoff_not_promoted(self):self.assertEqual(self.audit([[-1,-1],['20.00000000000001',0],[-1,1]])['status'],'NOT_CHECKABLE')
 def test_bad_data_not_checkable(self):
  for p in [[],[[0,0],[1,1]],[[0,0],[1,1],[2,2]],[[0,0],[1,0],[0,'NaN']]]:self.assertEqual(self.audit(p)['status'],'NOT_CHECKABLE')
if __name__=='__main__':unittest.main()
