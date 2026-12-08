"""Bounded prose, Claim realization and missing-mathematics regressions."""
import copy
import json
import unittest

from cumcm_lab.paper_agent.fidelity import argument_report, digest, run_independent_check
from cumcm_lab.paper_agent.longform import assemble_longform
from cumcm_lab.paper_agent.longform_generic import _eq_registry
from cumcm_lab.paper_agent.section_contracts import plan_sections
from tests.test_paper_fidelity import build
from tests.test_paper_fidelity_closeout import fixture, report
from tests.test_review_improvements import rebuild


def rewrite(pack, sections, old, new, sid="analysis"):
    """A prose editor updates the existing sidecar without changing source facts."""
    sections[sid] = sections[sid].replace(old, new)
    units = json.loads(sections["_content_provenance"])
    for unit in units:
        if unit["section"] == sid:
            unit["text"] = unit["text"].replace(old, new)
            unit["text_sha256"] = digest(unit["text"])
            if unit.get("claim_text") == old:
                unit["claim_text"] = new
    sections["_content_provenance"] = json.dumps(units)


def codes(p, s):
    return {r["code"] for r in report(p, s)["findings"]}


class ClaimRealizationTests(unittest.TestCase):
    def test_faithful_editorial_rewrite_keeps_source_and_passes_real_entry(self):
        p, s = fixture()
        before = json.loads(s["_content_provenance"])
        rewrite(p, s, "该两项算例结果为3", "该两项算例的结果等于3")
        r = report(p, s)
        self.assertTrue(r["ARGUMENT_READY"], r["findings"])
        self.assertEqual([u["source_sha256"] for u in before], [u["source_sha256"] for u in r["content_provenance"]])
        self.assertTrue(any(u.get("claim_id") == "C1" for u in r["content_provenance"]))

    def test_nontrivial_faithful_rewrite_is_review_not_missing_or_pass(self):
        p, s = fixture()
        rewrite(p, s, "该两项算例结果为3", "对这两项输入求加权和，可得3")
        c = codes(p, s)
        self.assertIn("SECTION_SEMANTIC_REVIEW_REQUIRED", c)
        self.assertNotIn("SECTION_OBLIGATION_MISSING", c)
        self.assertFalse(report(p, s)["ARGUMENT_READY"])

    def test_comparator_condition_quantifier_and_strength_changes_block(self):
        cases = [
            ("在给定场景下，A比B成本低3元", "在给定场景下，A比C成本低3元", "SECTION_SYMBOL_UNIT_OR_OBJECT_CHANGED"),
            ("在权重非负时，加权和为3", "加权和为3", "SECTION_SCOPE_OR_QUANTIFIER_REVIEW"),
            ("在有限场景中，A比B成本低3元", "在所有场景中，A比B成本低3元", "SECTION_SCOPE_OR_QUANTIFIER_REVIEW"),
            ("该算例结果为3元", "该算例结果为3米", "SECTION_SEMANTIC_REVIEW_REQUIRED"),
            ("该算例结果为3", "该算例结果为4", "SECTION_NUMBER_CHANGED"),
            ("该算例结果为3", "该变化导致结果为3", "SECTION_CAUSAL_REVIEW"),
            ("该算例结果为3", "该算例显著改善，结果为3", "SECTION_SIGNIFICANCE_REVIEW"),
            ("该算例结果为3", "全局最优结果为3", "SECTION_OPTIMALITY_REVIEW"),
        ]
        for old, new, expected in cases:
            with self.subTest(new=new):
                p, _ = fixture()
                p["idea_argument_trace"][0]["claim"] = old
                p["formalization"]["structural_claim"] = old
                s = rebuild(p)
                rewrite(p, s, old, new)
                self.assertIn(expected, codes(p, s))
                self.assertFalse(report(p, s)["ARGUMENT_READY"])

    def test_unadopted_paraphrase_in_abstract_cannot_bypass_exact_search(self):
        p, _ = fixture()
        p["idea_argument_trace"].append({"idea_id": "U1", "claim_id": "U-C1", "source": "AI_SUPPLEMENT",
            "adoption_status": "NOT_ADOPTED", "claim": "加权排序在所有输入下更好"})
        s = rebuild(p)
        s["abstract"] += "不论输入如何变化，加权排名均胜过等权。"
        self.assertIn("SECTION_UNBOUND_ASSERTION_REVIEW_REQUIRED", codes(p, s))
        self.assertFalse(report(p, s)["ARGUMENT_READY"])

    def test_registered_text_does_not_authorize_an_inverting_prefix(self):
        p, s = fixture()
        s["analysis"] = "以下结论在所有场景都成立：" + s["analysis"]
        self.assertIn("SECTION_UNBOUND_ASSERTION_REVIEW_REQUIRED", codes(p, s))
        self.assertFalse(report(p, s)["ARGUMENT_READY"])

    def test_wrong_evidence_identity_and_source_hash_block(self):
        for field in ("claim_context_sha256", "source_sha256"):
            p, s = fixture()
            units = json.loads(s["_content_provenance"])
            next(u for u in units if u.get("claim_id"))[field] = "0" * 64
            s["_content_provenance"] = json.dumps(units)
            self.assertFalse(report(p, s)["ARGUMENT_READY"])


