"""Scientific argument/fidelity regressions through the actual longform entry."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from cumcm_lab.paper_agent.longform import build_longform, assemble_longform
from cumcm_lab.paper_agent.longform_generic import _eq_registry
from cumcm_lab.paper_agent.fidelity import argument_report, run_independent_check, check_status, ContentLedger
from cumcm_lab.reviewer_trust import ReviewerTrustUnit, EvidenceLevel, audit_unit
from cumcm_lab.paper_strategy.reviewer import write_review_outputs, score_quality

CASES = [
    ("ranking", "比较等权排序和加权排序。", ["等权排序", "加权排序"], ["几何", "导通", "库存", "Monte Carlo", "SEARCH BANK"]),
    ("inventory", "根据库存和需求安排补货以降低成本。", ["库存", "需求", "补货", "成本"], ["几何", "导通", "排序", "Monte Carlo", "SEARCH BANK"]),
    ("coverage", "比较几何覆盖范围。", ["几何", "覆盖"], ["库存", "补货", "加权排序", "导通", "SEARCH BANK"]),
    ("prediction", "用回归模型预测未来销量。", ["回归", "预测", "销量"], ["几何", "导通", "补货", "SEARCH BANK"]),
    ("network", "根据网络路径安排任务调度。", ["网络路径", "调度"], ["库存", "几何", "导通", "回归", "SEARCH BANK"]),
]

def build(case=CASES[0], **extra):
    name, idea, objects, _ = case
    pack = {"problem_type": name, "title": name, "user_insight": idea,
            "problem_facts": {"objects": objects}, **extra}
    sections = build_longform(insight={"raw_user_insight": idea}, formal={}, numbers=pack.get("numbers", {}), equations=_eq_registry(pack), pack=pack)
    return pack, sections

def weighted(values, weights):
    return sum(v*w for v, w in zip(values, weights))

def hand_two(values, weights):
    assert len(values) == len(weights) == 2
    return values[0]*weights[0] + values[1]*weights[1]

def wrong(values, weights):
    return 0

def disguised(values, weights):
    return weighted(values, weights)


def confirm_and_check(pack, cid="C1"):
    """Explicit synthetic author input and a newly EXECUTED bound fixture check.

    Never call this helper after a mutation under test: stale receipts must fail.
    """
    from cumcm_lab.paper_agent.fidelity import digest
    from cumcm_lab.paper_agent.evidence_freshness import claim_context, fingerprint
    trace = next(t for t in pack['idea_argument_trace'] if t['claim_id'] == cid)
    trace.setdefault('adoption_status', 'ADOPTED_CORE')
    trace.setdefault('reason', 'synthetic author chose bounded example')
    trace.setdefault('paper_usage', trace['paper_section'])
    trace.setdefault('evidence_status', 'FINITE_CHECK')
    subject = {k: trace.get(k) for k in ('claim_id','claim','formalization','failure_or_limit','adoption_status')}
    trace['author_confirmation'] = dict(source='USER_ORIGINAL', response='TEST FIXTURE: adopt this bounded claim', confirmed=True, subject_sha256=digest(subject), context_sha256=fingerprint(claim_context(pack,cid)))
    check = run_independent_check(claim_id=cid, kind='HAND_CALC_SMALL_CASE', production=weighted, verifier=hand_two,
        inputs={'values':[2,4], 'weights':[.5,.5]}, scientific_context=claim_context(pack,cid))
    pack['scientific_checks'] = [c for c in pack.get('scientific_checks',[]) if c.get('claim_id') != cid] + [check]
    return pack

class FidelityTests(unittest.TestCase):
    def test_five_real_entry_points_and_source_units(self):
        for case in CASES:
            with self.subTest(case=case[0]):
                pack, sections = build(case)
                paper = assemble_longform(sections, figures=[], pack=pack)
                for word in case[3]:
                    self.assertNotIn(word, paper)
                self.assertIn(case[1], sections["original_insight"])
                self.assertNotIn("附录 用户原始思想", paper)
                self.assertNotIn("用户问", paper)
                rows = json.loads(sections['_content_provenance'])
                self.assertTrue(rows)
                for row in rows:
                    self.assertIn(row['text'], sections[row['section']])
                    self.assertTrue(row['source_sha256'])
                    if row['source'] == 'USER_ORIGINAL':
                        self.assertTrue(row['EXACT_USER_QUOTE'])
                        self.assertEqual(row['text'], case[1])
    def test_empty_missing_result_uses_weak_language(self):
        p,s = build(formalization={'structural_claim':'证明该方法有效，显著提升，明显优于'})
        paper = assemble_longform(s, figures=[], pack=p)
        self.assertIn('待检验命题', paper)
        self.assertIn('显著提升', paper)  # proposed text retained, never an achieved result
        self.assertIn('提出',paper)
        self.assertFalse(argument_report(p,original=p['user_insight'],sections=s)['PAPER_READY'])
    def test_invented_user_statement_refused(self):
        with self.assertRaisesRegex(ValueError,'UNSOURCED_USER_ATTRIBUTION'):
            build(formalization={'mathematical_translation':'用户提出虚构的观点'})
    def test_source_value_mismatch(self):
        with self.assertRaisesRegex(ValueError,'SOURCE_VALUE_MISMATCH'):
            ContentLedger({'x':'a'},'a').add('model','b','USER_ORIGINAL','x','b')
    def test_ai_never_promoted_to_user(self):
        p,s=build(formalization={'mathematical_translation':'构造模型'})
        row=next(r for r in json.loads(s['_content_provenance']) if r['section']=='model')
        self.assertEqual(row['source'],'AI_FORMALIZATION')
        self.assertFalse(row['EXACT_USER_QUOTE'])
    def test_same_function_not_independent(self):
        c=run_independent_check(claim_id='C1',kind='HAND_CALC_SMALL_CASE',production=weighted,verifier=weighted,inputs={'values':[2,4],'weights':[.5,.5]})
        self.assertEqual(c['status'],'NOT_EVALUATED')
    def test_wrapper_not_independent(self):
        c=run_independent_check(claim_id='C1',kind='HAND_CALC_SMALL_CASE',production=weighted,verifier=disguised,inputs={'values':[2,4],'weights':[.5,.5]})
        self.assertEqual(c['status'],'NOT_EVALUATED')
    def test_independent_hand_calculation_and_failed_check(self):
        for fn,status in [(hand_two,'VERIFIED'),(wrong,'FAILED')]:
            c=run_independent_check(claim_id='C1',kind='HAND_CALC_SMALL_CASE',production=weighted,verifier=fn,inputs={'values':[2,4],'weights':[.5,.5]})
            self.assertEqual(c['status'],status)
            self.assertEqual(check_status(c),status)
    def test_forged_verified_label_not_accepted(self):
        self.assertEqual(check_status({'status':'VERIFIED','independent':True}),'NOT_EVALUATED')
    def test_failed_and_unevaluated_trust(self):
        for status,code in [('FAILED','SCIENTIFIC_CHECK_FAILED'),('NOT_EVALUATED','SCIENTIFIC_CHECK_REQUIRED')]:
            unit=ReviewerTrustUnit('证明有效',('一个计算结果',),EvidenceLevel.A_EXACT,scientific_verification=status)
            self.assertIn(code,[x.code for x in audit_unit(unit)])
    def test_formula_requires_experiment_and_claim_binding(self):
        p,s=build(equations=[{'id':'E1','latex':'x=1','symbols':['G']}])
        r=argument_report(p,original=p['user_insight'],sections=s)
        self.assertEqual(r['FORMULA_IMPLEMENTATION_TRACE'][0]['status'],'PARTIAL')
        self.assertFalse(r['ARGUMENT_READY'])
    def test_missing_core_evidence_and_fabricated_quote(self):
        p,s=build(idea_argument_trace=[{'idea_id':'I1','source':'USER_ORIGINAL','original_text':'不存在的原话'}])
        r=argument_report(p,original=p['user_insight'],sections=s,engineering_ready=True)
        self.assertFalse(r['PAPER_READY'])
        self.assertTrue(any(f['code']=='FABRICATED_USER_ATTRIBUTION' for f in r['findings']))
    def test_decorative_figure_not_main(self):
        p,s=build();r=argument_report(p,original=p['user_insight'],sections=s,figures=[{'id':'pretty'}])
        self.assertEqual(r['figure_alignment'][0]['placement'],'DECORATIVE / OPTIONAL')
    def test_real_build_writes_sidecars(self):
        p,s=build()
        with tempfile.TemporaryDirectory() as d:
            build_longform(insight={'raw_user_insight':p['user_insight']},formal={},numbers={},equations=_eq_registry(p),pack=p,run_dir=Path(d))
            self.assertTrue((Path(d)/'paper/IDEA_ARGUMENT_TRACE.json').is_file())
            r=json.loads((Path(d)/'paper/paper-fidelity.json').read_text(encoding='utf-8'))
            self.assertFalse(r['PAPER_READY'])
    def test_review_preserves_content_sidecars_and_records_fresh_result(self):
        from cumcm_lab.paper_agent.io import write_json
        from cumcm_lab.paper_agent.review import review_paper
        pack, _ = build()
        insight = {"raw_user_insight": pack["user_insight"]}
        equations = _eq_registry(pack)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            write_json(root / "inputs/project-pack.json", pack)
            sections = build_longform(insight=insight, formal={}, numbers={},
                equations=equations, pack=pack, run_dir=root)
            markdown = assemble_longform(sections, figures=[], pack=pack)
            write_json(root / "paper/sections.json", sections)
            (root / "paper/candidate.md").write_text(markdown, encoding="utf-8")
            paths = [root / "paper" / (name + ".json") for name in
                     ("paper-fidelity", "IDEA_ARGUMENT_TRACE", "FORMULA_IMPLEMENTATION_TRACE")]
            before = {path: path.read_bytes() for path in paths}
            self.assertFalse(json.loads(before[paths[0]])["ENGINEERING_READY"])
            report = review_paper(root, markdown=markdown, sections=sections,
                numbers={}, insight=insight, equations=equations.to_dict())
            self.assertEqual(before, {path: path.read_bytes() for path in paths})
            stored = json.loads((root / "reviews/review.json").read_text(encoding="utf-8"))
            self.assertEqual(stored["scientific_review"], report["scientific_review"])
            self.assertTrue(report["scientific_review"]["ENGINEERING_READY"])
            self.assertFalse(report["passed"])

    def test_complete_bounded_contribution_passes_and_mutation_fails(self):
        check=run_independent_check(claim_id='C1',kind='HAND_CALC_SMALL_CASE',production=weighted,verifier=hand_two,inputs={'values':[2,4],'weights':[.5,.5]})
        trace={'idea_id':'I1','source':'USER_ORIGINAL','original_text':CASES[0][1],
               'formalization':'两项加权和','model_component_changed':'权重',
               'claim':'该两项算例结果为3','mechanism':'用权重计算得分',
               'required_evidence':['EXP1'],'experiment_id':'EXP1','ablation_id':None,
               'result':3,'failure_or_limit':'仅限该两项算例','paper_section':'analysis',
               'paper_sentence_or_claim_id':'C1','claim_id':'C1'}
        p,s=build(formalization={'structural_claim':trace['claim']},
                  idea_argument_trace=[trace],scientific_checks=[check],
                  experiment_records=[{'experiment_id':'EXP1','result':3}])
        confirm_and_check(p)
        s=build_longform(insight={'raw_user_insight':p['user_insight']},formal={},numbers={},equations=_eq_registry(p),pack=p)
        r=argument_report(p,original=p['user_insight'],sections=s,engineering_ready=True)
        self.assertTrue(r['PAPER_READY'],r['findings'])
        image = Path(tempfile.gettempdir()) / "synthetic-test" / "mean.png"
        figure = {"id": "fig_mean", "path": str(image), "caption": "该两项算例结果为3",
                  "supports_claim": "C1", "supports_idea": "I1", "why_needed": "显示登记算例",
                  "data_source": "EXP1", "paper_section": "analysis"}
        markdown = assemble_longform(s, figures=[figure], pack=p)
        self.assertIn(f"![fig_mean]({image.as_posix()})", markdown)
        self.assertNotIn(str(image), markdown)
        altered=copy.deepcopy(p);altered['experiment_records'][0]['result']=4
        self.assertFalse(argument_report(altered,original=p['user_insight'],sections=s,engineering_ready=True)['PAPER_READY'])
        altered=copy.deepcopy(p);altered['formalization']['structural_claim']='被替换'
        r=argument_report(altered,original=p['user_insight'],sections=s)
        self.assertIn('SOURCE_BINDING_MISMATCH',[f['code'] for f in r['findings']])
    def test_new_paper_argument_gate_prevents_submission_label(self):
        from cumcm_lab.paper_agent.pipeline import classify_paper_level
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/'paper').mkdir();(root/'reviews').mkdir()
            (root/'paper/candidate.md').write_text('x'*25000)
            (root/'paper/paper-fidelity.json').write_text('{"ARGUMENT_READY":false}')
            (root/'reviews/review.json').write_text('{"math_ok":true,"numeric_ok":true,"evidence_ok":true}')
            (root/'paper/render-report.json').write_text('{"formal_typesetting":{"status":"SUCCESS"}}')
            self.assertEqual(classify_paper_level(root,'COMPLETED',{'delivery.staging':'approved'}),'DRAFT_READY')
    def test_formalization_cannot_claim_user_original(self):
        with self.assertRaisesRegex(ValueError,'FORMALIZATION_MUST_NOT_BECOME_USER_ORIGINAL'):
            build(formalization={'provenance':'USER_ORIGINAL','mathematical_translation':'new text'})

    def test_readiness_human_label(self):
        source=Path(__file__).resolve().parents[1]/'src/cumcm_lab/paper_strategy/reviewer.py'
        text=source.read_text(encoding='utf-8')
        self.assertIn('\u8bba\u6587\u5b8c\u5907\u5ea6\u68c0\u67e5 / Paper Readiness / Completeness',text)
        self.assertNotIn('# \u8bba\u6587\u8d28\u91cf\u8bc4\u5206',text)

    def test_not_run_none_result_does_not_bind_as_empirical_evidence(self):
        from cumcm_lab.paper_agent.fidelity import summarize_claim_tiers
        from cumcm_lab.paper_strategy.abstract_factsheet import select_trace_abstract
        trace={'idea_id':'I1','source':'USER_ORIGINAL','original_text':CASES[0][1],
               'formalization':'\u4e24\u9879\u52a0\u6743\u548c','model_component_changed':'\u6743\u91cd',
               'claim':'\u8be5\u4e24\u9879\u7b97\u4f8b\u5f85\u8fd0\u884c','mechanism':'\u7528\u6743\u91cd\u8ba1\u7b97\u5f97\u5206',
               'required_evidence':['EXP1'],'experiment_id':'EXP1','ablation_id':None,
               'result':None,'failure_or_limit':'\u4ec5\u9650\u8be5\u4e24\u9879\u7b97\u4f8b','paper_section':'results',
               'paper_sentence_or_claim_id':'C1','claim_id':'C1','adoption_status':'ADOPTED_CORE'}
        p,s=build(formalization={'structural_claim':trace['claim']},
                  idea_argument_trace=[trace],scientific_checks=[],
                  experiment_records=[{'experiment_id':'EXP1','status':'NOT_RUN','result':None}])
        r=argument_report(p,original=p['user_insight'],sections=s)
        incomplete=[f for f in r['findings'] if f['code']=='ARGUMENT_TRACE_INCOMPLETE']
        self.assertTrue(any('experiment_result_binding' in f.get('detail','') for f in incomplete))
        tiers=summarize_claim_tiers(p)
        self.assertIn('experiment_result_unbound',tiers['tier_3_downgraded_or_rejected'][0]['reasons'])
        sel=select_trace_abstract(p)
        self.assertEqual(sel['selected_claim_ids'],[])

    def test_equations_registry_and_refresh_pack_receipts_support_common_latex(self):
        from cumcm_lab.paper_agent.equations import registry_from_pack
        from cumcm_lab.paper_agent.fidelity import refresh_pack_receipts
        pack={
            'symbols':[{'symbol':'x','meaning':'state'},{'symbol':'i','meaning':'index'},{'symbol':'N','meaning':'count'}],
            'equations':[{'id':'eq:sum','latex':r'\[ \sum_{i=1}^{N} \left[ \exp(-x_i) \right] \le \infty \]','symbols':['x','i','N']}],
            'idea_argument_trace':[],
            'experiment_records':[],
        }
        reg=registry_from_pack(pack)
        self.assertEqual(reg.to_dict()['missing'],[])
        self.assertEqual([item['id'] for item in reg.to_dict()['equations']],['eq:sum'])
        refresh_pack_receipts(pack)
        syms={s['symbol'] for s in pack['symbols']}
        self.assertNotIn('ft',syms)
        self.assertNotIn('sum',syms)

    def test_not_run_experiment_blocks_claim_verification_and_tampered_check_refresh(self):
        from cumcm_lab.paper_agent.evidence_freshness import claim_verification_status
        from cumcm_lab.paper_agent.fidelity import refresh_pack_receipts, summarize_claim_tiers
        from cumcm_lab.paper_agent.section_contracts import build_question_spine
        ck = run_independent_check(claim_id='C1', kind='HAND_CALC_SMALL_CASE', production=weighted, verifier=hand_two, inputs={'values':[2,4],'weights':[.5,.5]})
        pack = {
            'user_insight': CASES[0][1],
            'experiment_records': [{'experiment_id': 'EXP1', 'claim_id': 'C1', 'result': 3, 'status': 'NOT_RUN'}],
            'idea_argument_trace': [{
                'idea_id': 'I1', 'claim_id': 'C1', 'adoption_status': 'ADOPTED_SUPPORTING',
                'claim': '结果为3', 'formalization': '两项加权和', 'failure_or_limit': '仅限该算例',
                'experiment_id': 'EXP1', 'result': 3, 'status': 'NOT_RUN',
            }],
            'scientific_checks': [ck],
        }
        refresh_pack_receipts(pack, author_response='作者确认')
        self.assertEqual(claim_verification_status(pack, 'C1'), 'NOT_EVALUATED')
        tiers = summarize_claim_tiers(pack)
        self.assertEqual(len(tiers['tier_1_headline']), 0)
        self.assertEqual(len(tiers['tier_2_bounded_body']), 0)
        spine = build_question_spine(pack)
        self.assertEqual(len(spine[0]['verified_claims']), 0)

        # Tampering with production_output breaks receipt_sha256; refresh_pack_receipts must not re-sign it
        ck_tampered = copy.deepcopy(ck)
        ck_tampered['production_output'] = 999.0
        ck_tampered['verification_output'] = 999.0
        pack_tampered = copy.deepcopy(pack)
        pack_tampered['scientific_checks'] = [ck_tampered]
        self.assertEqual(check_status(pack_tampered['scientific_checks'][0]), 'FAILED')
        refresh_pack_receipts(pack_tampered)
        self.assertEqual(check_status(pack_tampered['scientific_checks'][0]), 'FAILED')

    def test_refresh_pack_receipts_never_auto_confirms_or_resigns_tampered_claim(self):
        from cumcm_lab.paper_agent.evidence_freshness import adoption_confirmed
        from cumcm_lab.paper_agent.fidelity import refresh_pack_receipts
        p, _ = build(idea_argument_trace=[{
            'idea_id': 'I1', 'claim_id': 'C1', 'adoption_status': 'ADOPTED_CORE',
            'claim': '原命题', 'formalization': 'f(x)', 'failure_or_limit': '边界条件',
        }])
        p['idea_argument_trace'][0]['author_confirmation'] = {
            'source': 'AI_DRAFT',
            'confirmed': False,
            'response': '未确认草稿',
        }
        refresh_pack_receipts(p, author_response=None)
        self.assertFalse(p['idea_argument_trace'][0]['author_confirmation']['confirmed'])
        self.assertEqual(p['idea_argument_trace'][0]['author_confirmation']['source'], 'AI_DRAFT')
        self.assertFalse(adoption_confirmed(p['idea_argument_trace'][0], pack=p))

        refresh_pack_receipts(p, author_response='作者确认原命题')
        self.assertTrue(adoption_confirmed(p['idea_argument_trace'][0], pack=p))
        p['idea_argument_trace'][0]['claim'] = '未经作者再次确认的篡改命题'
        refresh_pack_receipts(p, author_response=None)
        self.assertFalse(adoption_confirmed(p['idea_argument_trace'][0], pack=p))

if __name__ == '__main__': unittest.main()
