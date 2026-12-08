"""T2 synthetic/test materials; confirmations simulate author decisions only."""
import copy
import json
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.paper_strategy.abstract_builder import technical_abstract, write_abstracts
from cumcm_lab.paper_strategy.abstract_factsheet import fact_sheet_from_ledger, compose_abstract, check_abstract_against_fact_sheet
from cumcm_lab.paper_agent.official_abstract import write_official_abstract
from tests.test_contribution_synthesis import _claim, _innovation, _confirm, _write_json


def fixture(project, case='A'):
    claims = [
        _claim('Q1-SECONDARY', '预处理缓存占用为 900 MB。', claim_type='numerical_result', number_evidence=[{'source_value':900}]),
        _claim('Q1-WHY', '观测历史影响当前状态，直接拟合无法区分同一观测对应的不同历史。', claim_type='fact'),
        _claim('Q1-WHAT', '以历史累积状态补充当前观测构建预测模型。', claim_type='model_property'),
        _claim('Q1-VALID', '同一时间划分保留历史顺序，使基线与状态模型使用相同训练样本。', claim_type='fact'),
        _claim('Q1-LIMIT', '结论仅适用于本次固定时间划分；高噪声组中状态模型误差为 6.2 m，高于基线的 5.1 m。', claim_type='limitation', number_evidence=[{'source_value':6.2},{'source_value':5.1}]),
        _claim('Q1-MAIN', '在低噪声测试组的 40 个样本上，基线位置误差为 4.56789 m，状态模型为 2.34567 m，后者低于前者。', claim_type='comparison', number_evidence=[{'source_value':40},{'source_value':4.56789,'display_precision':3},{'source_value':2.34567,'display_precision':3}]),
    ]
    claims[-2]['applies_to_claim_ids']=['Q1-MAIN']
    claims[-1]['required_claim_ids']=['Q1-LIMIT']
    if case=='B':
        claims[1]['claim_text']='历史预测与资源配置是独立目标，各自需要独立验证。'
    if case=='C':
        claims[-1]['claim_text']='在固定负荷的 40 个样本上，候选方案耗时为 2.34567 s，基线为 4.56789 s，候选方案耗时较低。'
        claims[-2]['claim_text']='负荷超过测试范围时，候选方案出现不可行解；本结论仅限固定负荷。'
    for c in claims: c['question_id']='Q1'
    ledger={'claims':claims}
    innovation=_innovation('PRIMARY','Q1-MAIN','accuracy')
    innovation['evidence_links']=[{'claim_id':'Q1-'+name,'roles':[role]} for name,role in [('WHY','WHY'),('WHAT','WHAT'),('VALID','WHY_VALID'),('MAIN','SO_WHAT')]]
    _write_json(project/'human/innovations/Q1.yaml',{'innovations':[innovation]})
    q2=_claim('Q2-ANSWER', '在独立资源约束下，可行配置使用 8 台设备。',claim_type='numerical_result',number_evidence=[{'source_value':8}]); q2['question_id']='Q2'
    _write_json(project/'paper/strategy/Q2-claim-ledger.json',{'claims':[q2]})
    synthesis=_confirm(project,ledger,primary=['PRIMARY'])
    question={'source_experiment':'EXP-Q1','selected_model':'历史状态模型','problem':'具有历史依赖的预测与独立资源配置','pain_point':claims[1]['claim_text']}
    return question,ledger,synthesis


class AbstractGenerationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.project=Path(self.temp.name); self.question,self.ledger,self.synthesis=fixture(self.project)

    def sheet(self,ledger=None,synthesis=None):
        return fact_sheet_from_ledger(problem=self.question['problem'],ledger=ledger or self.ledger,question=self.question,question_id='Q1',contribution_synthesis=synthesis or self.synthesis)

    def check(self,text,sheet=None):
        return check_abstract_against_fact_sheet(text,sheet or self.sheet(),ledger=self.ledger,question=self.question,question_id='Q1',contribution_synthesis=self.synthesis)

    def test_priority_omission_full_records_and_stability(self):
        sheet=self.sheet(); text=compose_abstract(sheet)
        self.assertNotIn('900 MB',text); self.assertIn('900 MB',json.dumps(sheet['complete_facts'],ensure_ascii=False))
        for cid in ('Q1-WHY','Q1-WHAT','Q1-VALID','Q1-MAIN','Q1-LIMIT'):
            self.assertIn(cid,sheet['selection']['selected_claim_ids'])
        self.assertIn('Q1-SECONDARY',sheet['selection']['omitted'])
        self.assertIn('4.56789 m',text); self.assertIn('高噪声组',text)
        changed=copy.deepcopy(self.ledger); changed['claims'].reverse(); changed['claims'].append(dict(_claim('Q1-UNRELATED','日志计数为 999999。',claim_type='numerical_result'),question_id='Q1'))
        self.assertEqual(text,compose_abstract(self.sheet(changed)))
        actual=technical_abstract('Q1',self.question,self.ledger,allow_legacy_unbound=True,contribution_synthesis=self.synthesis)
        self.assertNotIn('900 MB',actual); self.assertIn('4.56789 m',actual)

    def test_complete_comparison_not_first_number(self):
        text=compose_abstract(self.sheet())
        for fragment in ('40 个样本','基线位置误差为 4.56789 m','状态模型为 2.34567 m','后者低于前者','低噪声测试组'):
            self.assertIn(fragment,text)
        self.assertTrue(self.check(text)['passed'])

    def test_relation_corruption_is_localized(self):
        sheet=self.sheet(); text=compose_abstract(sheet)
        for before,after in [('基线位置误差','状态模型位置误差'),('位置误差','能耗'),('4.56789 m','4.56789 s'),('后者低于前者','后者高于前者'),('在低噪声测试组的 ','在'),('2.34567 m','4.56789 m')]:
            with self.subTest(after=after):
                report=self.check(text.replace(before,after))
                self.assertFalse(report['passed']); self.assertTrue(any(x['code']=='FACT_RELATION_MISMATCH' and x['fact_id']=='Q1-MAIN' and x.get('location') for x in report['issues']),report)

    def test_background_numbers_do_not_replace_statement(self):
        sheet=self.sheet(); text=compose_abstract(sheet); claim=self.ledger['claims'][-1]['claim_text']
        report=self.check(text.replace(claim,'背景编号 40、4.56789、2.34567。'))
        self.assertTrue(any(x['code']=='FACT_RELATION_MISMATCH' and x['fact_id']=='Q1-MAIN' for x in report['issues']))

    def test_appended_unsupported_assertion_rejected(self):
        report=self.check(compose_abstract(self.sheet())+'状态模型在所有场景中均优于基线。')
        self.assertFalse(report['passed']); self.assertTrue(any(x['code']=='UNSUPPORTED_SENTENCE' and x.get('location') for x in report['issues']))

    def test_legal_edits_and_declared_rounding(self):
        text=compose_abstract(self.sheet()); clauses=[x for x in text.split('。') if x]
        for candidate in ('。'.join(reversed(clauses))+'。',text.replace('，',', ').replace('；',';'),text.replace('4.56789','4.568').replace('2.34567','2.346'),text.replace('为 4.56789','为4.56789')):
            self.assertTrue(self.check(candidate)['passed'],self.check(candidate))
        self.assertFalse(self.check(text.replace('4.56789','4.569'))['passed'])

    def test_ledger_cannot_authorize_forged_sheet(self):
        sheet=self.sheet(); sheet['complete_facts'][-1]['claim_text']='伪造的比较。'
        import hashlib
        sheet['source_fingerprint']=hashlib.sha256(json.dumps(sheet,sort_keys=True).encode()).hexdigest()
        report=self.check(compose_abstract(sheet),sheet)
        self.assertTrue(any(x['code']=='FACT_SHEET_SOURCE_MISMATCH' for x in report['issues']))
        with self.assertRaisesRegex(ValueError,'FACT_SHEET_SOURCE_MISMATCH'):
            technical_abstract('Q1',self.question,self.ledger,allow_legacy_unbound=True,contribution_synthesis=self.synthesis,fact_sheet=sheet)

    def test_stale_unrun_and_judgment_cannot_be_main(self):
        for field,value in [('binding_status','STALE'),('verification_status','author_judgment'),('status','NOT_RUN'),('question_id','Q2'),('source_experiment','WRONG')]:
            changed=copy.deepcopy(self.ledger); changed['claims'][-1][field]=value
            text=compose_abstract(self.sheet(changed))
            self.assertNotIn(self.ledger['claims'][-1]['claim_text'],text)
            self.assertNotEqual('PASS',self.sheet(changed)['selection']['quality']['status'])

    def test_independent_questions_and_missing_confirmation(self):
        sheet=self.sheet(); self.assertNotIn('Q2-ANSWER',sheet['selection']['selected_claim_ids'])
        pending=copy.deepcopy(self.synthesis); pending['contribution_confirmation']['status']='REQUIRED'
        sheet=self.sheet(synthesis=pending); text=compose_abstract(sheet)
        self.assertNotEqual('PASS',sheet['selection']['quality']['status']); self.assertNotIn('确认创新',text)
        self.assertNotIn('因此',text)

    def test_selected_boundary_cannot_be_omitted(self):
        text=compose_abstract(self.sheet()); limit=self.ledger['claims'][-2]['claim_text']
        report=self.check(text.replace(limit,''))
        self.assertTrue(any(x['code']=='FACT_RELATION_MISMATCH' and x['fact_id']=='Q1-LIMIT' for x in report['issues']))

    def test_real_write_and_fresh_review(self):
        write_abstracts(self.project,'Q1',self.question,self.ledger,contribution_synthesis=self.synthesis)
        base=self.project/'paper/generated'; before=(base/'abstract-technical.md').read_text(encoding='utf-8')
        sheet=json.loads((base/'abstract-fact-sheet.json').read_text(encoding='utf-8'))
        review=json.loads((base/'abstract-review.json').read_text(encoding='utf-8'))
        self.assertIn('Q1-MAIN',sheet['selection']['selected_claim_ids']); self.assertTrue(review['passed'])
        self.ledger['claims'][0]['claim_text']='预处理缓存占用为 901 MB。'
        write_abstracts(self.project,'Q1',self.question,self.ledger,contribution_synthesis=self.synthesis)
        self.assertEqual(before,(base/'abstract-technical.md').read_text(encoding='utf-8'))
        current=json.loads((base/'abstract-review.json').read_text(encoding='utf-8'))
        self.assertNotEqual(review['source_fingerprint'],current['source_fingerprint'])

    def test_official_original_is_not_confirmation(self):
        result=write_official_abstract(self.project,insight={'raw_user_insight':'使用历史状态'},numbers={'q1_cases':20,'q3_seed0_pooled_sec_per_source':2.34567})
        self.assertFalse(result['sheet']['innovation_confirmed']); self.assertNotIn('确认创新',result['text'])
        self.assertNotEqual('PASS',result['report']['ABSTRACT_INFORMATION_DENSITY'])