class MathematicsCompletenessTests(unittest.TestCase):
    def test_missing_formula_never_manufactures_identity(self):
        p, s = build(equations=[{"id": "E1"}])
        reg = _eq_registry(p).to_dict()
        self.assertEqual(reg["symbols"], {})
        self.assertEqual(reg["equations"], [])
        self.assertFalse(reg["complete"])
        self.assertNotIn("G=G", assemble_longform(s, figures=[], pack=p))
        self.assertIn("草稿缺项", s["model"])
        self.assertIn("MATHEMATICAL_INFORMATION_MISSING", codes(p, s))

    def test_partial_unknown_symbols_are_not_silently_dropped(self):
        p = {"symbols": [{"symbol": "x", "meaning": "状态"}],
             "equations": [{"id": "E1", "latex": "x=y", "symbols": ["x", "y"]}]}
        r = _eq_registry(p).to_dict()
        self.assertEqual(r["equations"], [])
        self.assertIn("y", r["missing"][0]["detail"])

    def test_valid_input_preserves_latex_symbols_and_number(self):
        r = _eq_registry({"symbols": [{"symbol": "x", "meaning": "状态"}],
            "equations": [{"id": "E1", "latex": "x=1", "symbols": ["x"]}]}).to_dict()
        self.assertTrue(r["complete"])
        self.assertEqual(r["equations"][0]["latex"], "x=1")
        self.assertEqual(r["equations"][0]["used_symbols"], ["x"])
        self.assertEqual(r["equations"][0]["number"], 1)
        p, s = build(symbols=[{"symbol": "x", "meaning": "状态"}], equations=[{"id": "E1", "latex": "x=1", "symbols": ["x"]}])
        s["model"] = s["model"].replace("x=1", "x=2")
        self.assertIn("SECTION_FORMULA_CHANGED_OR_MISSING", codes(p, s))
        p, s = build(formula_implementation_trace=[{"equation_id": "absent", "claim_id": "C1"}])
        self.assertIn("MATHEMATICAL_INFORMATION_MISSING", codes(p, s))


def count_violations(values):
    return sum(1 for x in values if 2*x < x)


def exact_sign_check(values):
    return sum(1 for x in values if x < 0)


class ArgumentProseTests(unittest.TestCase):
    def test_scalar_enumeration_does_not_certify_attached_derivation(self):
        p, _ = fixture()
        t = p["idea_argument_trace"][0]
        t.update(claim="对集合{0,1,2}中的每个x，2x不小于x", claim_mode="PROOF", evidence_mode="ANALYTIC",
                 experiment_id=None, result=None, failure_or_limit="仅检查集合{0,1,2}，不声称覆盖其他定义域",
                 derivation="对定义域中的全部元素检查2x-x=x的符号。")
        p["formalization"]["structural_claim"] = t["claim"]
        p["experiment_records"] = []
        p["scientific_checks"] = [run_independent_check(claim_id="C1", kind="ANALYTIC_CHECK",
            production=count_violations, verifier=exact_sign_check, inputs={"values": [0,1,2]})]
        s = rebuild(p)
        self.assertIn("待检验命题", s["analysis"])
        self.assertIn("待核验", s["derivation"])
        self.assertIn("不声称覆盖其他定义域", s["conclusion"])
        self.assertFalse(report(p, s)["ARGUMENT_READY"], "Enumeration output alone cannot certify the attached derivation")

    def test_user_original_whitespace_is_preserved(self):
        p, _ = fixture()
        p["user_insight"] = "  原始想法\n保留换行。  "
        s = rebuild(p)
        unit = next(u for u in json.loads(s["_content_provenance"]) if u["source"] == "USER_ORIGINAL")
        self.assertEqual(unit["text"], p["user_insight"])

    def test_verified_result_is_answer_not_unconditional_pending_tag(self):
        p, s = fixture()
        self.assertNotIn("待检验命题", s["analysis"])
        for sid in ("abstract", "results", "conclusion"):
            self.assertIn("该两项算例结果为3", s[sid])
            self.assertIn("只限该算例", s[sid])
        self.assertNotIn("未提供实验结果", s["results"])

    def test_abstract_does_not_copy_every_limitation(self):
        p, _ = fixture()
        p["formalization"]["limitations"] = ["运行环境仅用于复现实例", "后续可增加更多样本"]
        s = rebuild(p)
        self.assertIn("运行环境", s["limitations"])
        self.assertNotIn("运行环境", s["abstract"])
        self.assertIn("只限该算例", s["abstract"])

    def test_no_experiment_and_condition_are_not_promoted(self):
        p, _ = fixture()
        p["scientific_checks"] = []
        p["experiment_records"] = []
        p["idea_argument_trace"][0].update(claim="仅当权重非负时成立", failure_or_limit="允许负权重时不适用")
        p["formalization"]["structural_claim"] = "仅当权重非负时成立"
        s = rebuild(p)
        self.assertIn("待检验命题", s["analysis"])
        self.assertIn("仅当权重非负", s["conclusion"])
        self.assertIn("允许负权重时不适用", s["conclusion"])
        self.assertFalse(report(p, s)["PAPER_READY"])

    def test_partial_receipt_does_not_promote_model_to_verified(self):
        p, _ = fixture()
        check = p["scientific_checks"][0]
        check["status"] = "PARTIAL"
        check["receipt_sha256"] = digest({k: v for k, v in check.items() if k != "receipt_sha256"})
        self.assertIn("待检验", rebuild(p)["analysis"])

    def test_each_question_retains_own_answer_and_boundary(self):
        p, _ = fixture()
        p["idea_argument_trace"][0]["question_id"] = "Q1"
        t = copy.deepcopy(p["idea_argument_trace"][0])
        t.update(question_id="Q2", claim_id="C2", paper_sentence_or_claim_id="C2", idea_id="I2",
                 claim="另一个算例的结论仍需检验", failure_or_limit="第二问尚无独立证据", paper_section="results")
        p["idea_argument_trace"].append(t)
        s = rebuild(p)
        self.assertIn("对于Q1", s["conclusion"])
        self.assertIn("对于Q2", s["conclusion"])
        self.assertIn("第二问尚无独立证据", s["conclusion"])
        self.assertNotIn("干扰源", assemble_longform(s, figures=[], pack=p))


