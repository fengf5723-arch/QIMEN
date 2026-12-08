"""Existing host review consumption for source-bound editorial changes.

Semantic reviewer responses below are explicitly simulated test inputs, never
real AI verdicts or scientific author adoption. Production consumers are real.
"""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from cumcm_lab.paper_strategy.abstract_narrative import (
    prepare_abstract, submit_candidate, consume_review, load_current_adoption, REVIEW_DIMENSIONS,
)
from cumcm_lab.paper_agent.longform import assemble_longform
from tests.test_paper_fidelity_closeout import fixture, report


def put(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf-8")
    return path


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def prepare_trace_candidate(root, pack, sections):
    root=Path(root)
    source=put(root/"trace-pack.json",pack)
    materials=put(root/"materials.json",{"trace_pack_path":str(source),"title":"Synthetic trace fixture","keywords":"fixture"})
    run=Path(prepare_abstract(root,materials,"fixture-writer","fixture-reviewer")["run"])
    request=read(run/"request.json")
    response=put(root/"writer.json",{"organization":"fixture editorial rewrite","paragraphs":[
        {"text":sections["abstract"],"source_ids":[u["fact_id"] for u in request["units"]]}]})
    submit_candidate(run,response,"fixture-writer")
    return run


def simulated_review(run):
    request=read(run/"review-request.json")
    return {"input_digest":request["input_digest"],"candidate_digest":request["candidate_digest"],
        "reviewer_id":"fixture-reviewer","decision":"accept","dimensions":{
        k:{"decision":"accept","evidence":"SIMULATED TEST INPUT: exercise consumption; not a real semantic verdict."}
        for k in REVIEW_DIMENSIONS}}


def adopt_fixture(root, pack, sections):
    run=prepare_trace_candidate(root,pack,sections)
    response=put(Path(root)/"review.json",simulated_review(run))
    result=consume_review(run,response,"fixture-reviewer")
    if result["status"]!="ADOPTED":raise AssertionError(result)
    sections["_abstract_host_run"]=str(run)
    return run


class AbstractTraceIntegrationTests(unittest.TestCase):
    def setUp(self):
        from tests.test_collaborative_prose import rewrite
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.pack,self.sections=fixture()
        self.old_receipt=self.sections["_abstract_review"]
        rewrite(self.pack,self.sections,"该两项算例结果为3","该两项算例的结果等于3",sid="abstract")

    def test_real_consumption_does_not_replace_old_receipt(self):
        before=copy.deepcopy(self.sections)
        run=adopt_fixture(self.root,self.pack,self.sections)
        self.assertEqual(self.sections["_abstract_review"],self.old_receipt)
        self.assertTrue(report(self.pack,self.sections)["ARGUMENT_READY"])
        md=assemble_longform(self.sections,figures=[],pack=self.pack)
        self.assertEqual(md.count("只限该算例"),3)
        self.assertNotIn("## 模型局限",md)
        self.assertEqual({k:v for k,v in self.sections.items() if k!="_abstract_host_run"},before)
        self.assertEqual(load_current_adoption(run,pack=self.pack)["candidate"]["text"],self.sections["abstract"])

    def test_pending_or_bare_pass_does_not_assemble(self):
        run=prepare_trace_candidate(self.root,self.pack,self.sections)
        self.sections["_abstract_host_run"]=str(run)
        with self.assertRaises(FileNotFoundError):assemble_longform(self.sections,figures=[],pack=self.pack)
        response=put(self.root/"bare.json",{"passed":True})
        with self.assertRaises(ValueError):consume_review(run,response,"fixture-reviewer")

    def test_source_file_and_in_memory_pack_changes_are_rejected(self):
        run=adopt_fixture(self.root,self.pack,self.sections)
        other=copy.deepcopy(self.pack);other["title"]="another project"
        with self.assertRaisesRegex(ValueError,"HOST_SOURCE_MISMATCH"):
            assemble_longform(self.sections,figures=[],pack=other)
        changed=copy.deepcopy(self.pack);changed["experiment_records"][0]["result"]=99
        put(self.root/"trace-pack.json",changed)
        with self.assertRaisesRegex(ValueError,"INPUT_STALE"):
            load_current_adoption(run,pack=self.pack)

    def test_candidate_and_adopted_text_changes_are_rejected(self):
        run=adopt_fixture(self.root,self.pack,self.sections)
        self.sections["abstract"]+="新断言。"
        with self.assertRaisesRegex(ValueError,"STALE_TEXT"):
            assemble_longform(self.sections,figures=[],pack=self.pack)
        (run/"adopted.md").write_text("changed",encoding="utf-8")
        with self.assertRaisesRegex(ValueError,"ADOPTED_TEXT_CHANGED"):load_current_adoption(run,pack=self.pack)
        candidate=read(run/"candidate.json");candidate["text"]="changed";put(run/"candidate.json",candidate)
        with self.assertRaisesRegex(ValueError,"CURRENT_ADOPTION_REQUIRED"):load_current_adoption(run,pack=self.pack)

    def test_changed_review_decision_or_incomplete_dimension_is_rejected(self):
        run=adopt_fixture(self.root,self.pack,self.sections)
        original=read(run/"adoption.json")
        for mutation in ("decision","dimension","reviewer"):
            receipt=copy.deepcopy(original)
            if mutation=="decision":receipt["review"]["decision"]="reject"
            if mutation=="dimension":del receipt["review"]["dimensions"]["scope"]
            if mutation=="reviewer":receipt["reviewer_id"]="fixture-writer"
            put(run/"adoption.json",receipt)
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):load_current_adoption(run,pack=self.pack)

    def test_ai_accept_cannot_upgrade_boundary(self):
        from tests.test_collaborative_prose import rewrite
        rewrite(self.pack,self.sections,"只限该算例","适用于所有场景",sid="abstract")
        adopt_fixture(self.root,self.pack,self.sections)
        self.assertFalse(report(self.pack,self.sections)["ARGUMENT_READY"])
        with self.assertRaisesRegex(ValueError,"SCIENTIFIC_REWRITE_REQUIRES_REVIEW"):
            assemble_longform(self.sections,figures=[],pack=self.pack)

    def test_implementation_version_change_invalidates_review(self):
        from cumcm_lab.paper_agent.evidence_freshness import claim_context
        # The canonical context includes declared implementation identity.
        run=adopt_fixture(self.root,self.pack,self.sections)
        changed=copy.deepcopy(self.pack)
        changed["idea_argument_trace"][0]["implementation_version"]="new-scientific-code"
        self.assertNotEqual(claim_context(changed,"C1"),claim_context(self.pack,"C1"))
        with self.assertRaisesRegex(ValueError,"HOST_SOURCE_MISMATCH"):
            assemble_longform(self.sections,figures=[],pack=changed)

    def test_stored_source_packet_and_units_cannot_be_tampered(self):
        run=adopt_fixture(self.root,self.pack,self.sections)
        request=read(run/"request.json")
        changed=copy.deepcopy(request);changed["packet"]["canonical_abstract"]="适用于所有场景"
        put(run/"request.json",changed)
        with self.assertRaisesRegex(ValueError,"REQUEST_SOURCE_CHANGED"):load_current_adoption(run,pack=self.pack)
        changed=copy.deepcopy(request);changed["units"][0]["text"]="changed"
        put(run/"request.json",changed)
        with self.assertRaisesRegex(ValueError,"REQUEST_SOURCE_CHANGED"):load_current_adoption(run,pack=self.pack)

    def test_export_adoption_reader_also_rejects_scientific_rewrite(self):
        from tests.test_collaborative_prose import rewrite
        rewrite(self.pack,self.sections,"只限该算例","适用于所有场景",sid="abstract")
        run=adopt_fixture(self.root,self.pack,self.sections)
        with self.assertRaisesRegex(ValueError,"SCIENTIFIC_REWRITE_REQUIRES_REVIEW"):
            load_current_adoption(run)

    def test_review_evidence_edit_invalidates_consumed_response(self):
        run=adopt_fixture(self.root,self.pack,self.sections)
        receipt=read(run/"adoption.json")
        receipt["review"]["dimensions"]["scope"]["evidence"]="changed reason"
        put(run/"adoption.json",receipt)
        with self.assertRaisesRegex(ValueError,"REVIEW_RESPONSE_CHANGED"):load_current_adoption(run,pack=self.pack)

    def test_later_host_review_change_invalidates_paper_review_snapshot(self):
        from cumcm_lab.paper_agent.evidence_freshness import review_subject,review_is_current
        run=adopt_fixture(self.root,self.pack,self.sections)
        put(self.root/"inputs/project-pack.json",self.pack)
        put(self.root/"paper/sections.json",self.sections)
        (self.root/"paper/candidate.md").write_text(assemble_longform(self.sections,figures=[],pack=self.pack),encoding="utf-8")
        review={"subject_snapshot":review_subject(self.root)}
        self.assertTrue(review_is_current(self.root,review))
        receipt=read(run/"adoption.json");receipt["review"]["decision"]="reject"
        put(run/"adoption.json",receipt)
        self.assertFalse(review_is_current(self.root,review))
