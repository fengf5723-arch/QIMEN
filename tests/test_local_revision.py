"""Local revision must not regenerate unrelated author-written sections."""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from cumcm_lab.paper_agent.review import revise_bounded
from cumcm_lab.paper_agent.equations import default_b_task_registry
from cumcm_lab.paper_agent.incremental_cache import memoized_handler

class LocalRevisionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        (self.root/'inputs').mkdir()
        (self.root/'inputs/project-pack.json').write_text(json.dumps({'problem_type':'cumcm-2026-b'}),encoding='utf-8')
        self.sections={key:'' for key in ('problem','assumptions','symbols','data','model','experiment_design','figure_notes','sensitivity','robustness','advantages','limitations','improvements','references','original_insight')}
        self.sections.update({'abstract':'作者摘要。','analysis':'作者分析保留。','derivation':'作者推导保留。','solve':'作者算法保留。','results':'作者结果保留。','conclusion':'作者结论保留。'})
        self.findings=[{'code':'ABSTRACT_MISSING_NUMBER','severity':'medium','detail':'missing pooled time'}]

    def revise(self, findings=None):
        return revise_bounded(self.root,sections=self.sections,review={'findings':self.findings if findings is None else findings},numbers={'q3_seed0_pooled_sec_per_source':2.0},insight={'raw_user_insight':'作者思想'},formal={'symbols':[],'algorithm_steps':[]},figures=[],equations=default_b_task_registry())

    def test_only_target_section_changes(self):
        result=self.revise()
        self.assertEqual(set(result['sections']),set(self.sections))
        for key in self.sections:
            if key!='abstract':
                self.assertEqual(result['sections'][key],self.sections[key],key)
        self.assertEqual(result['report']['changed_sections'],['abstract'])
        self.assertIn('2.000000',result['sections']['abstract'])

    def test_no_fix_keeps_all_sections(self):
        result=self.revise([])
        self.assertEqual(result['sections'],self.sections)
        self.assertFalse(result['report']['changed'])
        self.assertEqual(result['report']['changed_sections'],[])

    def test_frozen_abstract_is_neither_edited_nor_reloaded(self):
        (self.root/'paper').mkdir()
        frozen=self.root/'paper/abstract-final.md'
        frozen.write_text('历史冻结摘要。',encoding='utf-8')
        before=frozen.read_bytes()
        result=self.revise()
        self.assertEqual(result['sections'],self.sections)
        self.assertEqual(frozen.read_bytes(),before)
        self.assertEqual(result['report']['log'][0]['change'],'none')
        self.assertTrue(result['report']['notes'])

    def test_stale_abstract_review_still_blocks_assembly(self):
        from tests.test_paper_fidelity_closeout import fixture
        pack, self.sections = fixture()
        self.sections["abstract"] += "未经审阅的修改。"
        (self.root/'inputs/project-pack.json').write_text(json.dumps(pack),encoding='utf-8')
        with self.assertRaisesRegex(ValueError, "ABSTRACT_REVIEW_STALE_TEXT"):
            self.revise([])

    def test_cache_wrapper_passes_original_revision_request(self):
        request=SimpleNamespace(inputs={'run_dir':str(self.root)},step_id='paper.revise',capability='paper.revise')
        observed=[]
        def handler(req):
            observed.append(req.inputs)
            return self.revise()
        normal=handler(request)
        cached=memoized_handler('paper.revise',handler,mode='FAST_MODE')(request)
        self.assertEqual(observed,[request.inputs,request.inputs])
        self.assertEqual(normal['sections'],cached['sections'])
        self.assertEqual(normal['report']['changed_sections'],cached['report']['changed_sections'])

if __name__=='__main__':
    unittest.main()
