"""Candidate invariants; isolated synthetic fixtures, no installed plugin writes."""
from __future__ import annotations
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from cumcm_lab.paper_strategy import fast_draft as fd

REQUEST = {"explicit_fast_draft": True, "instruction_ref": "synthetic-user-turn", "task_scope": "synthetic competition paper"}


def resolve(project: Path, index: dict, selected: list[str] | None = None) -> dict:
    keys = selected or index["block_order"]
    plan = fd.plan_update(project, index["draft_id"], index["revision"], {}, keys)
    changes = {k: {"base_sha256": index["blocks"][k]["content_sha256"], "content": "合成验收内容，仅用于接口测试。",
                   "status": "resolved", "placeholders": []} for k in keys}
    return fd.apply_update(project, index["draft_id"], plan, changes)


def review(project: Path, index: dict) -> dict:
    folder = fd.draft_root(project, index["draft_id"]) / "revisions" / f"r{index['revision']:04d}"
    path = fd.draft_root(project, index["draft_id"]) / "reviews" / ("review-" + fd.uuid.uuid4().hex + ".json")
    fd.exclusive(path, fd.encoded({"assembled_sha256": fd.stamp(project, folder / "assembled.tex")["sha256"],
                                  "blocking": [], "semantic_review_passed": True, "checked_blocks": index["block_order"]}))
    return fd.stamp(project, path)


class FastDraftTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.project = Path(self.tmp.name)
        self.index = fd.create_draft(self.project, "paper", REQUEST, ["Q1", "Q2"])

    def test_explicit_only_and_no_state(self):
        with self.assertRaisesRegex(ValueError, "EXPLICIT"):
            fd.create_draft(self.project, "ordinary", {}, ["Q1"])
        self.assertFalse((self.project / "paper/candidates/ordinary").exists())
        self.assertFalse((self.project / "state").exists())
        self.assertEqual(len(self.index["blocks"]), 12)

    def test_partial_progress_and_unrelated_hash(self):
        new = resolve(self.project, self.index, ["Q1.method"])
        self.assertEqual(new["blocks"]["Q2.result"], self.index["blocks"]["Q2.result"])
        report = fd.validate_candidate(self.project, "paper", new["revision"])
        self.assertFalse(report["passed"])
        self.assertNotIn("UNRESOLVED_BLOCK:Q1.method", report["findings"])

    def test_missing_placeholder_registration_is_blocked(self):
        index = resolve(self.project, self.index)
        plan = fd.plan_update(self.project, "paper", 2, {}, ["abstract"])
        new = fd.apply_update(self.project, "paper", plan, {"abstract": {"base_sha256": index["blocks"]["abstract"]["content_sha256"], "content": "TODO"}})
        self.assertFalse(fd.validate_candidate(self.project, "paper", new["revision"])["passed"])

    def test_unbound_number_and_unknown_macro(self):
        for text in ("accuracy 0.95", r"\input{private}", r"\def\x{a}", r"\begin{filecontents}{a}x\end{filecontents}"):
            self.assertTrue(fd.text_findings(text))

    def test_conflict_preserves_external_edit(self):
        plan = fd.plan_update(self.project, "paper", 1, {}, ["abstract"])
        file = self.project / "paper/candidates/paper/revisions/r0001/blocks/abstract.tex"
        file.write_text("user edit", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "CONFLICT"):
            fd.apply_update(self.project, "paper", plan, {})
        self.assertEqual(file.read_text(), "user edit")

    def test_plan_outside_scope_and_newer_revision(self):
        plan = fd.plan_update(self.project, "paper", 1, {}, ["abstract"])
        with self.assertRaisesRegex(ValueError, "OUTSIDE"):
            fd.apply_update(self.project, "paper", plan, {"conclusion": {}})
        resolve(self.project, self.index)
        with self.assertRaisesRegex(ValueError, "NEWER"):
            fd.apply_update(self.project, "paper", plan, {"abstract": {"base_sha256": self.index["blocks"]["abstract"]["content_sha256"], "content": "new"}})

    def test_unchanged_update_idempotent(self):
        index = resolve(self.project, self.index)
        plan = fd.plan_update(self.project, "paper", 2, {}, ["abstract"])
        self.assertEqual(fd.apply_update(self.project, "paper", plan, {}), index)

    def test_path_escape_and_future_version(self):
        for path in ("../secret", "C:/secret", "a/../../secret", "a\\b"):
            with self.assertRaises(ValueError):
                fd.safe(self.project, path)
        future = copy.deepcopy(self.index); future["schema_version"] = 999
        with self.assertRaises(Exception):
            fd.schema("paper-draft-index.schema.json", future)

    def test_handoff_creation_and_verifications_immutable(self):
        index = resolve(self.project, self.index)
        with patch.object(fd, "_formal_checks", return_value={"unit_fixture": True}):
            result = fd.check_formal_handoff(self.project, "paper", 2, review(self.project, index))
            path = fd.safe(self.project, result["manifest"]["path"])
            manifest = fd.read(path)
            payload = manifest["producer_payload"]
            creation = fd.safe(self.project, payload["creation_verification_record"]["path"])
            before = (path.read_bytes(), creation.read_bytes())
            a = fd.verify_formal_handoff(self.project, result["manifest"]["path"], [payload["assembled_content"]], "review")
            b = fd.verify_formal_handoff(self.project, result["manifest"]["path"], [payload["assembled_content"]], "approval")
            c = fd.verify_formal_handoff(self.project, result["manifest"]["path"], [payload["assembled_content"]], "delivery")
            self.assertTrue(a["passed"] and b["passed"])
            self.assertFalse(c["passed"])
            self.assertNotEqual(a["verification_id"], b["verification_id"])
            self.assertEqual(before, (path.read_bytes(), creation.read_bytes()))
            self.assertEqual(len(list((path.parent / "verifications").glob("*.json"))), 3)

    def test_handoff_tampering_rejected(self):
        index = resolve(self.project, self.index)
        with patch.object(fd, "_formal_checks", return_value={}):
            result = fd.check_formal_handoff(self.project, "paper", 2, review(self.project, index))
            manifest = fd.read(fd.safe(self.project, result["manifest"]["path"]))
            payload = manifest["producer_payload"]
            fd.safe(self.project, payload["candidate_check_report"]["path"]).write_text("{}")
            check = fd.verify_formal_handoff(self.project, result["manifest"]["path"], [payload["assembled_content"]], "review")
            self.assertFalse(check["passed"])

    def test_handoff_actual_input_mismatch(self):
        index = resolve(self.project, self.index)
        with patch.object(fd, "_formal_checks", return_value={}):
            result = fd.check_formal_handoff(self.project, "paper", 2, review(self.project, index))
            self.assertFalse(fd.verify_formal_handoff(self.project, result["manifest"]["path"], [], "review")["passed"])

    def test_unresolved_handoff_does_not_create_manifest(self):
        result = fd.check_formal_handoff(self.project, "paper", 1, {})
        self.assertFalse(result["ready_for_formal_handoff"])
        self.assertFalse((self.project / "paper/candidates/paper/handoffs").exists())

    def test_telemetry_unknown_and_preservation(self):
        resolve(self.project, self.index, ["Q1.method"])
        report = fd.performance_report(self.project, "paper")
        self.assertEqual(report["duplicate_approval_questions"], "UNKNOWN")
        self.assertEqual(report["writable_to_complete_preview_seconds"], "INCOMPLETE")
        self.assertEqual(report["updates"][0]["changed_blocks"], 1)
        self.assertEqual(report["updates"][0]["unaffected_hash_preservation"], 1)

    def test_failed_or_missing_experiment_not_consumable(self):
        run = self.project / "experiments/runs/EXP-Q1-001"
        run.mkdir(parents=True)
        for status in ("failed", "running", "rejected"):
            (run / "artifact-index.json").write_text(json.dumps({"artifact_index_version": 2, "status": status, "experiment_id": "EXP-Q1-001", "question_id": "Q1"}))
            with self.assertRaisesRegex(ValueError, "TERMINAL"):
                fd.consume_evidence(self.project, "Q1", "EXP-Q1-001")

    def test_required_skeleton_cannot_be_removed(self):
        index = resolve(self.project, self.index)
        index, texts = fd.load_revision(self.project, 'paper', 2)
        index['revision'] = 3; index['parent_revision'] = 2
        del index['requirements']['Q2.result']; del index['blocks']['Q2.result']; del texts['Q2.result']
        index['block_order'].remove('Q2.result')
        fd._save_revision(self.project,index,texts)
        self.assertIn('REQUIRED_SKELETON_REMOVED',fd.validate_candidate(self.project,'paper',3)['findings'])

    def test_document_constant_binding(self):
        source = self.project/'problem-constants.json'
        source.write_text('{"power":2}',encoding='utf-8')
        plan = fd.plan_update(self.project,'paper',1,{},['Q1.method'])
        binding={'kind':'document_constant','category':'formula_constant','source':fd.stamp(self.project,source),
                 'json_pointer':'/power','display_rule':'.0f','display_value':'2'}
        new=fd.apply_update(self.project,'paper',plan,{'Q1.method':{'base_sha256':self.index['blocks']['Q1.method']['content_sha256'],
            'content':r'$x^{{NUM:power}}$','status':'resolved','placeholders':[],'number_bindings':{'power':binding}}})
        self.assertFalse(any('Q1.method:' in x for x in fd.validate_candidate(self.project,'paper',new['revision'])['findings']))
        source.write_text('{"power":3}',encoding='utf-8')
        self.assertTrue(any('HASH_MISMATCH' in x for x in fd.validate_candidate(self.project,'paper',new['revision'])['findings']))

    def test_new_approval_requires_new_handoff_and_keeps_history(self):
        index=resolve(self.project,self.index)
        with patch.object(fd,'_formal_checks',return_value={}):
            result=fd.check_formal_handoff(self.project,'paper',2,review(self.project,index))
            m=fd.read(fd.safe(self.project,result['manifest']['path']))
            content=m['producer_payload']['assembled_content']
            approval=self.project/'human/delivery-approval.json'
            payload={'canonical_paper_authority':'paper_strategy','paper_strategy_audit_passed':True,
                'final_candidate_frozen':True,'results_manifest_frozen':True,'claim_ledger_frozen':True,
                'candidate_id':'synthetic','approved_by':'synthetic_test',
                'approved_artifacts':{content['path']:content['sha256']}}
            fd.exclusive(approval,fd.encoded(payload))
            self.assertFalse(fd.verify_formal_handoff(self.project,result['manifest']['path'],[content],'delivery')['passed'])
            newer=fd.check_formal_handoff(self.project,'paper',2,review(self.project,index),[fd.stamp(self.project,approval)])
            self.assertNotEqual(newer['manifest']['path'],result['manifest']['path'])
            self.assertTrue(fd.verify_formal_handoff(self.project,newer['manifest']['path'],[content],'delivery')['passed'])

    def test_incomplete_revision_preserved_and_next_revision_usable(self):
        folder=self.project/'paper/candidates/paper/revisions/r0002'
        folder.mkdir();(folder/'partial.tex').write_text('interrupted')
        new=resolve(self.project,self.index,['abstract'])
        self.assertEqual(new['revision'],3)
        self.assertTrue((folder/'partial.tex').exists())

    def test_evidence_change_marks_interpretation_stale(self):
        index=resolve(self.project,self.index)
        source=self.project/'snapshot.json';source.write_text('{"questions":{"Q1":{"x":1}}}')
        artifact=self.project/'artifact.json';artifact.write_text('{}')
        proof={'manifest':fd.stamp(self.project,source),'artifact_index':fd.stamp(self.project,artifact)}
        with patch.object(fd,'consume_evidence',return_value=proof):
            plan=fd.plan_update(self.project,'paper',2,{'metric':{'question_id':'Q1','source_experiment':'EXP-Q1-001','json_pointer':'/questions/Q1/x'}},['abstract'])
            new=fd.apply_update(self.project,'paper',plan,{'abstract':{'base_sha256':index['blocks']['abstract']['content_sha256'],'content':'new interpretation','status':'resolved'}})
        self.assertEqual(new['blocks']['abstract']['status'],'stale')
        self.assertEqual(new['blocks']['Q2.result']['content_sha256'],index['blocks']['Q2.result']['content_sha256'])

    def test_approval_audit_missing_and_reserved_timestamp_rejected(self):
        with self.assertRaisesRegex(ValueError,'RESERVED'):
            fd.record_event(self.project,'paper','preview_passed',timestamp_utc='yesterday')
        audit=self.project/'audit.json';audit.write_text('{"coverage_complete":false}')
        with self.assertRaisesRegex(ValueError,'INCOMPLETE'):
            fd.record_event(self.project,'paper','approval_audit_complete',audit_ref=fd.stamp(self.project,audit))

    def test_conflict_does_not_block_independent_branch(self):
        source=self.project/'paper/candidates/paper/revisions/r0001/blocks/abstract.tex'
        source.write_text('user edit',encoding='utf-8')
        plan=fd.plan_update(self.project,'paper',1,{},['Q1.method'])
        index=fd.apply_update(self.project,'paper',plan,{'Q1.method':{'base_sha256':self.index['blocks']['Q1.method']['content_sha256'],'content':'独立方法段落。','status':'resolved','placeholders':[]}})
        self.assertEqual(index['blocks']['abstract']['status'],'conflict')
        self.assertEqual(source.read_text(),'user edit')
        self.assertEqual(index['blocks']['Q1.method']['status'],'resolved')

    def test_stale_interpretation_cannot_be_cleared_without_review(self):
        index=resolve(self.project,self.index)
        index,texts=fd.load_revision(self.project,'paper',2)
        index['revision']=3;index['parent_revision']=2;index['blocks']['abstract']['status']='stale'
        fd._save_revision(self.project,index,texts)
        plan=fd.plan_update(self.project,'paper',3,{},['abstract'])
        with self.assertRaisesRegex(ValueError,'STALE_INTERPRETATION_REVIEW_REQUIRED'):
            fd.apply_update(self.project,'paper',plan,{'abstract':{'base_sha256':index['blocks']['abstract']['content_sha256'],'content':texts['abstract'],'status':'resolved'}})

    def test_same_plan_replay_is_idempotent_and_preserves_revision(self):
        plan=fd.plan_update(self.project,'paper',1,{},['abstract'])
        change={'abstract':{'base_sha256':self.index['blocks']['abstract']['content_sha256'],'content':'草稿。','status':'resolved','placeholders':[]}}
        first=fd.apply_update(self.project,'paper',plan,change)
        self.assertEqual(first,fd.apply_update(self.project,'paper',plan,change))

    def test_reference_checks_and_tex_encoded_escape(self):
        self.assertIn('UNSUPPORTED_TEX_ENCODING',fd.text_findings('^^5cinput{secret}'))
        index=resolve(self.project,self.index)
        plan=fd.plan_update(self.project,'paper',2,{},['abstract'])
        new=fd.apply_update(self.project,'paper',plan,{'abstract':{'base_sha256':index['blocks']['abstract']['content_sha256'],'content':r'见图 \ref{missingQ1}。'}})
        self.assertIn('UNRESOLVED_CROSS_REFERENCE',fd.validate_candidate(self.project,'paper',new['revision'])['findings'])

    def test_duplicate_telemetry_is_not_valid_timing(self):
        path=self.project/'paper/candidates/paper/telemetry/events.jsonl'
        first=path.read_bytes()
        with path.open('ab') as handle:
            handle.write(first)
        self.assertIn('DUPLICATE_EVENT_ID',fd.performance_report(self.project,'paper')['event_integrity_findings'])

    def test_figure_without_rendered_spec_cannot_pass_candidate(self):
        index=resolve(self.project,self.index)
        image=self.project/'figure.png';image.write_bytes(b'synthetic hash fixture')
        plan=fd.plan_update(self.project,'paper',2,{},['Q1.result'])
        resource={**fd.stamp(self.project,image),'role':'figure'}
        new=fd.apply_update(self.project,'paper',plan,{'Q1.result':{'base_sha256':index['blocks']['Q1.result']['content_sha256'],'content':'{{RES:figure}}'}},{'figure':resource})
        self.assertFalse(fd.validate_candidate(self.project,'paper',new['revision'])['passed'])


if __name__ == "__main__":
    unittest.main()
