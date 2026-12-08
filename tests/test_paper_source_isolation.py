"""Historical templates cannot become current user input or certified results."""
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from cumcm_lab.paper_agent.extract import snapshot_btask_inputs,load_certified_numbers,USER_INSIGHT,UNCERTIFIED
from cumcm_lab.paper_agent.writers import write_claim_ledger
from cumcm_lab.paper_agent.capabilities import handle_problem_structure,handle_insight_freeze

class PaperSourceIsolationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.env=patch.dict(os.environ,{"QIMEN_B_TASK_INDEX":""});self.env.start();self.addCleanup(self.env.stop)

    def test_missing_inputs_never_invent_user_or_practice_results(self):
        index=snapshot_btask_inputs(self.root)
        self.assertEqual(index["insight_text"],"")
        self.assertEqual(index["counts"][USER_INSIGHT],0)
        numbers=load_certified_numbers(self.root)
        for key in ("q3_practice_pooled","q3_practice_equal_weight","q3_practice_n"):
            self.assertIsNone(numbers[key])
        self.assertIn("q3_practice",numbers["missing"])
        claims=write_claim_ledger(self.root,numbers,{},pack={"problem_type":"cumcm-2026-b"})["claims"]
        self.assertEqual(next(c for c in claims if c["claim_id"]=="Q3-C-PRACTICE")["status"],"MISSING")
        with self.assertRaisesRegex(ValueError,"RAW_USER_INSIGHT_REQUIRED"):
            handle_insight_freeze(SimpleNamespace(inputs={"run_dir":str(self.root)},capability="insight.freeze"))

    def test_supplied_current_text_preserved_and_template_not_ground_truth(self):
        original="我的新题思路，与旧例不同。"
        index=snapshot_btask_inputs(self.root,user_insight=original)
        self.assertEqual(index["insight_text"],original)
        self.assertEqual(index["counts"][USER_INSIGHT],1)
        facts=next(r for r in index["catalog"] if str(r.get("dest","")).endswith("structured-facts.json"))
        self.assertEqual(facts["classification"],UNCERTIFIED)

    def test_historical_notes_do_not_supply_current_author_input(self):
        old=self.root/"old.md";old.write_text("historical mixed author/AI notes",encoding="utf-8")
        config=self.root/"index.json";config.write_text(json.dumps({"geometry_insight":str(old)}),encoding="utf-8")
        with patch.dict(os.environ,{"QIMEN_B_TASK_INDEX":str(config)}):index=snapshot_btask_inputs(self.root/"run")
        self.assertEqual(index["insight_text"],"")
        self.assertEqual(index["counts"][USER_INSIGHT],0)
        self.assertEqual(next(r for r in index["catalog"] if r.get("source")==str(old))["classification"],UNCERTIFIED)

    def test_numeric_presence_does_not_certify_legacy_claim(self):
        claims=write_claim_ledger(self.root,{"q1_cases":207,"q3_seed0_pooled_sec_per_source":123,"q3_practice_pooled":456,"q3_practice_n":9},{},pack={"problem_type":"cumcm-2026-b"})["claims"]
        for cid in ("Q1-C04","Q3-C-OFFLINE","Q3-C-PRACTICE"):
            self.assertEqual(next(c for c in claims if c["claim_id"]==cid)["status"],"UNCERTIFIED")
        self.assertIn("n=9",next(c for c in claims if c["claim_id"]=="Q3-C-PRACTICE")["statement"])

    def test_pack_problem_source_is_snapshotted_without_becoming_authority(self):
        problem=self.root/"problem.txt";problem.write_text("supplied original text",encoding="utf-8")
        run=self.root/"run"
        handle_problem_structure(SimpleNamespace(inputs={"run_dir":str(run),"pack":{"problem_type":"cumcm-2026-b","problem_source":str(problem)},"insight_text":"current idea"},capability="problem.structure"))
        self.assertEqual((run/"inputs/problem/problem.txt").read_text(encoding="utf-8"),"supplied original text")
        self.assertEqual(json.loads((run/"inputs/INPUT_INDEX.json").read_text(encoding="utf-8"))["insight_text"],"current idea")

    def test_drop_certified_cannot_escape_snapshot_folder(self):
        sentinel=self.root/"keep.txt";sentinel.write_text("retain",encoding="utf-8")
        for name in ("../keep.txt","..\\keep.txt",str(sentinel)):
            with self.subTest(name=name),self.assertRaisesRegex(ValueError,"INVALID_DROP_CERTIFIED_NAME"):
                handle_problem_structure(SimpleNamespace(inputs={"run_dir":str(self.root/"run"),"pack":{"problem_type":"cumcm-2026-b"},"drop_certified":[name]},capability="problem.structure"))
        self.assertEqual(sentinel.read_text(encoding="utf-8"),"retain")

    def test_existing_generic_claim_alias_keeps_independent_verification(self):
        from tests.test_paper_fidelity_closeout import fixture
        from cumcm_lab.paper_agent.evidence_freshness import claim_context,fingerprint,digest
        from tests.test_paper_fidelity import weighted,hand_two
        from cumcm_lab.paper_agent.fidelity import run_independent_check
        pack,_=fixture();trace=pack["idea_argument_trace"][0];del trace["claim_id"]
        trace["author_confirmation"]["subject_sha256"]=digest({k:trace.get(k) for k in ("claim_id","claim","formalization","failure_or_limit","adoption_status")})
        trace["author_confirmation"]["context_sha256"]=fingerprint(claim_context(pack,"C1"))
        pack["scientific_checks"]=[run_independent_check(claim_id="C1",kind="HAND_CALC_SMALL_CASE",production=weighted,verifier=hand_two,inputs={"values":[2,4],"weights":[.5,.5]},scientific_context=claim_context(pack,"C1"))]
        claim=write_claim_ledger(self.root,{}, {},pack=pack)["claims"][0]
        self.assertEqual(claim["status"],"VERIFIED")
        self.assertTrue(claim["author_confirmed"])

    def test_legacy_results_do_not_invent_success_or_sample_size(self):
        from cumcm_lab.paper_agent.longform import build_longform
        from cumcm_lab.paper_agent.equations import default_b_task_registry
        pack = {
            "problem_type": "cumcm-2026-b", "fixture_kind": "synthetic/test",
            "symbols": [{"symbol": "x", "meaning": "平面点横坐标"},
                        {"symbol": "y", "meaning": "平面点纵坐标"}],
            "equations": [{"id": "eq-distance", "symbols": ["x", "y"],
                "expression": "x**2+y**2", "derivation": {
                    "premises": ["x、y为实数；只核对欧氏距离平方的代数变形"],
                    "domain": {"x": ["real"], "y": ["real"]},
                    "input": "x*x+y*y", "rule": "algebraic_equivalence",
                    "depends_on": [], "checks": [{"x": 3, "y": 4}, {"x": -3, "y": 4}]}}],
        }
        for generated in ({}, {"covers_1000":False,"worst_nearest_m":1200,"analytic_h_a":1250}):
            sections=build_longform(insight={},formal={},numbers={},
                equations=default_b_task_registry(),pack=pack,
                generated=generated)
            text="\n".join(sections.values())
            for invented in ("18 个", "三局", "n=3", "组通过", "判定为真", "覆盖实验支持"):
                self.assertNotIn(invented,text)
            self.assertIn("eq-distance", sections["model"])
            self.assertNotIn("eq:skeleton", sections["model"])
            self.assertIn("尚无经过验证的答案", sections["conclusion"])
            for value in ("1200", "1250", "1123"):
                self.assertNotIn(value, sections["results"])
