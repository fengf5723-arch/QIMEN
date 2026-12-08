import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from tests.test_abstract_generation import fixture
from cumcm_lab.paper_strategy.abstract_factsheet import select_abstract_material, fact_sheet_from_ledger, compose_abstract
from cumcm_lab.paper_strategy.abstract_builder import write_abstracts, _retire_refined
from cumcm_lab.paper_strategy.abstract_narrative import build_narrative_candidate

class IterationThreeTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.q,self.ledger,self.syn=fixture(self.root)
    def selection(self, boundary):
        return select_abstract_material(self.ledger['claims']+[boundary], contribution_synthesis=self.syn)
    def boundary(self, **extra):
        return dict(claim_id='Q2-LIMIT',question_id='Q2',claim_type='limitation',claim_text='仅限给定需求表。',verification_status='verified',**extra)
    def test_stale_other_question_does_not_block(self):
        b=self.boundary(binding_status='STALE')
        self.assertIn('Q1-MAIN',self.selection(b)['selected_claim_ids'])
    def test_valid_other_question_is_not_implicit_global(self):
        selected=self.selection(self.boundary())['selected_claim_ids']
        self.assertIn('Q1-MAIN',selected);self.assertNotIn('Q2-LIMIT',selected)
    def test_explicit_cross_question_limit_is_required(self):
        b=self.boundary(applies_to_claim_ids=['Q1-MAIN'],source_artifact='linked-boundary.json')
        for qid in (None,'Q1'):
            s=select_abstract_material(self.ledger['claims']+[b],question_id=qid,contribution_synthesis=self.syn)
            self.assertIn('Q2-LIMIT',s['selected_claim_ids'])
            b2=dict(b,binding_status='STALE')
            s=select_abstract_material(self.ledger['claims']+[b2],question_id=qid,contribution_synthesis=self.syn)
            self.assertNotIn('Q1-MAIN',s['selected_claim_ids'])
    def test_unknown_scope_is_gap_not_global_block(self):
        b=self.boundary(binding_status='STALE');b.update(claim_id='unknown-limit',question_id=None)
        s=self.selection(b);self.assertIn('Q1-MAIN',s['selected_claim_ids'])
        self.assertIn('LIMITATION_SCOPE_UNKNOWN:unknown-limit',s['missing_evidence'])
    def test_local_implicit_stale_limit_blocks_local_answer(self):
        b=self.boundary(binding_status='STALE');b['question_id']='Q1'
        self.assertNotIn('Q1-MAIN',self.selection(b)['selected_claim_ids'])
    def test_success_then_fidelity_rejection_preserves_history(self):
        sheet=fact_sheet_from_ledger(problem=self.q['problem'],question=self.q,question_id='Q1',ledger=self.ledger,contribution_synthesis=self.syn)
        good=compose_abstract(sheet)
        args=dict(author_conclusion='候选解释',contribution_synthesis=self.syn)
        write_abstracts(self.root,'Q1',self.q,self.ledger,refined_text=good,**args)
        g=self.root/'paper/generated';before={p.name:p.read_bytes() for p in g.glob('abstract-refined*')}
        with self.assertRaises(ValueError):
            write_abstracts(self.root,'Q1',self.q,self.ledger,refined_text=good.replace('6.2','0.2'),**args)
        self.assertFalse((g/'abstract-refined.md').exists())
        self.assertFalse(json.loads((g/'abstract-refined-review.json').read_text(encoding="utf-8"))['passed'])
        history=list((g/'abstract-history').iterdir());self.assertEqual(len(history),1)
        for name,data in before.items():self.assertEqual((history[0]/name).read_bytes(),data)
    def test_early_rejection_retirement_preserves_old_pass(self):
        g=self.root/'paper/generated';g.mkdir(parents=True)
        (g/'abstract-refined.md').write_text('previous accepted candidate')
        (g/'abstract-refined-review.json').write_text('{"passed": true}')
        _retire_refined(g,'',['EPISTEMIC_CEILING'])
        self.assertFalse((g/'abstract-refined.md').exists())
        self.assertIsNone(json.loads((g/'abstract-refined-review.json').read_text(encoding="utf-8"))['active_artifact'])
        self.assertEqual(next((g/'abstract-history').rglob('abstract-refined-review.json')).read_text(),'{"passed": true}')
    def test_narrative_coverage_never_implies_semantic_pass(self):
        sheet=fact_sheet_from_ledger(problem=self.q['problem'],question=self.q,question_id='Q1',ledger=self.ledger,contribution_synthesis=self.syn)
        ids=sheet['selection']['selected_claim_ids'];original=copy.deepcopy(sheet)
        result=build_narrative_candidate(sheet,[{'text':'待独立审查的改写。','source_ids':ids}])
        self.assertFalse(result['accepted']);self.assertEqual(result['fidelity_status'],'REQUIRES_INDEPENDENT_SEMANTIC_REVIEW')
        self.assertEqual(original,sheet)
        with self.assertRaisesRegex(ValueError,'UNCOVERED'):
            build_narrative_candidate(sheet,[{'text':'遗漏。','source_ids':ids[:1]}])

    def test_success_then_early_prose_rejection_through_entry(self):
        sheet=fact_sheet_from_ledger(problem=self.q['problem'],question=self.q,question_id='Q1',ledger=self.ledger,contribution_synthesis=self.syn)
        good=compose_abstract(sheet)
        args=dict(author_conclusion='候选解释',contribution_synthesis=self.syn)
        write_abstracts(self.root,'Q1',self.q,self.ledger,refined_text=good,**args)
        g=self.root/'paper/generated';before=(g/'abstract-refined.md').read_bytes()
        # Bypass unrelated managed-input setup, but use the real prose ceiling
        # detector and actual success -> failure artifact lifecycle.
        from contextlib import ExitStack
        module='cumcm_lab.paper_strategy.abstract_builder.'
        with ExitStack() as stack:
            stack.enter_context(patch(module+'claim_semantics_gate_enabled',return_value=True))
            stack.enter_context(patch(module+'load_manifest_question',return_value=self.q))
            stack.enter_context(patch(module+'claim_epistemic_readiness',return_value={'passed':True}))
            stack.enter_context(patch(module+'author_abstract',return_value=good))
            stack.enter_context(patch(module+'validate_claim_ledger',return_value=[]))
            stack.enter_context(patch(module+'technical_abstract',return_value='技术摘要\n\n'+good))
            with self.assertRaisesRegex(ValueError,'epistemic ceiling'):
                write_abstracts(self.root,'Q1',self.q,self.ledger,refined_text=good+'该模型证明了因果关系并保证全局最优。',**args)
        self.assertFalse((g/'abstract-refined.md').exists())
        self.assertFalse(json.loads((g/'abstract-refined-review.json').read_text(encoding='utf-8'))['passed'])
        self.assertEqual(next((g/'abstract-history').rglob('abstract-refined.md')).read_bytes(),before)
