"""Real paper handlers and runtime, with no mocked review or final verdict."""
import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from cumcm_lab.agent.cost import CostLedger
from cumcm_lab.agent.planner import CapabilitySpec, Planner
from cumcm_lab.agent.types import Budget, Goal
from cumcm_lab.paper_agent.capabilities import ONE_CLICK_SPECS, paper_invocation_layer, paper_registry
from cumcm_lab.paper_agent.pipeline import OneClickRuntime
from cumcm_lab.paper_agent.insight import freeze_raw_user_insight
from cumcm_lab.paper_agent.longform import assemble_longform
from cumcm_lab.paper_agent.longform_generic import _eq_registry
from cumcm_lab.paper_agent.io import write_json, write_text
from cumcm_lab.paper_agent.writers import write_claim_ledger
from tests.test_paper_fidelity_closeout import fixture

class RevisionRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.pack,self.sections=fixture()

    def prepare(self, *, missing=True, drift=True):
        if missing:self.sections["limitations"]=""
        write_json(self.root/"inputs/project-pack.json",self.pack)
        freeze_raw_user_insight(self.root,insight_id="I",original_text=self.pack["user_insight"])
        write_json(self.root/"insight/formalization.json",self.pack.get("formalization",{}))
        _eq_registry(self.pack).dump(self.root)
        write_claim_ledger(self.root, self.pack.get("numbers", {}),
                           {"raw_user_insight": self.pack["user_insight"]}, pack=self.pack)
        write_json(self.root/"paper/sections.json",self.sections)
        write_json(self.root/"paper/section-plan.json",json.loads(self.sections["_section_contract"]))
        text=assemble_longform(self.sections,figures=[],pack=self.pack)
        write_text(self.root/"paper/candidate.md",text+("\n装配漂移\n" if drift else ""))

    def run_runtime(self, *, max_steps=10):
        registry=paper_registry()
        specs=(CapabilitySpec("review.findings",verification="EVIDENCE_PRESENT"),next(s for s in ONE_CLICK_SPECS if s.capability=="paper.revise"))
        planner=Planner(registry,templates={"repair":specs})
        runtime=OneClickRuntime(goal=Goal("revision-test","repair current bound prose",question_id="synthetic-boundary",required_capabilities=("paper.revise",)),
            registry=registry,invocations=paper_invocation_layer(),planner=planner,ledger=CostLedger(),budget=Budget(max_steps=max_steps),
            step_inputs={s.capability:{"run_dir":str(self.root)} for s in specs},max_replans=0)
        result=runtime.run(template="repair")
        write_json(self.root/"trace.json",result.to_dict())
        export=os.environ.get("QIMEN_REVISION_TRACE_DIR")
        if export:
            dest=Path(export)/self._testMethodName
            if not dest.exists():shutil.copytree(self.root,dest)
        return result

    def test_two_real_rounds_preserve_independent_step_and_unrelated_prose(self):
        original=self.sections.copy();self.prepare()
        result=self.run_runtime()
        self.assertEqual(result.state,"COMPLETED",result.to_dict())
        observations=[o for o in result.observations if o.capability=="paper.revise"]
        self.assertEqual([o.decision for o in observations],["RETRY","CONTINUE"])
        self.assertEqual([o.verified for o in observations],[False,True])
        self.assertEqual(sum(o.capability=="review.findings" for o in result.observations),1)
        self.assertEqual(result.replans,0)
        first=json.loads((self.root/"revisions/r0001.json").read_text(encoding="utf-8"))
        second=json.loads((self.root/"revisions/r0002.json").read_text(encoding="utf-8"))
        self.assertFalse(first["resolved"]);self.assertTrue(second["resolved"])
        self.assertEqual(second["affected_claims"],["C1"])
        current=json.loads((self.root/"paper/sections.json").read_text(encoding="utf-8"))
        self.assertEqual(current,original)
        self.assertFalse((self.root/"revisions/r0003.json").exists())

    def test_missing_source_identity_stops_without_human_or_retry(self):
        units=json.loads(self.sections["_content_provenance"])
        next(u for u in units if u["section"]=="limitations")["source_sha256"]="0"*64
        self.sections["_content_provenance"]=json.dumps(units,ensure_ascii=False)
        self.prepare(drift=False)
        result=self.run_runtime()
        self.assertEqual(result.state,"BLOCKED",result.to_dict())
        self.assertEqual(result.stop_reason,"REVISION_EVIDENCE_REQUIRED")
        self.assertEqual(result.human_required,[])
        self.assertNotIn("paper.revise",result.completed_steps)
        self.assertEqual(len([o for o in result.observations if o.capability=="paper.revise"]),1)

    def test_budget_after_first_progress_does_not_ask_for_author(self):
        self.prepare();result=self.run_runtime(max_steps=2)
        self.assertEqual(result.state,"BLOCKED")
        self.assertIn("BUDGET",result.stop_reason)
        self.assertEqual(result.human_required,[])
        self.assertNotIn("paper.revise",result.completed_steps)
        self.assertTrue((self.root/"revisions/r0001.json").exists())
        self.assertFalse((self.root/"revisions/r0002.json").exists())

    def test_nonempty_authored_boundary_is_not_overwritten(self):
        self.sections["limitations"]="作者另写的边界，需要审阅。"
        self.prepare(missing=False,drift=False)
        result=self.run_runtime()
        self.assertEqual(result.state,"BLOCKED")
        self.assertNotIn("paper.revise",result.completed_steps)
        current=json.loads((self.root/"paper/sections.json").read_text(encoding="utf-8"))
        self.assertEqual(current["limitations"],self.sections["limitations"])

    def test_no_progress_and_no_repairer_stop_without_second_attempt(self):
        self.prepare(missing=False,drift=False)
        write_json(self.root/"figures/figure-index.json",{"figures":[{"id":"unlinked_figure","path":"missing.png"}]})
        result=self.run_runtime()
        self.assertEqual(result.state,"BLOCKED",result.to_dict())
        self.assertEqual(result.stop_reason,"REVISION_NO_PROGRESS")
        self.assertNotIn("paper.revise",result.completed_steps)
        self.assertFalse((self.root/"revisions/r0002.json").exists())

    def test_progress_without_remaining_repairer_does_not_loop(self):
        self.prepare(missing=False,drift=True)
        write_json(self.root/"figures/figure-index.json",{"figures":[{"id":"unlinked_figure","path":"missing.png"}]})
        result=self.run_runtime()
        self.assertEqual(result.state,"BLOCKED",result.to_dict())
        self.assertEqual(result.stop_reason,"REVISION_NO_IMPLEMENTED_REPAIR")
        self.assertFalse((self.root/"revisions/r0002.json").exists())

    def test_stale_review_cannot_reassemble_new_author_text(self):
        from cumcm_lab.agent.invocation import CapabilityRequest
        from cumcm_lab.paper_agent.capabilities import handle_review, handle_revise
        self.prepare()
        request=CapabilityRequest(capability="paper.revise",step_id="paper.revise",inputs={"run_dir":str(self.root)})
        handle_review(request)
        candidate=self.root/"paper/candidate.md";candidate.write_text("新作者正文，不得覆盖。",encoding="utf-8")
        before=candidate.read_bytes();result=handle_revise(request)
        self.assertEqual(result["status"],"INVALID_EVIDENCE")
        self.assertEqual(result["error"],"REVISION_REVIEW_STALE")
        self.assertEqual(candidate.read_bytes(),before)
        self.assertFalse((self.root/"revisions/r0001.json").exists())

    def test_malformed_boundary_pointer_is_not_repairable(self):
        from cumcm_lab.paper_agent.review import restorable_boundary
        self.sections["limitations"]=""
        units=json.loads(self.sections["_content_provenance"])
        next(u for u in units if u["section"]=="limitations")["pointer"]="pack/idea_argument_trace/999/failure_or_limit"
        self.sections["_content_provenance"]=json.dumps(units)
        self.assertIsNone(restorable_boundary(self.pack,self.sections))

    def test_relative_figure_resource_uses_same_paths_for_review_and_assembly(self):
        from cumcm_lab.agent.invocation import CapabilityRequest
        from cumcm_lab.paper_agent.material import load_figures
        from cumcm_lab.paper_agent.capabilities import handle_review
        self.prepare(missing=False,drift=False)
        write_text(self.root/"figures/diagram.svg","<svg xmlns=\"http://www.w3.org/2000/svg\"/>")
        write_json(self.root/"figures/figure-index.json",{"figures":[{"id":"fig1","path":"figures/diagram.svg","supports_claim":"C1","status":"VERIFIED"}]})
        figures=load_figures(self.root)
        write_text(self.root/"paper/candidate.md",assemble_longform(self.sections,figures=figures,pack=self.pack))
        handle_review(CapabilityRequest(capability="review.findings",step_id="review.findings",inputs={"run_dir":str(self.root)}))
        review=json.loads((self.root/"reviews/review.json").read_text(encoding="utf-8"))
        self.assertNotIn("PAPER_SECTION_ASSEMBLY_MISMATCH",[f["code"] for f in review["findings"]])

    def test_stopped_medium_finding_stays_draft_even_if_high_gate_passed(self):
        from cumcm_lab.paper_agent.pipeline import classify_paper_level
        from cumcm_lab.paper_agent.evidence_freshness import review_subject
        self.prepare(missing=False,drift=False)
        write_json(self.root/"reviews/review.json",dict(passed=True,math_ok=True,numeric_ok=True,evidence_ok=True,
            findings=[{"code":"FIGURE_CAPTION_MISSING","severity":"medium"}],subject_snapshot=review_subject(self.root)))
        self.assertEqual(classify_paper_level(self.root,"BLOCKED",{}),"DRAFT_READY")


class CandidateOutputPathTests(unittest.TestCase):
    def test_renderer_evidence_selects_existing_formal_or_fallback_output(self):
        from cumcm_lab.paper_agent.pipeline import _candidate_output_path
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);(root/"paper").mkdir()
            for name in ("main.pdf", "final.pdf"):
                target=root/"paper"/name;target.write_bytes(b"%PDF-synthetic-path-test")
                self.assertEqual(_candidate_output_path(root,{"evidence":[{"id":"pdf","path":"paper/"+name}]},"pdf"),str(target))
            self.assertIsNone(_candidate_output_path(root,{"status":"ERROR"},"pdf"))
            self.assertIsNone(_candidate_output_path(root,{"evidence":[{"id":"pdf","path":"paper/missing.pdf"}]},"pdf"))