class AdditionalBoundaryTests(unittest.TestCase):
    setUp = AbstractGenerationTests.setUp
    sheet = AbstractGenerationTests.sheet
    check = AbstractGenerationTests.check
    # These cases were added after the initial RED. They are supplementary
    # coverage, not claimed as pre-implementation natural failures.
    def test_missing_required_boundary_withholds_main_answer(self):
        changed=copy.deepcopy(self.ledger); changed['claims'][-2]['binding_status']='STALE'
        sheet=self.sheet(changed)
        self.assertNotIn('Q1-MAIN',sheet['selection']['selected_claim_ids'])
        self.assertIn('REQUIRED_EVIDENCE_UNAVAILABLE:Q1-LIMIT',sheet['selection']['missing_evidence'])

    def test_decimal_point_is_not_punctuation(self):
        text=compose_abstract(self.sheet())
        self.assertFalse(self.check(text.replace('4.56789','45.6789'))['passed'])
        self.assertTrue(self.check(text.replace('为 4.56789','是 4.56789'))['passed'])

    def test_forged_selection_and_cross_source_are_rejected(self):
        sheet=self.sheet(); sheet['selection']['selected_claim_ids']=['Q1-SECONDARY']
        report=self.check(compose_abstract(sheet),sheet)
        self.assertTrue(any(i['code']=='SELECTION_SOURCE_MISMATCH' and i['fact_id']=='selection' for i in report['issues']))
        sheet=self.sheet(); sheet['complete_facts'][-1]['source_experiment']='EXP-OTHER'
        report=self.check(compose_abstract(sheet),sheet)
        self.assertTrue(any(i['code']=='FACT_SHEET_SOURCE_MISMATCH' for i in report['issues']))

    def test_selected_result_change_updates_real_product_and_receipt(self):
        write_abstracts(self.project,'Q1',self.question,self.ledger,contribution_synthesis=self.synthesis)
        base=self.project/'paper/generated'; old=(base/'abstract-technical.md').read_text(encoding='utf-8'); receipt=json.loads((base/'abstract-review.json').read_text(encoding='utf-8'))
        self.ledger['claims'][-1]['claim_text']=self.ledger['claims'][-1]['claim_text'].replace('2.34567','2.12345')
        self.ledger['claims'][-1]['number_evidence'][-1]['source_value']=2.12345
        # New simulated author confirmation binds the changed source; no stale
        # decision is reused as approval.
        self.synthesis=_confirm(self.project,self.ledger,primary=['PRIMARY'])
        write_abstracts(self.project,'Q1',self.question,self.ledger,contribution_synthesis=self.synthesis)
        new=(base/'abstract-technical.md').read_text(encoding='utf-8'); current=json.loads((base/'abstract-review.json').read_text(encoding='utf-8'))
        self.assertNotEqual(old,new);self.assertIn('2.12345',new); self.assertNotIn('2.34567',new)
        self.assertNotEqual(receipt['source_fingerprint'],current['source_fingerprint']); self.assertNotEqual(receipt['text_fingerprint'],current['text_fingerprint'])
        self.assertTrue(current['passed'],current)

    def test_global_selection_is_distinct_from_single_question(self):
        q2=_claim('Q2-ANSWER','在独立容量约束下，配置使用 8 台设备。',claim_type='numerical_result',number_evidence=[{'source_value':8}]);q2['question_id']='Q2'
        _write_json(self.project/'paper/strategy/Q2-claim-ledger.json',{'claims':[q2]})
        inv=_innovation('OTHER','Q2-ANSWER','constraint_satisfaction');inv['question_id']='Q2'
        _write_json(self.project/'human/innovations/Q2.yaml',{'innovations':[inv]})
        synthesis=_confirm(self.project,self.ledger,primary=['OTHER'],secondary=['PRIMARY'])
        combined={'claims':self.ledger['claims']+[q2]}
        sheet=fact_sheet_from_ledger(problem='独立问题',ledger=combined,question=self.question,contribution_synthesis=synthesis)
        text=compose_abstract(sheet)
        self.assertLess(text.index('8 台设备'),text.index('4.56789 m')); self.assertNotIn('因此',text)
        self.assertEqual(sheet['selection']['question_ids'],['Q2','Q1'])
        single=technical_abstract('Q1',self.question,combined,allow_legacy_unbound=True,contribution_synthesis=synthesis)
        self.assertNotIn('8 台设备',single)

    def test_generic_entry_omits_support_without_changing_body_provenance(self):
        from tests.test_paper_fidelity_closeout import fixture as trace_fixture
        from tests.test_paper_fidelity import confirm_and_check
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform, _eq_registry
        pack,_=trace_fixture();support=copy.deepcopy(pack['idea_argument_trace'][0])
        support.update(claim_id='C2',paper_sentence_or_claim_id='C2',adoption_status='ADOPTED_SUPPORTING',claim='辅助核对的两项加权结果为3')
        pack['idea_argument_trace'].insert(0,support);confirm_and_check(pack,'C2')
        def render():
            return build_generic_longform(insight={'raw_user_insight':pack['user_insight']},formal={},numbers={},equations=_eq_registry(pack),pack=pack)
        sections=render(); self.assertNotIn(support['claim'],sections['abstract']);self.assertIn(support['claim'],sections['analysis'])
        selection=json.loads(sections['_abstract_selection']);self.assertIn('C2',selection['omitted']);self.assertEqual(selection['selected_claim_ids'],['C1'])
        pack['idea_argument_trace'].reverse();self.assertEqual(sections['abstract'],render()['abstract'])
        original_rows=[row for row in json.loads(sections['_content_provenance']) if row['source']=='USER_ORIGINAL']
        self.assertEqual([pack['user_insight']],[row['text'] for row in original_rows])
        self.assertTrue(sections['original_insight'].startswith(pack['user_insight']))

    def test_changed_author_record_cannot_be_reauthorized_by_local_hash(self):
        sheet=self.sheet(); text=compose_abstract(sheet)
        path=self.project/'human/contribution-confirmation.json'
        confirmation=json.loads(path.read_text(encoding='utf-8'));confirmation['confirmed']=False
        path.write_text(json.dumps(confirmation),encoding='utf-8')
        changed=copy.deepcopy(self.synthesis)
        import hashlib
        changed['abstract_confirmation_source']['file_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
        result=self.sheet(synthesis=changed)
        self.assertNotIn('Q1-MAIN',result['selection']['selected_claim_ids'])
        self.assertIn('AUTHOR_CONFIRMATION_SOURCE_STALE',result['selection']['missing_evidence'])
        self.assertFalse(self.check(text,sheet)['passed'])


class IndependentReviewRegressionTests(unittest.TestCase):
    setUp = AbstractGenerationTests.setUp
    sheet = AbstractGenerationTests.sheet

    def test_numeric_separators_preserve_tokens_and_relations(self):
        from cumcm_lab.paper_strategy.abstract_factsheet import build_abstract_fact_sheet
        for original, corrupted in [('测点编号为 1，2。','测点编号为 12。'), ('比例为 1:2。','比例为 12。'), ('比例为 1:2。','比例为 1，2。'), ('编号为 1，2。','编号为 1 2。')]:
            with self.subTest(original=original, corrupted=corrupted):
                sheet=build_abstract_fact_sheet(problem='',core_methods='',questions={'N':{'result':original,'statement':original}},key_innovations=[],key_metrics={},validated_strengths=[],limitations=[],forbidden_claims=[])
                report=check_abstract_against_fact_sheet(corrupted,sheet)
                self.assertFalse(report['passed'])
                self.assertTrue(any(i['code']=='FACT_RELATION_MISMATCH' and i['fact_id']=='N' and i['location'] for i in report['issues']))
                self.assertTrue(check_abstract_against_fact_sheet(original.replace('，',', ').replace(':','：'),sheet)['passed'])

    def test_transitive_missing_evidence_blocks_all_dependents(self):
        from cumcm_lab.paper_strategy.abstract_factsheet import select_abstract_material
        for status in ('missing','STALE','NOT_RUN'):
            with self.subTest(status=status):
                a=dict(_claim('Q1-A','答案为 8。',claim_type='numerical_result'),required_claim_ids=['Q1-B'])
                b=dict(_claim('Q1-B','仅在前提成立时。',claim_type='limitation'),required_claim_ids=['Q1-C'],applies_to_claim_ids=['Q1-A'])
                c=dict(_claim('Q1-C','必要前提。',claim_type='model_property'))
                facts=[a,b]
                if status!='missing':
                    c['binding_status' if status=='STALE' else 'status']=status;facts.append(c)
                selection=select_abstract_material(facts,question_id='Q1')
                self.assertNotIn('Q1-A',selection['selected_claim_ids'])
                self.assertNotIn('Q1-B',selection['selected_claim_ids'])
                self.assertIn('REQUIRED_EVIDENCE_UNAVAILABLE:Q1-C',selection['missing_evidence'])
                self.assertIn('KEY_ANSWER_MISSING',selection['missing_evidence'])

    def test_blocked_boundary_is_not_reinserted(self):
        from cumcm_lab.paper_strategy.abstract_factsheet import select_abstract_material
        facts=[_claim('Q1-A','答案。',claim_type='fact'),dict(_claim('Q1-B','必要边界。',claim_type='limitation'),required_claim_ids=['Q1-C'],applies_to_claim_ids=['Q1-A'])]
        result=select_abstract_material(facts,question_id='Q1')
        self.assertNotIn('Q1-B',result['selected_claim_ids'])
        self.assertNotIn('Q1-A',result['selected_claim_ids'])

    def test_actual_polish_rejection_retains_report_and_blocks_final(self):
        result=write_official_abstract(self.project,insight={'raw_user_insight':'效果良好'},numbers={'q3_seed0_pooled_sec_per_source':2.34567})
        report=result['report'];self.assertFalse(report['passed'])
        self.assertEqual('FACT_SHEET_POLISH_BLOCKED',result['source'])
        self.assertTrue(any(i['code']=='FACT_RELATION_MISMATCH' and i['fact_id']=='problem' and i['location'] for i in report['fact_check']['issues']))
        self.assertIn('realizations',report['fact_check'])
        final=(self.project/'paper/abstract-final.md').read_text(encoding='utf-8')
        self.assertIn('正式摘要未生成',final)
        self.assertNotEqual((self.project/'paper/abstract-draft.md').read_text(encoding='utf-8'),final)
        self.assertFalse(json.loads((self.project/'ABSTRACT_CONSISTENCY.json').read_text(encoding='utf-8'))['passed'])

    def test_global_primary_order_precedes_same_question_secondary(self):
        primary=_innovation('PRIMARY','Q1-MAIN','accuracy')
        self.ledger['claims'][0]['claim_text']='在内存约束下，可行缓存占用为 900 MB。'
        secondary=_innovation('SECONDARY','Q1-SECONDARY','constraint_satisfaction')
        _write_json(self.project/'human/innovations/Q1.yaml',{'innovations':[primary,secondary]})
        other=_innovation('OTHER','Q2-ANSWER','constraint_satisfaction');other['question_id']='Q2'
        _write_json(self.project/'human/innovations/Q2.yaml',{'innovations':[other]})
        synthesis=_confirm(self.project,self.ledger,primary=['PRIMARY','OTHER'],secondary=['SECONDARY'])
        q2=json.loads((self.project/'paper/strategy/Q2-claim-ledger.json').read_text(encoding='utf-8'))['claims']
        combined={'claims':self.ledger['claims']+q2}
        sheet=fact_sheet_from_ledger(problem='独立目标',ledger=combined,contribution_synthesis=synthesis)
        text=compose_abstract(sheet)
        self.assertLess(text.index('4.56789'),text.index('8 台设备'))
        self.assertLess(text.index('8 台设备'),text.index('900 MB'))
        local=fact_sheet_from_ledger(problem='独立目标',ledger=combined,question_id='Q1',contribution_synthesis=synthesis)
        local_text=compose_abstract(local)
        self.assertNotIn('8 台设备',local_text);self.assertLess(local_text.index('4.56789'),local_text.index('900 MB'))

    def test_refined_text_cannot_drop_required_boundary(self):
        text=compose_abstract(self.sheet()).replace(self.ledger['claims'][-2]['claim_text'],'')
        with self.assertRaisesRegex(ValueError,'ABSTRACT_REFINED_REJECTED.*FACT_RELATION_MISMATCH'):
            write_abstracts(self.project,'Q1',self.question,self.ledger,author_conclusion='候选解释',refined_text=text,contribution_synthesis=self.synthesis)
        report=json.loads((self.project/'paper/generated/abstract-refined-review.json').read_text(encoding='utf-8'))
        self.assertFalse(report['passed'])
        self.assertTrue(any(i['fact_id']=='Q1-LIMIT' for i in report['issues']))
        self.assertFalse((self.project/'paper/generated/abstract-refined.md').exists())


class AbstractConsumptionTests(unittest.TestCase):
    def test_generic_assembly_rejects_changed_text_and_stale_sources(self):
        from tests.test_paper_fidelity_closeout import fixture as trace_fixture
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform, _eq_registry
        from cumcm_lab.paper_agent.longform import assemble_longform
        pack,_=trace_fixture()
        sections=build_generic_longform(insight={'raw_user_insight':pack['user_insight']},formal={},numbers={},equations=_eq_registry(pack),pack=pack)
        self.assertTrue(json.loads(sections['_abstract_review'])['passed'])
        self.assertIn(sections['abstract'],assemble_longform(sections,figures=[],pack=pack))
        changed=dict(sections,abstract=sections['abstract']+'所有负荷下均最优。')
        with self.assertRaisesRegex(ValueError,'ABSTRACT_REVIEW_STALE_TEXT'):
            assemble_longform(changed,figures=[],pack=pack)
        changed_pack=copy.deepcopy(pack);changed_pack['title']='更改后的目标'
        with self.assertRaisesRegex(ValueError,'ABSTRACT_SELECTION_STALE_SOURCE'):
            assemble_longform(sections,figures=[],pack=changed_pack)
        rejected=copy.deepcopy(sections);review=json.loads(rejected['_abstract_review']);review['passed']=False;rejected['_abstract_review']=json.dumps(review)
        with self.assertRaisesRegex(ValueError,'ABSTRACT_REVIEW_REJECTED'):
            assemble_longform(rejected,figures=[],pack=pack)
if __name__=='__main__': unittest.main()
