"""Revision history and per-finding outcomes must reflect actual work."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from cumcm_lab.paper_agent import review as module
from cumcm_lab.paper_agent import capabilities

class RevisionRecordTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.sections = {"abstract": "原摘要", "analysis": "保留作者分析", "solve": "保留推导"}
        self.findings = [
            {"code": "ABSTRACT_MISSING_NUMBER", "severity": "medium", "detail": "missing"},
            {"code": "FIGURE_UNCITED", "severity": "medium", "detail": "fig1"},
        ]
        self.assemble = patch.object(module, "assemble_longform", side_effect=lambda sections, **kw: "\n".join(sections.values()))
        self.assemble.start()
        self.addCleanup(self.assemble.stop)

    def revise(self, **kwargs):
        args = dict(sections=self.sections, review={"findings": self.findings}, numbers={"q3_seed0_pooled_sec_per_source": 2.0}, insight={}, formal={}, figures=[], equations={})
        args.update(kwargs)
        return module.revise_bounded(self.root, **args)

    def test_only_applied_finding_gets_change_and_location(self):
        result = self.revise()
        applied, untouched = result["report"]["log"]
        self.assertEqual(applied["change"], "applied")
        self.assertEqual(applied["affected_section"], "abstract")
        self.assertEqual(untouched["change"], "none")
        self.assertIsNone(untouched["affected_claim"])
        self.assertEqual(applied["verification"], "pending_review")
        self.assertEqual(result["sections"]["analysis"], self.sections["analysis"])

    def test_input_sections_are_not_mutated(self):
        self.revise()
        self.assertEqual(self.sections["abstract"], "原摘要")

    def test_consecutive_rounds_keep_prior_bytes(self):
        first = self.revise()
        path = self.root / "revisions/r0001.json"
        before = path.read_bytes()
        second = self.revise(sections=first["sections"], review={"findings": []})
        self.assertEqual(second["report"]["round"], 2)
        self.assertEqual(path.read_bytes(), before)

    def test_explicit_round_cannot_overwrite_history(self):
        self.revise()
        with self.assertRaises(FileExistsError):
            self.revise(round_index=1)

    def test_automatic_budget_stop_does_not_change_candidate(self):
        for _ in range(module.MAX_REVISION_ROUNDS):
            self.revise(review={"findings": []})
        candidate = self.root / "paper/candidate.md"
        before = candidate.read_bytes()
        result = self.revise()
        self.assertEqual(result["report"]["stop_reason"], "REVISION_BUDGET")
        self.assertEqual(result["report"]["needs_human"], [])
        self.assertEqual(candidate.read_bytes(), before)

    def test_frozen_abstract_cancels_attempted_edit(self):
        (self.root / "paper").mkdir()
        (self.root / "paper/abstract-final.md").write_text("冻结摘要", encoding="utf-8")
        result = self.revise()
        self.assertEqual(result["sections"], self.sections)
        self.assertFalse(result["report"]["changed"])
        self.assertEqual(result["report"]["log"][0]["change"], "none")
        self.assertEqual(result["report"]["affected_claims"], [])

    def call_handler(self, remaining, *, pack=None):
        (self.root / "paper").mkdir(exist_ok=True)
        (self.root / "reviews").mkdir(exist_ok=True)
        (self.root / "paper/sections.json").write_text(json.dumps(self.sections), encoding="utf-8")
        from cumcm_lab.paper_agent.evidence_freshness import review_subject
        (self.root / "reviews/review.json").write_text(json.dumps({"findings": self.findings, "subject_snapshot": review_subject(self.root)}), encoding="utf-8")
        aux=dict(numbers={"q3_seed0_pooled_sec_per_source": 2.0}, insight={}, formal={}, figures=[], equations=SimpleNamespace(to_dict=lambda: {}), literature={}, robustness={}, generated={}, pack=pack or {})
        def rereview(request):
            (self.root / "reviews/review.json").write_text(json.dumps({"findings": remaining, "passed": not remaining}),encoding="utf-8")
            return {"status": "PARTIAL" if remaining else "SUCCESS"}
        with patch.object(capabilities,"_aux",return_value=aux), patch.object(capabilities,"write_section_index"), patch.object(capabilities,"handle_review",side_effect=rereview):
            return capabilities.handle_revise(SimpleNamespace(inputs={"run_dir":str(self.root)},step_id="paper.revise",capability="paper.revise"))

    def test_rereview_distinguishes_resolved_and_unresolved(self):
        result = self.call_handler([self.findings[1]])
        report = json.loads((self.root / "revisions/r0001.json").read_text())
        self.assertEqual([r["verification"] for r in report["log"]], ["resolved", "unresolved"])
        self.assertEqual(result["status"], "PARTIAL")

    def test_applied_edit_is_not_resolution_when_finding_remains(self):
        self.call_handler(self.findings)
        report = json.loads((self.root / "revisions/r0001.json").read_text())
        self.assertEqual(report["log"][0]["change"], "applied")
        self.assertEqual(report["log"][0]["verification"], "unresolved")

    def test_author_decision_remains_required(self):
        self.findings=[{"code":"OPTIMALITY_OVERCLAIM","severity":"high","detail":"unproved"}]
        for ptype in ("cumcm-2026-b", "generic"):
            self.assertEqual(self.call_handler(self.findings, pack={"problem_type":ptype})["status"], "NEEDS_HUMAN")


    def test_evidence_error_never_becomes_author_decision(self):
        self.findings=[{"code":"SOURCE_BINDING_MISMATCH","severity":"high","detail":"hash changed"}]
        for ptype in ("cumcm-2026-b", "generic"):
            result=self.call_handler(self.findings,pack={"problem_type":ptype})
            self.assertEqual(result["status"],"INVALID_EVIDENCE")
            self.assertEqual(result["error"],"REVISION_EVIDENCE_REQUIRED")

    def test_resolved_author_finding_does_not_request_again(self):
        self.findings=[{"code":"OPTIMALITY_OVERCLAIM","severity":"high","detail":"unproved"}]
        self.assertEqual(self.call_handler([])["status"],"SUCCESS")

    def test_unknown_scientific_finding_is_not_auto_edited_or_approved(self):
        result=self.revise(review={"findings":[{"code":"UNIMPLEMENTED_SCIENCE","severity":"high","detail":"unknown"}]})
        self.assertEqual(result["sections"],self.sections)
        self.assertEqual(result["report"]["needs_human"],[])
        self.assertEqual(result["report"]["log"][0]["disposition"],"NO_IMPLEMENTED_REPAIR")

    def test_handler_keeps_continuous_rounds(self):
        self.call_handler(self.findings)
        self.call_handler(self.findings)
        self.assertTrue((self.root / "revisions/r0002.json").is_file())

if __name__ == "__main__":
    unittest.main()
