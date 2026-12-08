"""Negative and end-to-end tests for section and review evidence boundaries."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from cumcm_lab.paper_agent.evidence_freshness import claim_context, review_subject, review_is_current
from cumcm_lab.paper_agent.fidelity import argument_report, run_independent_check
from cumcm_lab.paper_agent.longform import assemble_longform, build_longform
from cumcm_lab.paper_agent.longform_generic import _eq_registry
from cumcm_lab.paper_agent.review import review_paper
from cumcm_lab.paper_agent.pipeline import classify_paper_level
from cumcm_lab.paper_agent.capabilities import handle_delivery
from cumcm_lab.paper_agent.incremental_cache import DEPENDENCIES
from cumcm_lab.agent.efficiency import invalidated_nodes
from tests.test_paper_fidelity import build, weighted, hand_two, confirm_and_check
from tests.test_paper_fidelity_closeout import fixture, report


def rebuild(p):
    return build_longform(insight={"raw_user_insight": p["user_insight"]}, formal={}, numbers=p.get("numbers", {}), equations=_eq_registry(p), pack=p)


class ReviewImprovementTests(unittest.TestCase):
    def test_plan_precedes_prose_and_missing_obligation_blocks(self):
        p,s=fixture()
        self.assertTrue(report(p,s)["ARGUMENT_READY"])
        s["limitations"]="missing"
        result=report(p,s)
        self.assertFalse(result["ARGUMENT_READY"])
        self.assertIn("SECTION_OBLIGATION_MISSING",[r["code"] for r in result["findings"]])

    def test_contract_cannot_be_dropped(self):
        p,s=fixture(); del s["_section_contract"]
        self.assertFalse(report(p,s)["ARGUMENT_READY"])

    def test_empty_analyses_are_gaps_not_completed_chapters(self):
        p,s=build(); md=assemble_longform(s,figures=[],pack=p)
        self.assertNotIn("## 灵敏度分析",md)
        self.assertNotIn("## 稳健性分析",md)
        self.assertIn("待补材料",md)

    def test_long_duplicate_paragraph_is_detected(self):
        p,s=fixture(); s["data"]=s["solve"]="Repeated sourced argument. "*12
        self.assertIn("SECTION_REPEATED_PARAGRAPH",[r["code"] for r in report(p,s)["findings"]])

    def test_counterevidence_invalidates_only_related_claims_without_running_experiments(self):
        p,s=fixture()
        other=copy.deepcopy(p["idea_argument_trace"][0]);other.update(idea_id="A2",claim_id="C2",paper_sentence_or_claim_id="C2",claim="Second bounded result",paper_section="model",experiment_id="EXP2")
        p["idea_argument_trace"].append(other)
        p["experiment_records"].append({"experiment_id":"EXP2","result":3})
        p["formalization"]["mathematical_translation"]=other["claim"]
        p["scientific_checks"].append(run_independent_check(claim_id="C2",kind="HAND_CALC_SMALL_CASE",production=weighted,verifier=hand_two,inputs={"values":[2,4],"weights":[.5,.5]}))
        confirm_and_check(p,"C2")
        s=rebuild(p); before=copy.deepcopy(p["experiment_records"])
        self.assertTrue(report(p,s)["ARGUMENT_READY"])
        p["counterevidence"]=[{"claim_id":"C1","experiment_id":"NEG1","result":"worse"}]
        with patch("cumcm_lab.paper_agent.capabilities.handle_experiments",side_effect=AssertionError("No experiment rerun"),create=True):
            result=report(p,s)
        self.assertEqual(result["stale_claims"],["C1"])
        rows={r["claim_id"]:r for r in result["IDEA_ARGUMENT_TRACE"]}
        self.assertTrue(rows["C2"]["contribution_ready"])
        self.assertFalse(rows["C1"]["contribution_ready"])
        self.assertEqual(p["experiment_records"],before)
        self.assertIn("abstract",result["stale_artifacts"])
        self.assertFalse(report(p,rebuild(p))["ARGUMENT_READY"],"Rewriting cannot erase counterevidence")

    def test_negative_scenario_and_premise_change(self):
        p,s=fixture(); p["experiment_records"].append({"experiment_id":"NEG","claim_ids":["C1"],"supports_claim":False,"result":0})
        self.assertFalse(report(p,s)["ARGUMENT_READY"])
        p,s=fixture(); p["formalization"]["assumptions"]=[{"source":"problem","scope":"fixed radius","impact":"geometry"}]
        result=report(p,rebuild(p))
        self.assertIn("SCIENTIFIC_CHECK_CONTEXT_UNBOUND",[r["code"] for r in result["findings"]])
        p,s=fixture(); p["formalization"]["assumptions"]=[{"source":"problem","scope":"fixed radius","impact":"geometry"}]
        confirm_and_check(p);s=rebuild(p)
        self.assertTrue(report(p,s)["ARGUMENT_READY"],report(p,s)["findings"])
        p["formalization"]["assumptions"][0]["scope"]="variable radius"
        self.assertFalse(report(p,rebuild(p))["ARGUMENT_READY"])

    def test_theoretical_contribution_does_not_require_performance_ablation(self):
        p,s=fixture();p["idea_argument_trace"][0].update(claim_mode="PROOF",evidence_mode="ANALYTIC",experiment_id=None,result=None)
        p["experiment_records"]=[]
        r=report(p,rebuild(p))
        self.assertFalse(r["ARGUMENT_READY"], "A scalar check is not a theoretical proof")
        self.assertNotIn("experiment_result_binding", str(r["findings"]))
        self.assertIn("NUMERIC_IS_NOT_PROOF", str(r["findings"]))

    def test_dependency_closure_has_no_backward_experiment_rerun(self):
        for change in ("counterevidence","premises"):
            nodes=invalidated_nodes(DEPENDENCIES,{change})
            self.assertIn("review",nodes);self.assertIn("abstract",nodes)
            self.assertNotIn("experiment",nodes)

    def test_review_receipt_and_self_check_label_through_real_review(self):
        p,s=fixture();md=assemble_longform(s,figures=[],pack=p)
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            for folder in ("paper","inputs"):(root/folder).mkdir()
            (root/"inputs/project-pack.json").write_text(json.dumps(p),encoding="utf-8")
            (root/"paper/sections.json").write_text(json.dumps(s),encoding="utf-8")
            (root/"paper/candidate.md").write_text(md,encoding="utf-8")
            result=review_paper(root,markdown=md,sections=s,numbers={},insight={"raw_user_insight":p["user_insight"]})
            self.assertTrue(review_is_current(root,result))
            self.assertEqual(result["review_provenance"]["kind"],"AUTHOR_SELF_CHECK")
            self.assertEqual(result["review_provenance"]["independent_peer_review"],"NOT_EVALUATED")
            self.assertNotIn("PAPER_TOO_SHORT",[f["code"] for f in result["findings"]])
            (root/"paper/candidate.md").write_text(md+" changed",encoding="utf-8")
            self.assertFalse(review_is_current(root,result))
            self.assertEqual(classify_paper_level(root,"COMPLETED",{"delivery.staging":"approved"}),"DRAFT_READY")
            with patch("cumcm_lab.paper_agent.capabilities.stage_final_package",side_effect=AssertionError("Must not stage")):
                (root/"paper/render-report.json").write_text("{}")
                blocked=handle_delivery(SimpleNamespace(inputs={"run_dir":str(root)}))
            self.assertEqual(blocked["status"],"INVALID_EVIDENCE")

    def test_generic_section_index_uses_own_claims(self):
        from cumcm_lab.paper_agent.longform import write_section_index
        p,s=fixture()
        with tempfile.TemporaryDirectory() as d:
            path=write_section_index(Path(d),s,equations={"equations":[]},figures=[])
            data=json.loads(path.read_text(encoding="utf-8"))
            row=next(r for r in data["sections"] if r["section_id"]=="analysis")
            self.assertEqual(row["claims"],["C1"])
            self.assertNotIn("Q3-C-OFFLINE",json.dumps(data))

    def test_evidence_file_and_legacy_review_invalidated(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);(root/"inputs").mkdir()
            review={"passed":True,"subject_snapshot":review_subject(root)}
            self.assertTrue(review_is_current(root,review))
            (root/"inputs/new-counterevidence.json").write_text("{}")
            self.assertFalse(review_is_current(root,review))
            self.assertFalse(review_is_current(root,{"passed":True}))


if __name__ == "__main__": unittest.main()