class FinalCandidateIntegrityTests(unittest.TestCase):
    def test_old_scalar_receipt_cannot_certify_new_result(self):
        p,_=fixture();p['idea_argument_trace'][0].update(result=999,claim='该两项算例结果为999')
        p['experiment_records'][0]['result']=999
        self.assertFalse(report(p,rebuild(p))['ARGUMENT_READY'])

    def test_analytic_label_and_wrong_derivation_do_not_inherit_scalar_success(self):
        from tests.test_paper_fidelity import confirm_and_check
        for change in ({'claim_mode':'PROOF','evidence_mode':'ANALYTIC','claim':'所有非负实数小于0'},
                       {'derivation':'因为1=2，所以所有方案均最优'}):
            p,_=fixture();p['idea_argument_trace'][0].update(change);confirm_and_check(p)
            s=rebuild(p)
            self.assertFalse(report(p,s)['ARGUMENT_READY'])
            self.assertNotIn('推导得到',s['analysis'])
            if 'derivation' in change:
                self.assertIn('待核验',s['derivation'])
                self.assertNotIn('待检验命题',s['analysis'])

    def test_evidence_missing_duplicate_and_incomplete_required_check(self):
        from tests.test_paper_fidelity import confirm_and_check
        for mutation in ('missing','duplicate','pending'):
            p,_=fixture()
            if mutation=='missing':p['idea_argument_trace'][0]['required_evidence']=['absent']
            if mutation=='duplicate':p['experiment_records'].append(copy.deepcopy(p['experiment_records'][0]))
            confirm_and_check(p)
            if mutation=='pending':p['scientific_checks'].append({'claim_id':'C1','status':'NOT_EVALUATED'})
            self.assertFalse(report(p,rebuild(p))['ARGUMENT_READY'])

    def test_one_checked_component_cannot_cover_a_result_vector(self):
        from tests.test_paper_fidelity import weighted, hand_two
        from cumcm_lab.paper_agent.evidence_freshness import claim_context
        from cumcm_lab.paper_agent.fidelity import claim_verification_status
        p,_=fixture();p['idea_argument_trace'][0]['result']=[3,999]
        p['experiment_records'][0]['result']=[3,999]
        p['scientific_checks']=[run_independent_check(claim_id='C1',kind='HAND_CALC_SMALL_CASE',
            production=weighted,verifier=hand_two,inputs={'values':[2,4],'weights':[.5,.5]},
            scientific_context=claim_context(p,'C1'),result_pointer=[0])]
        self.assertNotEqual(claim_verification_status(p,'C1'),'VERIFIED')

    def test_missing_adoption_or_author_decision_cannot_auto_adopt(self):
        for key in ('adoption_status','author_confirmation'):
            p,_=fixture();del p['idea_argument_trace'][0][key]
            self.assertFalse(report(p,rebuild(p))['ARGUMENT_READY'])
        p,s=fixture();before=copy.deepcopy(p)
        self.assertTrue(report(p,s)['ARGUMENT_READY']);self.assertEqual(p,before)

    def test_headline_cannot_promote_unadopted_paraphrase(self):
        p,_=fixture();p['numbers']={'headline':'不论输入如何变化，加权排名均胜过等权。'}
        s=rebuild(p)
        self.assertNotIn(p['numbers']['headline'],s['abstract']+s['conclusion'])
        self.assertTrue(report(p,s)['ARGUMENT_READY'])

    def test_deleted_claim_id_and_rehashed_text_cannot_bypass(self):
        p,s=fixture();units=json.loads(s['_content_provenance'])
        u=next(u for u in units if u.get('claim_id') and u['section']=='abstract')
        old=u['text'];u['text']='在任意输入下结果都是999。';u['text_sha256']=digest(u['text'])
        for key in ('claim_id','claim_text','claim_context_sha256'):u.pop(key,None)
        s['abstract']=s['abstract'].replace(old,u['text']);s['_content_provenance']=json.dumps(units)
        self.assertIn('SOURCE_REALIZATION_REVIEW_REQUIRED',codes(p,s))
        self.assertFalse(report(p,s)['ARGUMENT_READY'])

    def test_condition_edit_and_unit_remain_source_bound(self):
        p,s=fixture();rewrite(p,s,'只限该算例','适用于所有场景',sid='conclusion')
        self.assertFalse(report(p,s)['ARGUMENT_READY'])
        from cumcm_lab.paper_agent.longform_generic import _prose
        from cumcm_lab.paper_agent.fidelity import bounded_proposal
        self.assertEqual(_prose({'description':'预测误差','value':5,'unit':'kg'}),'预测误差为5kg')
        text='当权重非负时，A低于B；不能据此声称显著提升，也不能保证最优。'
        self.assertEqual(bounded_proposal(text),text)

    def test_symbols_conflict_missing_and_constants(self):
        from cumcm_lab.paper_agent.equations import registry_from_pack
        def registry(symbols,latex,used,**extra):
            return registry_from_pack(dict(symbols=symbols,equations=[dict(id='E',latex=latex,symbols=used)],**extra)).to_dict()
        x=[dict(symbol='x',meaning='库存')]
        self.assertFalse(registry(x,'x=y',['x'])['complete'])
        self.assertFalse(registry(x+[dict(symbol='x',meaning='价格')],'x=1',['x'])['complete'])
        self.assertFalse(registry(x,r'\unknown{x}=1',['x'])['complete'])
        self.assertTrue(registry([],'1+1=2',[])['complete'])
        self.assertFalse(registry(x,'x=1',['x'],formalization={'symbols':[dict(symbol='x',meaning='价格')]})['complete'])

    def test_display_changes_keep_receipt_but_units_scope_versions_do_not(self):
        from cumcm_lab.paper_agent.fidelity import claim_verification_status
        p,_=fixture();p['idea_argument_trace'][0]['paper_section']='results'
        self.assertEqual(claim_verification_status(p,'C1'),'VERIFIED')
        for field in ('unit','comparison','scope','data_version','implementation_version'):
            q=copy.deepcopy(p);q['idea_argument_trace'][0][field]='changed'
            self.assertNotEqual(claim_verification_status(q,'C1'),'VERIFIED')

    def test_generic_public_build_has_no_b_fallback(self):
        import tempfile
        from pathlib import Path
        from cumcm_lab.paper_agent.pipeline import build_paper
        with tempfile.TemporaryDirectory() as d:
            result=build_paper(project=Path(d),pack={'problem_type':'ranking','title':'排序候选',
                'sensitivity':{'selected':['weight']},'formalization':{}},run_id='generic')
            run=Path(d)/'paper-run/generic'
            formal=json.loads((run/'insight/formalization.json').read_text(encoding='utf-8'))
            ledger=json.loads((run/'claims/claim-ledger.json').read_text(encoding='utf-8'))
            robust=json.loads((run/'experiments/robustness.json').read_text(encoding='utf-8'))
            from types import SimpleNamespace
            from cumcm_lab.paper_agent.capabilities import handle_robustness
            receipt=handle_robustness(SimpleNamespace(inputs={'run_dir':str(run)},capability='analysis.robustness'))
            self.assertEqual(receipt['provenance']['status'],'NOT_RUN')
            self.assertNotIn('not_applicable',receipt['provenance'])
            paper=(run/'paper/candidate.md').read_text(encoding='utf-8')
            self.assertEqual(formal['mathematical_translation'],'')
            self.assertEqual(ledger['claims'],[])
            self.assertIsNone(robust['all_effective']);self.assertEqual(robust['status'],'NOT_RUN')
            for token in ('POMDP','C_20','七点','274.','practice pooled'):
                self.assertNotIn(token,paper)
            self.assertIn('未提供实验结果',paper)
            tex=(run/'paper/main.tex').read_text(encoding='utf-8')
            for token in ('骨架覆盖','清除证书','rollout','附录 用户原始思想'):
                self.assertNotIn(token,tex)
            from docx import Document
            docx='\n'.join(p.text for p in Document(run/'paper/final.docx').paragraphs)
            self.assertNotIn('用户原始思想',docx)
            self.assertNotIn('2026年全国大学生数学建模竞赛 B题',docx)
            self.assertIn('未提供实验结果',docx)
            review=json.loads((run/'reviews/review.json').read_text(encoding='utf-8'))
            self.assertFalse(review['ARGUMENT_READY'])
            self.assertNotIn('EQUATION_NOT_IN_PROSE',str(review['findings']))

    def test_boundaries_can_be_edited_and_repeated_body_disclaimer_is_omitted(self):
        p,s=fixture()
        rewrite(p,s,'该两项算例结果为3','该两项算例的结果等于3',sid='abstract')
        self.assertTrue(report(p,s)['ARGUMENT_READY'])
        self.assertNotEqual(s['abstract'],s['conclusion'])
        import tempfile
        from tests.test_abstract_trace_integration import adopt_fixture
        old_receipt=s['_abstract_review']
        with tempfile.TemporaryDirectory() as tmp:
            adopt_fixture(tmp,p,s)
            md=assemble_longform(s,figures=[],pack=p)
        self.assertEqual(s['_abstract_review'],old_receipt)
        self.assertEqual(md.count('只限该算例'),3)  # abstract, body answer, conclusion
        self.assertNotIn('## 模型局限',md)
        self.assertIn('只限该算例',s['abstract']);self.assertIn('只限该算例',s['conclusion'])

    def test_edited_abstract_with_old_review_receipt_is_blocked(self):
        p,s=fixture()
        rewrite(p,s,'该两项算例结果为3','该两项算例的结果等于3',sid='abstract')
        self.assertTrue(report(p,s)['ARGUMENT_READY'])
        with self.assertRaisesRegex(ValueError,'ABSTRACT_REVIEW_STALE_TEXT'):
            assemble_longform(s,figures=[],pack=p)

    def test_unknown_identity_and_bad_pack_are_explicit(self):
        from pathlib import Path
        from cumcm_lab.paper_agent.project_pack import is_b_task_pack,normalize_pack
        self.assertFalse(is_b_task_pack({}));self.assertTrue(is_b_task_pack({'problem_type':'cumcm-2026-b'}))
        for bad in ({'schema_version':999},{'formalization':'text'},{'equations':{}}):
            with self.assertRaises(ValueError):normalize_pack(bad,base=Path('.'))


    def test_academic_transition_prefix_and_copula_pass_without_human_rewrite_review(self):
        p, s = fixture()
        rewrite(p, s, "该两项算例结果为3", "针对该问题，该两项算例结果是3", sid="results")
        rep = report(p, s)
        self.assertTrue(rep["ARGUMENT_READY"], rep["findings"])
        p2, _ = fixture()
        p2["idea_argument_trace"][0]["realizations"] = {"results": "在此基础上，该两项算例的结果等于3。"}
        built = rebuild(p2)
        self.assertIn("在此基础上，该两项算例的结果等于3", built["results"])

    def test_question_spine_ablation_table_claim_tiers_and_mechanism_suite(self):
        from cumcm_lab.paper_agent.fidelity import (
            render_ablation_table,
            run_mechanism_verification_suite,
            summarize_claim_tiers,
        )
        from cumcm_lab.paper_agent.section_contracts import build_question_spine

        p, _ = fixture()
        tiers = summarize_claim_tiers(p)
        self.assertIn("tier_1_headline", tiers)
        self.assertTrue(len(tiers["tier_1_headline"]) + len(tiers["tier_2_bounded_body"]) >= 1)

        p["idea_argument_trace"][0]["question_id"] = "Q1"
        spine = build_question_spine(p)
        self.assertTrue(len(spine) >= 1)
        self.assertEqual(spine[0]["question_id"], "Q1")
        self.assertEqual(len(spine[0]["spine_steps"]), 5)

        p["experiment_records"].insert(
            0,
            {
                "experiment_id": "E_BASE",
                "question_id": "Q1",
                "role": "baseline",
                "model_name": "EqualWeightBaseline",
                "scope": "只限该算例",
                "comparison": "与无偏置基线比较",
                "result": 2.5,
                "max_violation": 0.0,
            },
        )
        p["experiment_records"][1]["question_id"] = "Q1"
        p["experiment_records"][1]["role"] = "candidate"
        p["experiment_records"][1]["model_name"] = "WeightedSumModel"
        p["experiment_records"][1]["scope"] = "只限该算例"
        p["experiment_records"][1]["comparison"] = "与无偏置基线比较"
        p["experiment_records"][1]["max_violation"] = 0.0

        ablation = render_ablation_table(p, question_id="Q1")
        self.assertEqual(ablation["question_id"], "Q1")
        self.assertEqual(ablation["protocol_warnings"], [])
        self.assertIn("\\begin{tabular}", ablation["latex_booktabs"])
        self.assertIn("EqualWeightBaseline", ablation["markdown"])

        def prod_fn(a, b):
            return float(a + b)

        def ver_fn(a, b):
            return float(a) + float(b)

        suite = run_mechanism_verification_suite(
            claim_id="C1",
            production=prod_fn,
            verifier=ver_fn,
            cases=[{"inputs": {"a": 1.0, "b": 2.0}, "tolerance": 1e-9}],
            conservation_fn=lambda inp, out: out - (inp["a"] + inp["b"]),
            constraint_fn=lambda inp, out: -out,
            baseline_fn=lambda a, b: 2.5,
        )
        self.assertEqual(suite["status"], "VERIFIED")
        self.assertTrue(suite["conservation_ok"])
        self.assertTrue(suite["constraints_ok"])
        self.assertEqual(suite["checks"][0]["status"], "VERIFIED")


    def test_ablation_table_rejects_undeclared_baseline_and_missing_protocol(self):
        from cumcm_lab.paper_agent.fidelity import render_ablation_table

        # Case 1: No declared baseline -> must not pick first record as baseline or compute +100%
        no_base_pack = {
            "experiment_records": [
                {"experiment_id": "E1", "result": 10.0, "scope": "s1", "comparison": "c1"},
                {"experiment_id": "E2", "result": 20.0, "scope": "s1", "comparison": "c1"},
            ]
        }
        res1 = render_ablation_table(no_base_pack)
        self.assertIn("BASELINE_NOT_DECLARED", res1["protocol_warnings"])
        self.assertTrue(all(r["role"] != "baseline" for r in res1["rows"]))
        self.assertTrue(all(r["delta_value"] is None for r in res1["rows"]))
        self.assertNotIn("+100", res1["markdown"])

        # Case 2: Declared baseline, but missing scope/comparison protocol -> must warn and block delta
        missing_proto_pack = {
            "experiment_records": [
                {"experiment_id": "E_BASE", "role": "baseline", "result": 10.0},
                {"experiment_id": "E_CAND", "role": "candidate", "result": 20.0},
            ]
        }
        res2 = render_ablation_table(missing_proto_pack)
        self.assertTrue(any(w.startswith("PROTOCOL_MISSING:") for w in res2["protocol_warnings"]))
        self.assertFalse(res2["rows"][1]["same_protocol"])
        self.assertIsNone(res2["rows"][1]["delta_value"])
        self.assertEqual(res2["rows"][1]["delta_display"], "口径缺失不可直比")
        self.assertNotIn("+100", res2["markdown"])

        # Case 3: Asymmetric unit or question_id -> must warn and block delta
        asym_pack = {
            "experiment_records": [
                {"experiment_id": "E_BASE", "role": "baseline", "result": 10.0, "scope": "s1", "comparison": "c1", "unit": "m"},
                {"experiment_id": "E_CAND", "role": "candidate", "result": 20.0, "scope": "s1", "comparison": "c1"},
            ]
        }
        res3 = render_ablation_table(asym_pack)
        self.assertTrue(any(w.startswith("PROTOCOL_INCOMPLETE:E_CAND:unit") for w in res3["protocol_warnings"]))
        self.assertFalse(res3["rows"][1]["same_protocol"])
        self.assertIsNone(res3["rows"][1]["delta_value"])


    def test_sparse_milp_and_fast_perturbations_scale_without_dense_matrix(self):
        from cumcm_lab.optimization.constraints import LinearConstraint
        from cumcm_lab.optimization.expressions import LinearExpression
        from cumcm_lab.optimization.objectives import LinearObjective
        from cumcm_lab.optimization.problem import OptimizationProblem
        from cumcm_lab.optimization.solvers.scipy_adapter import solve_with_scipy
        from cumcm_lab.optimization.types import ConstraintSense, ObjectiveSense, VariableType
        from cumcm_lab.optimization.variables import DecisionVariable

        n_vars = 2000
        variables = [
            DecisionVariable(
                name=f"x_{i}",
                variable_type=VariableType.BINARY if i % 2 == 0 else VariableType.CONTINUOUS,
                lower_bound=0.0,
                upper_bound=1.0,
            )
            for i in range(n_vars)
        ]
        constraints = [
            LinearConstraint(
                name=f"c_{i}",
                expression=LinearExpression({f"x_{i}": 1.0, f"x_{(i + 1) % n_vars}": 1.0}),
                sense=ConstraintSense.LESS_EQUAL,
                rhs=1.0,
            )
            for i in range(n_vars)
        ]
        objective = LinearObjective(
            name="total_val",
            sense=ObjectiveSense.MAXIMIZE,
            expression=LinearExpression({f"x_{i}": 1.0 for i in range(n_vars)}),
        )
        problem = OptimizationProblem(
            name="sparse_ring_milp",
            question_id="Q1",
            task_type="milp",
            variables=variables,
            objectives=[objective],
            constraints=constraints,
        )
        perturbed = problem.with_perturbations(
            constraint_rhs={"c_0": 2.0},
            objective_coefficients={"total_val": {"x_0": 2.0}},
        )
        self.assertEqual(perturbed.constraints[0].rhs, 2.0)
        self.assertEqual(perturbed.primary_objective.expression.coefficients["x_0"], 2.0)
        self.assertEqual(problem.constraints[0].rhs, 1.0)

        res = solve_with_scipy(problem, {"time_limit_seconds": 10.0, "mip_gap": 1e-6})
        self.assertTrue(res.has_feasible_solution)
        self.assertEqual(res.metadata.get("matrix_format"), "csc_sparse")
        self.assertEqual(res.metadata.get("nonzero_count"), 2 * n_vars)
        self.assertAlmostEqual(float(res.objective_value), n_vars / 2.0, places=5)

    def test_residual_dominance_diagnosis_identifies_shrinkage_and_scale_mismatch(self):
        from cumcm_lab.paper_agent.fidelity import diagnose_baseline_dominance

        # Synthetic series mimicking tail shrinkage pollution + head heterogeneity
        rows = []
        for i in range(20):
            if i < 10:
                # Tail: zero or tiny demand; candidate shrinks upward and hurts
                rows.append(
                    {
                        "series_id": f"S_{i}",
                        "sum_y": 1.0,
                        "sum_pred_base": 1.0,
                        "sum_pred_cand": 4.0,
                        "sum_abs_base": 0.2,
                        "sum_abs_cand": 3.0,
                    }
                )
            elif i < 16:
                # Mid: candidate slightly worse with overshoot
                rows.append(
                    {
                        "series_id": f"S_{i}",
                        "sum_y": 10.0,
                        "sum_pred_base": 9.5,
                        "sum_pred_cand": 13.0,
                        "sum_abs_base": 1.5,
                        "sum_abs_cand": 3.0,
                    }
                )
            else:
                # Head: candidate wins on high volume
                rows.append(
                    {
                        "series_id": f"S_{i}",
                        "sum_y": 100.0,
                        "sum_pred_base": 80.0,
                        "sum_pred_cand": 102.0,
                        "sum_abs_base": 20.0,
                        "sum_abs_cand": 15.0,
                    }
                )
        diag = diagnose_baseline_dominance(
            rows,
            y_col="sum_y",
            baseline_abs_err_col="sum_abs_base",
            candidate_abs_err_col="sum_abs_cand",
            baseline_pred_col="sum_pred_base",
            candidate_pred_col="sum_pred_cand",
            series_id_col="series_id",
            baseline_name="hist_mean",
            candidate_name="global_prior_shrink",
        )
        self.assertGreater(diag["candidate_wmape"], diag["baseline_wmape"])
        self.assertIn("PRIOR_SCALE_MISMATCH", diag["failure_modes"])
        self.assertIn("TAIL_SHRINKAGE_POLLUTION", diag["failure_modes"])
        self.assertIn("SUBGROUP_HETEROGENEITY", diag["failure_modes"])
        self.assertLess(diag["regime_gated_wmape"], diag["baseline_wmape"])
        self.assertIn("残差归因与结构诊断", diag["markdown_report"])

    def test_large_manifest_ledger_slimming_and_generic_pack_figures(self):
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace
        from cumcm_lab.experiments.registry import MAX_INLINE_PARAMETERS_CHARS, _parameter_cell
        from cumcm_lab.paper_agent.capabilities import handle_figures
        from cumcm_lab.paper_strategy.number_lint import source_number_ledger

        huge_manifest = {
            "questions": {
                "Q1": {
                    "objective_value": 1234.5,
                    "baseline_comparison": {
                        "objective_value": 1000.0,
                        "values": {f"x_{i}_2028": float(i) for i in range(500)},
                        "feasibility_report": {
                            "feasible": True,
                            "variable_checks": [{"name": f"x_{i}", "value": float(i)} for i in range(500)],
                            "constraint_checks": [{"name": f"c_{i}", "lhs": float(i)} for i in range(500)],
                        },
                    },
                    "binding_constraints": [{"constraint": f"c_{i}", "slack": 0.0} for i in range(200)],
                }
            }
        }
        ledger = source_number_ledger(huge_manifest)
        claim_paths = [c["claim_id"] for c in ledger["claims"]]
        self.assertTrue(any("objective_value" in p for p in claim_paths))
        self.assertFalse(any("variable_checks" in p for p in claim_paths))
        self.assertFalse(any("constraint_checks" in p for p in claim_paths))
        self.assertFalse(any("/values/x_" in p for p in claim_paths))

        big_cfg = {"items": ["a" * 1000 for _ in range(100)]}
        cell = _parameter_cell(
            big_cfg,
            config_file="configs/q1.json",
            run_directory=Path("EXP-Q1-001"),
            config_hash="abc123",
        )
        self.assertLess(len(cell), MAX_INLINE_PARAMETERS_CHARS)
        self.assertIn('"_truncated":true', cell)

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp) / "paper-run" / "test-run"
            (run_dir / "inputs" / "certified").mkdir(parents=True, exist_ok=True)
            img_path = Path(tmp) / "sample_fig.png"
            img_path.write_bytes(b"\x89PNG\r\n\x1a\n")
            pack = {
                "schema_version": 1,
                "title": "测试图表入编",
                "figures": [
                    {
                        "figure_id": "fig_q1",
                        "path": str(img_path),
                        "caption": "问题一结果对比图",
                        "paper_section": "results",
                    }
                ],
            }
            (run_dir / "inputs" / "project-pack.json").write_text(
                json.dumps(pack, ensure_ascii=False), encoding="utf-8"
            )
            (run_dir / "inputs" / "certified" / "CERTIFIED_NUMBERS.md").write_text(
                "# Certified\n", encoding="utf-8"
            )
            req = SimpleNamespace(
                capability="figure.plan_and_render",
                inputs={"run_dir": str(run_dir)},
            )
            out = handle_figures(req)
            self.assertEqual(out["status"], "SUCCESS")
            fig_index = json.loads((run_dir / "figures" / "figure-index.json").read_text(encoding="utf-8"))
            self.assertEqual(fig_index["status"], "EXECUTED")
            self.assertEqual(len(fig_index["figures"]), 1)
            self.assertEqual(fig_index["figures"][0]["figure_id"], "fig_q1")

    def test_question_lead_realizations_ablation_embedding_and_abstract_sync(self):
        from cumcm_lab.paper_agent.fidelity import apply_section_realizations
        from cumcm_lab.paper_strategy.number_lint import lint_text_numbers, source_number_ledger
        from tests.test_paper_fidelity import confirm_and_check

        p, _ = fixture()
        p["idea_argument_trace"][0]["question_id"] = "Q1"
        p["idea_argument_trace"][0]["boundary_realizations"] = {
            "limitations": "具体而言，只限该算例。",
        }
        p["experiment_records"] = [
            {
                "experiment_id": "EXP_BASE",
                "question_id": "Q1",
                "role": "baseline",
                "model_name": "EqualWeight",
                "scope": "只限该算例",
                "comparison": "与等权基线对比",
                "result": 2.5,
                "max_violation": 0.0,
            },
            {
                "experiment_id": "EXP1",
                "question_id": "Q1",
                "role": "candidate",
                "model_name": "WeightedModel",
                "scope": "只限该算例",
                "comparison": "与等权基线对比",
                "result": 3,
                "max_violation": 0.0,
            },
        ]
        p["include_ablation_table"] = True
        p["residual_diagnosis_rows"] = [
            {"series_id": "S1", "sum_y": 10.0, "sum_abs_base": 2.0, "sum_abs_candidate": 1.0},
            {"series_id": "S2", "sum_y": 20.0, "sum_abs_base": 4.0, "sum_abs_candidate": 2.0},
            {"series_id": "S3", "sum_y": 30.0, "sum_abs_base": 6.0, "sum_abs_candidate": 3.0},
        ]
        confirm_and_check(p)
        s = rebuild(p)

        # Boundary realization + embedded ablation table + residual diagnosis must pass ARGUMENT_READY
        rep0 = report(p, s)
        self.assertTrue(rep0["ARGUMENT_READY"], rep0["findings"])
        self.assertIn("EqualWeight", s["results"])
        self.assertIn("残差归因与结构诊断", s["results"])
        self.assertIn("具体而言，只限该算例", s["limitations"])

        # Apply host realizations onto existing sections (including abstract and question-prefixed claim)
        applied = apply_section_realizations(
            p,
            s,
            realizations={
                "C1": {
                    "abstract": "对于Q1，在此基础上，该两项算例的结果等于3。",
                    "analysis": "计算结果表明，该两项算例求解结果为3。",
                    "results": "对于Q1，结合模型求解，该两项算例结果是3。",
                }
            },
        )
        self.assertEqual(applied["status"], "APPLIED", applied)
        self.assertEqual(set(applied["modified_sections"]), {"abstract", "analysis", "results"})
        self.assertNotIn("对于Q1，对于Q1，", s["abstract"])
        self.assertNotIn("对于Q1，对于Q1，", s["results"])

        rep1 = report(p, s)
        self.assertTrue(rep1["ARGUMENT_READY"], rep1["findings"])
        md = assemble_longform(s, figures=[], pack=p)
        self.assertIn("EqualWeight", md)
        self.assertIn("残差归因与结构诊断", md)

        # Every number in the assembled markdown must be traced in source_number_ledger
        ledger = source_number_ledger(
            {"pack": p, "insight": {"raw_user_insight": p["user_insight"]}, "formal": p.get("formalization") or {}, "numbers": {}}
        )
        lint = lint_text_numbers(md, ledger)
        self.assertEqual(lint["untraced_count"], 0, lint["findings"])

        # Unsafe realization must be blocked without mutating sections
        snapshot = copy.deepcopy(s)
        blocked = apply_section_realizations(
            p,
            s,
            realizations={"C1": {"results": "在所有场景下，全局最优结果为999。"}},
        )
        self.assertEqual(blocked["status"], "BLOCKED")
        self.assertEqual(s, snapshot)
    def test_recommend_modeling_strategy_and_scaffold_pack(self):
        import tempfile
        from pathlib import Path
        from cumcm_lab.paper_agent.fidelity import (
            profile_project_datasets,
            recommend_modeling_strategy,
            refresh_pack_receipts,
            render_ablation_table,
            scaffold_paper_pack,
        )

        prob_text = """# 2024 B题 生产过程中的决策问题
问题 1 企业准备采购零配件，请设计检测次数尽可能少的抽样检测方案，在95%信度下拒收次品率超过10%的批次。
问题 2 已知两种零配件和成品次品率、购买单价、检测成本、装配成本、拆解费用与调换损失，请为生产过程各阶段作出决策。
问题 3 对 m 道工序、n 个零配件的组装情况，给出多工序生产与拆解决策方案。
问题 4 假设问题 2 和问题 3 中次品率均通过问题 1 抽样检测方法得到，请重新完成决策并分析不确定性影响。
"""
        strat = recommend_modeling_strategy(
            prob_text,
            data_profiles=[{"name": "sample_batches", "n_rows": 30, "zero_rate": 0.0, "cv": 0.45}],
        )
        self.assertEqual(strat["question_count"], 4)
        self.assertEqual([q["question_id"] for q in strat["questions"]], ["Q1", "Q2", "Q3", "Q4"])
        self.assertEqual(strat["questions"][0]["domain"], "statistical_decision")
        self.assertEqual(strat["questions"][1]["domain"], "stochastic_production_optimization")
        self.assertEqual(strat["questions"][3]["domain"], "uncertainty_propagation_robust_decision")
        self.assertIn("Wald 序贯概率比检验", strat["markdown_report"])

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "problem.md").write_text(prob_text, encoding="utf-8")
            raw_dir = proj / "data" / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            (raw_dir / "demand.csv").write_text(
                "id,demand\n1,0\n2,0\n3,10\n4,0\n5,50\n6,0\n7,2\n8,120\n9,0\n10,5\n",
                encoding="utf-8",
            )
            profiles = profile_project_datasets(proj)
            self.assertEqual(len(profiles), 1)
            self.assertEqual(profiles[0]["name"], "demand")
            self.assertEqual(profiles[0]["n_rows"], 10)
            self.assertGreaterEqual(profiles[0]["zero_rate"], 0.20)

            pack_scaff = scaffold_paper_pack(proj)
            self.assertEqual(len(pack_scaff["experiment_records"]), 8)
            self.assertTrue(all(r["status"] == "NOT_RUN" and r["result"] is None for r in pack_scaff["experiment_records"]))
            self.assertTrue(all(t["result"] is None and t["evidence_status"] == "NOT_EVALUATED" for t in pack_scaff["idea_argument_trace"]))
            self.assertTrue(all("author_confirmation" not in t for t in pack_scaff["idea_argument_trace"]))
            self.assertTrue(all("\u5b8c\u6210\u4e86\u540c\u53e3\u5f84\u5efa\u6a21\u4e0e\u5bf9\u6bd4\u9a8c\u8bc1" not in t["claim"] for t in pack_scaff["idea_argument_trace"]))
            self.assertTrue(len(pack_scaff["modeling_strategy"]["data_regime_notes"]) >= 2)
            self.assertTrue(any("demand" in note for note in pack_scaff["modeling_strategy"]["data_regime_notes"]))

            ablation = render_ablation_table(pack_scaff)
            self.assertEqual(ablation["protocol_warnings"], [])
            self.assertEqual(len(ablation["rows"]), 8)
            for row in ablation["rows"]:
                self.assertEqual(row["value_display"], "\u5f85\u8fd0\u884c")
                self.assertNotIn("\u65e0\u91cf\u7eb2", row["value_display"])
                self.assertEqual(row["verification_status"], "NOT_RUN")
                if row["role"] == "baseline":
                    self.assertEqual(row["delta_display"], "\u57fa\u7ebf (\u5f85\u8fd0\u884c)")
                else:
                    self.assertEqual(row["delta_display"], "\u5f85\u8fd0\u884c")

            # Mutating a claim text and calling refresh_pack_receipts keeps author_confirmation synchronized
            pack_scaff["idea_argument_trace"][0]["claim"] = "Q1 \u91c7\u7528\u5e8f\u8d2f\u6982\u7387\u6bd4\u68c0\u9a8c\u663e\u8457\u964d\u4f4e\u4e86\u671f\u671b\u62bd\u6837\u68c0\u6d4b\u6b21\u6570"
            sync = refresh_pack_receipts(pack_scaff, author_response="\u4f5c\u8005\u786e\u8ba4\u66f4\u65b0\u540e\u7684\u4e3b\u5f20\u3002")
            self.assertEqual(sync["status"], "SYNCHRONIZED")
            self.assertGreaterEqual(sync["updated_confirmations"], 4)
            self.assertEqual(pack_scaff["idea_argument_trace"][0]["evidence_status"], "NOT_EVALUATED")
            s = rebuild(pack_scaff)
            self.assertIn("Q1", s["analysis"])
            self.assertNotIn("|\n\n\u3002", s["results"])

    def test_refresh_receipts_preserves_derivation_and_blocks_unverified_baseline_status(self):
        from cumcm_lab.paper_agent.fidelity import refresh_pack_receipts, render_ablation_table
        p, _ = fixture()
        p["idea_argument_trace"][0]["derivation"] = "\u672a\u7ecf\u7b26\u53f7\u6216\u6570\u503c\u5ba1\u6838\u7684\u63a8\u5bfc"
        p["scientific_checks"] = []
        refresh_pack_receipts(p)
        self.assertIn("derivation", p["idea_argument_trace"][0])
        self.assertEqual(p["idea_argument_trace"][0]["evidence_status"], "NOT_EVALUATED")
        rep = argument_report(p, original=p["user_insight"], sections=rebuild(p))
        self.assertIn("DERIVATION_REVIEW_REQUIRED", [f["code"] for f in rep["findings"]])

        ab_pack = {
            "experiment_records": [
                {"experiment_id": "BASE", "role": "baseline", "status": "VERIFIED", "result": 10.0, "dataset_id": "D1", "split_id": "S1", "metric_name": "RMSE", "direction": "lower_is_better"},
                {"experiment_id": "VAR1", "role": "variant", "status": "VERIFIED", "result": 8.0, "dataset_id": "D1", "split_id": "S1", "metric_name": "RMSE", "direction": "lower_is_better", "claim_id": "C_UNVERIFIED"},
            ],
            "idea_argument_trace": [],
            "scientific_checks": [],
        }
        ab = render_ablation_table(ab_pack)
        self.assertEqual([r["verification_status"] for r in ab["rows"]], ["NOT_EVALUATED", "NOT_EVALUATED"])

    def test_not_run_ablation_numbers_and_claim_ledger_do_not_leak_into_body_or_abstract(self):
        from cumcm_lab.paper_agent.equations import EquationRegistry
        from cumcm_lab.paper_agent.evidence_freshness import render_ablation_table
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform
        from cumcm_lab.paper_strategy.abstract_builder import technical_abstract
        from cumcm_lab.paper_strategy.abstract_factsheet import allowed_fact_numbers, fact_sheet_from_ledger
        from cumcm_lab.paper_strategy.claim_ledger import build_claim_ledger

        pack = {
            "user_insight": "采用分步自适应策略。",
            "include_ablation_table": True,
            "experiment_records": [
                {"experiment_id": "EXP_BASE", "question_id": "Q1", "role": "baseline", "is_baseline": True, "scope": "S1", "comparison": "C1", "unit": "s", "result": 58.0, "max_violation": 0.05, "status": "NOT_RUN"},
                {"experiment_id": "EXP_CAND", "question_id": "Q1", "role": "candidate", "is_baseline": False, "scope": "S1", "comparison": "C1", "unit": "s", "result": 42.5, "max_violation": 0.01, "status": "NOT_RUN"},
            ],
            "idea_argument_trace": [],
        }
        table = render_ablation_table(pack)
        self.assertNotIn("58", table["markdown"])
        self.assertNotIn("42.5", table["markdown"])
        self.assertEqual([r["value_display"] for r in table["rows"]], ["待运行", "待运行"])
        self.assertEqual([r["max_violation_display"] for r in table["rows"]], ["—", "—"])

        sections = build_generic_longform(
            insight={"raw_user_insight": pack["user_insight"]},
            formal={},
            numbers={"status": "NOT_RUN", "unrun_metric": 123.45, "nested": {"value": 678.9, "status": "NOT_RUN"}},
            equations=EquationRegistry(),
            pack=pack,
        )
        self.assertNotIn("123.45", sections.get("data", ""))
        self.assertNotIn("678.9", sections.get("data", ""))
        self.assertNotIn("status为NOT_RUN", sections.get("data", ""))
        self.assertNotIn("42.5", sections.get("results", ""))

        question = {
            "question_id": "Q1",
            "status": "NOT_RUN",
            "problem": "优化成本",
            "source_experiment": "EXP_Q1",
            "selected_method": "自适应搜索",
            "baseline_method": "网格搜索",
            "metrics": {"cost": 314.15},
        }
        ledger = build_claim_ledger("Q1", question)
        self.assertTrue(all(c["verification_status"] == "unsupported" for c in ledger["claims"]))
        fs = fact_sheet_from_ledger(problem="优化成本", ledger=ledger, question=question, question_id="Q1")
        self.assertEqual(fs["selection"]["selected_claim_ids"], [])
        self.assertNotIn(314.15, allowed_fact_numbers({"questions": {"Q1": {"status": "NOT_RUN", "result": 314.15}}}))
        tech_abs = technical_abstract("Q1", question, ledger, allow_legacy_unbound=True)
        self.assertNotIn("314.15", tech_abs)


if __name__ == "__main__":
    unittest.main()
