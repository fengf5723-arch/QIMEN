"""Technical blockers and scientific decisions have different dispositions."""
import tempfile
import unittest
from pathlib import Path
from cumcm_lab.paper_agent.review import review_paper, finding_disposition

class RevisionDispositionTests(unittest.TestCase):
    def findings(self, text):
        with tempfile.TemporaryDirectory() as tmp:
            r=review_paper(Path(tmp),markdown=text,sections={"abstract":text},numbers={},insight={})
            return [f for f in r["findings"] if f["code"]=="OPTIMALITY_OVERCLAIM"]

    def test_scoped_negative_optimality_is_not_author_block(self):
        self.assertEqual(self.findings("文献仅支撑方法背景，不支撑问题三最优性。"),[])

    def test_negative_clause_does_not_hide_positive_claim(self):
        for text in ("不支撑问题三最优性，但是本算法全局最优。", "不保证时效，算法是全局最优。"):
            with self.subTest(text=text):
                self.assertTrue(self.findings(text))

    def test_only_specific_missing_author_confirmation_requests_author(self):
        f={"code":"ARGUMENT_TRACE_INCOMPLETE","severity":"high"}
        self.assertEqual(finding_disposition({**f,"detail":"I1:source,experiment_result_binding"}),"EVIDENCE_REQUIRED")
        self.assertEqual(finding_disposition({**f,"detail":"I1:author_confirmation"}),"AUTHOR_DECISION")

    def test_author_decision_reused_only_for_unchanged_subject_and_evidence(self):
        import copy
        from tests.test_paper_fidelity_closeout import fixture
        from cumcm_lab.paper_agent.evidence_freshness import adoption_confirmed
        pack,_=fixture();trace=pack["idea_argument_trace"][0]
        self.assertTrue(adoption_confirmed(trace,pack=pack))
        moved=copy.deepcopy(pack);moved["idea_argument_trace"][0]["paper_section"]="results"
        self.assertTrue(adoption_confirmed(moved["idea_argument_trace"][0],pack=moved))
        for field in ("claim", "result", "failure_or_limit"):
            changed=copy.deepcopy(pack);changed["idea_argument_trace"][0][field]="changed"
            self.assertFalse(adoption_confirmed(changed["idea_argument_trace"][0],pack=changed))
        changed=copy.deepcopy(pack);changed["experiment_records"][0]["result"]=99
        self.assertFalse(adoption_confirmed(changed["idea_argument_trace"][0],pack=changed))
        legacy=copy.deepcopy(pack);del legacy["idea_argument_trace"][0]["author_confirmation"]["context_sha256"]
        self.assertFalse(adoption_confirmed(legacy["idea_argument_trace"][0],pack=legacy))

    def test_author_confirmation_accepts_existing_trace_identity_alias(self):
        from tests.test_paper_fidelity_closeout import fixture
        from cumcm_lab.paper_agent.evidence_freshness import adoption_confirmed, claim_context, fingerprint, digest
        pack,_=fixture();trace=pack["idea_argument_trace"][0]
        del trace["claim_id"]
        subject={k:trace.get(k) for k in ("claim_id","claim","formalization","failure_or_limit","adoption_status")}
        trace["author_confirmation"].update(subject_sha256=digest(subject),context_sha256=fingerprint(claim_context(pack,"C1")))
        self.assertTrue(adoption_confirmed(trace,pack=pack))
        pack["experiment_records"][0]["result"]=99
        self.assertFalse(adoption_confirmed(trace,pack=pack))
