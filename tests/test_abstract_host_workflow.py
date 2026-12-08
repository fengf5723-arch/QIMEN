"""Host review fixtures exercise consumption; they are not real AI verdicts."""
import json
import tempfile
import unittest
from pathlib import Path
from cumcm_lab.paper_strategy.abstract_narrative import (
    prepare_abstract, submit_candidate, consume_review, _current, _read,
    REVIEW_DIMENSIONS,
)


class AbstractHostWorkflowTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.notes = self.root / 'source.md'
        self.notes.write_text('# Source\n\n## Method and result\n固定负荷下候选耗时为 2.3 s，基线为 4.5 s。\n\n## Boundary\n超范围负荷时不可行。', encoding='utf-8')
        self.materials = self.root / 'materials.json'
        self.put(self.materials, {'kind':'public_historical_reexpression','problem':'耗时比较',
            'notes_path':str(self.notes),'title':'调度耗时比较','keywords':'调度；耗时'})

    def put(self, path, value):
        path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')
        return path

    def prepare(self):
        return Path(prepare_abstract(self.root,self.materials,'writer','reviewer')['run'])

    def candidate(self, run, text=None):
        response=self.put(self.root/'writer.json', {'organization':'比较与边界邻接', 'paragraphs':[
            {'text':text or '在固定负荷下，候选耗时 2.3 s，低于基线的 4.5 s；超范围负荷时不可行。', 'source_ids':['problem','0','1']}]})
        return submit_candidate(run,response,'writer')

    def review(self, run, decision='accept'):
        request=_read(run/'review-request.json')
        return self.put(self.root/'review.json', {'input_digest':request['input_digest'],
            'candidate_digest':request['candidate_digest'],'reviewer_id':'reviewer','decision':decision,
            'dimensions':{k:{'decision':decision,'evidence':'SIMULATED TEST REVIEW: values and boundary compared with original source.'} for k in REVIEW_DIMENSIONS}})

    def test_cross_sentence_rewrite_can_be_adopted_after_separate_review(self):
        run=self.prepare();self.candidate(run)
        self.assertEqual(consume_review(run,self.review(run),'reviewer')['status'],'ADOPTED')
        self.assertIn('超范围', (run/'adopted.md').read_text(encoding='utf-8'))

    def test_number_tamper_rejected_even_if_mock_reviewer_accepts(self):
        run=self.prepare();self.candidate(run,'固定负荷下候选耗时 0.3 s，基线 4.5 s；超范围负荷不可行。')
        self.assertFalse(consume_review(run,self.review(run),'reviewer')['accepted'])
        self.assertTrue((run/'candidate.md').exists());self.assertFalse((run/'adopted.md').exists())

    def test_condition_rejection_keeps_prior_formal_file(self):
        formal=self.root/'paper/generated/abstract.md';formal.parent.mkdir(parents=True);formal.write_text('prior approved version',encoding='utf-8')
        run=self.prepare();self.candidate(run,'候选耗时 2.3 s，基线 4.5 s，任意负荷均可行。')
        self.assertFalse(consume_review(run,self.review(run,'reject'),'reviewer')['accepted'])
        self.assertEqual(formal.read_text(encoding='utf-8'),'prior approved version')

    def test_source_change_invalidates_review_and_regeneration_uses_new_facts(self):
        run=self.prepare();self.candidate(run);review=self.review(run)
        self.notes.write_text(self.notes.read_text(encoding='utf-8').replace('固定负荷','低负荷'),encoding='utf-8')
        with self.assertRaisesRegex(ValueError,'INPUT_STALE'): consume_review(run,review,'reviewer')
        second=self.prepare()
        self.assertIn('低负荷',' '.join(u['text'] for u in _read(second/'request.json')['units']))
        self.assertNotEqual(_read(run/'request.json')['input_digest'],_read(second/'request.json')['input_digest'])

    def test_text_change_invalidates_review(self):
        run=self.prepare();self.candidate(run);review=self.review(run)
        data=_read(run/'candidate.json');data['text']+='新断言';self.put(run/'candidate.json',data)
        with self.assertRaisesRegex(ValueError,'CANDIDATE_CHANGED'): consume_review(run,review,'reviewer')

    def test_writer_cannot_review_own_candidate(self):
        run=self.prepare();self.candidate(run)
        with self.assertRaisesRegex(ValueError,'INDEPENDENT_REVIEWER'): consume_review(run,self.review(run),'writer')

    def test_review_from_another_candidate_invalid(self):
        first=self.prepare();self.candidate(first);review=self.review(first)
        second=self.prepare();self.candidate(second,'固定负荷比较：候选为 2.3 s；基线为 4.5 s。超范围不可行。')
        with self.assertRaisesRegex(ValueError,'REVIEW_STALE'): consume_review(second,review,'reviewer')

    def test_bare_pass_flag_cannot_adopt(self):
        run=self.prepare();self.candidate(run);request=_read(run/'review-request.json')
        response=self.put(self.root/'bare.json',dict(input_digest=request['input_digest'],candidate_digest=request['candidate_digest'],reviewer_id='reviewer',decision='accept',passed=True))
        with self.assertRaisesRegex(ValueError,'INCOMPLETE_SEMANTIC'): consume_review(run,response,'reviewer')

    def test_same_agent_rejected_before_writing(self):
        with self.assertRaisesRegex(ValueError,'DISTINCT_HOST_AGENTS'): prepare_abstract(self.root,self.materials,'writer','writer')

    def test_candidate_immutable(self):
        run=self.prepare();self.candidate(run)
        with self.assertRaisesRegex(ValueError,'IMMUTABLE_CANDIDATE'): self.candidate(run)

    def test_adoption_revoked_during_render_keeps_formal_bytes(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from cumcm_lab.paper_strategy.abstract_narrative import export_abstract
        for change in ("adoption", "review"):
            with self.subTest(change=change):
                run = self.prepare(); self.candidate(run)
                consume_review(run, self.review(run), "reviewer")
                formal = self.root / "paper/generated/abstract.md"
                formal.parent.mkdir(parents=True, exist_ok=True)
                formal.write_bytes(b"old formal bytes")
                text = _read(run / "candidate.json")["text"]
                def render(*args, **kwargs):
                    target = run / ("adoption.json" if change == "adoption" else "review-response.json")
                    data = _read(target)
                    if change == "adoption":
                        data["accepted"] = False
                    else:
                        data["decision"] = "reject"
                    self.put(target, data)
                    return SimpleNamespace(returncode=0, stdout="", stderr="")
                with patch("subprocess.run", side_effect=render):
                    with self.assertRaisesRegex(ValueError, "CURRENT_ADOPTION|REVIEW_RESPONSE_CHANGED"):
                        export_abstract(run, "renderer", "python")
                self.assertEqual(formal.read_bytes(), b"old formal bytes")

    def test_export_failures_explain_stage_log_and_preserve_formal_file(self):
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch
        from cumcm_lab.paper_strategy.abstract_narrative import export_abstract
        from cumcm_lab.workflows.failures import ArtifactError, ValidationGateError
        run = self.prepare(); self.candidate(run)
        consume_review(run, self.review(run), "reviewer")
        formal = self.root / "paper/generated/abstract.md"
        formal.parent.mkdir(parents=True, exist_ok=True); formal.write_bytes(b"old")
        with patch("subprocess.run", return_value=SimpleNamespace(
                returncode=17, stdout="", stderr="font renderer unavailable")):
            with self.assertRaises(ArtifactError) as caught:
                export_abstract(run, "renderer", "python")
        message = str(caught.exception)
        self.assertIn("stage=render", message)
        self.assertIn("exit_code=17", message)
        self.assertIn("font renderer unavailable", message)
        self.assertIn("render.log", message)
        self.assertIn("正式文件未替换", message)
        self.assertIsNotNone(caught.exception.__cause__)
        for pages, reason in (([], "PDF_PAGE_LIMIT"),
                              ([SimpleNamespace(extract_text=lambda: "different body")], "PDF_BODY_MISMATCH")):
            fake_pdf = SimpleNamespace(PdfReader=lambda _: SimpleNamespace(pages=pages))
            with patch.dict(sys.modules, {"pypdf": fake_pdf}), patch("subprocess.run",
                    return_value=SimpleNamespace(returncode=0, stdout="", stderr="")):
                with self.assertRaisesRegex(ValidationGateError, reason):
                    export_abstract(run, "renderer", "python")
        self.assertEqual(formal.read_bytes(), b"old")

    def test_publish_lock_failure_restores_previous_set(self):
        from unittest.mock import patch
        from cumcm_lab.paper_strategy.abstract_narrative import _publish_files
        generated=self.root/'generated';generated.mkdir()
        inputs=self.root/'inputs';inputs.mkdir()
        names=('abstract.md','abstract.docx','abstract.pdf')
        for name in names:
            (generated/name).write_text('old '+name,encoding='utf-8')
            (inputs/name).write_text('new '+name,encoding='utf-8')
        original=Path.replace
        def locked(path,target):
            if Path(target).name=='abstract.docx': raise PermissionError('simulated Word lock')
            return original(path,target)
        with patch.object(Path,'replace',locked), self.assertRaises(PermissionError):
            _publish_files(generated,{name:inputs/name for name in names})
        for name in names:
            self.assertEqual((generated/name).read_text(encoding='utf-8'),'old '+name)
        self.assertTrue(list((generated/'abstract-history').glob('*/abstract.md')))

    def test_publish_failure_with_no_previous_version_leaves_no_partial_current(self):
        from unittest.mock import patch
        from cumcm_lab.paper_strategy.abstract_narrative import _publish_files
        generated=self.root/'generated';generated.mkdir();source=self.root/'new';source.write_text('new')
        original=Path.replace
        def locked(path,target):
            if Path(target).name=='abstract.docx': raise PermissionError('locked')
            return original(path,target)
        with patch.object(Path,'replace',locked), self.assertRaises(PermissionError):
            _publish_files(generated,{'abstract.md':source,'abstract.docx':source})
        self.assertFalse((generated/'abstract.md').exists())

    def test_declared_source_changed_without_material_json_change_is_stale(self):
        material=_read(self.materials);evidence=self.root/'table.csv';evidence.write_text('2.3')
        material['source_files']=[str(evidence)];self.put(self.materials,material)
        run=self.prepare();evidence.write_text('9.9')
        with self.assertRaisesRegex(ValueError,'INPUT_STALE'): _current(run)

    def test_manifest_lock_rolls_back_all_formal_artifacts(self):
        from unittest.mock import patch
        from cumcm_lab.paper_strategy.abstract_narrative import _publish_files
        generated=self.root/'generated';generated.mkdir();inputs=self.root/'inputs';inputs.mkdir()
        names=('abstract.md','abstract.docx','abstract.pdf','abstract-current.json')
        for name in names:
            (generated/name).write_text('old '+name,encoding='utf-8')
            (inputs/name).write_text('new '+name,encoding='utf-8')
        original=Path.replace
        def locked(path,target):
            if Path(target).name=='abstract-current.json': raise PermissionError('manifest locked')
            return original(path,target)
        with patch.object(Path,'replace',locked), self.assertRaises(PermissionError):
            _publish_files(generated,{name:inputs/name for name in names})
        for name in names:
            self.assertEqual((generated/name).read_text(encoding='utf-8'),'old '+name)

if __name__=='__main__': unittest.main()
