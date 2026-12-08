"""Real synthetic experiment/preview integration; never a formal-paper certificate.

Everything here runs against synthetic projects. A test that needs an external
toolchain skips loudly with SKIPPED / NOT PASSED: a verification that did not run
is UNEXECUTED (NOT_EVALUATED), never an accepted result.
"""
from __future__ import annotations
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest

from cumcm_lab.paper_strategy import fast_draft as fd
from cumcm_lab.paper_strategy.pipeline import prepare_paper, enhance_paper
from tests.modeling_reasoning_helpers import install_reasoning_contract
from tests.paper_strategy_helpers import complete_human_inputs
from tests.test_fast_draft import REQUEST, resolve, review
from tests import test_prediction_pipeline as prediction_fixture


def report_verification_status(status: str, check: str, detail: str) -> None:
    """Announce PASS / SKIPPED / NOT_EXECUTED explicitly; a skip is never a pass."""
    print(f'[{status}] {check}: {detail}', file=sys.stderr, flush=True)


def load_preview():
    path = fd.ROOT / '.agents/skills/qimen-typesetter/scripts/preview_fast_draft.py'
    spec = importlib.util.spec_from_file_location('fast_draft_preview_test', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def real_project(root: Path):
    project, config_path = prediction_fixture.PredictionPipelineTests()._create_project(root)
    config, _ = prediction_fixture.load_prediction_config(config_path, fd.ROOT / 'schemas/prediction-config.schema.json')
    summary = prediction_fixture.run_prediction_pipeline(project=project, config=config, config_path=config_path)
    question = fd.read(project/'outputs/results-manifest.json')['questions']['Q1']
    install_reasoning_contract(project, 'Q1', summary.experiment_id, selected_model=question['selected_model'])
    prepare_paper(project=project, question_id='Q1', mode='competition')
    return project, config, config_path, summary


class FastDraftIntegrationTests(unittest.TestCase):
    def test_real_evidence_incremental_update_and_gate_rejection(self):
        with tempfile.TemporaryDirectory() as temp:
            project, config, config_path, summary = real_project(Path(temp))
            state = (project/'state/project-state.yaml').read_bytes()
            index = fd.create_draft(project, 'paper', REQUEST, ['Q1'])
            proof = fd.consume_evidence(project, 'Q1', summary.experiment_id)
            self.assertTrue(proof['checks'])
            dep = {'question_id':'Q1','source_experiment':summary.experiment_id,'json_pointer':'/questions/Q1/metrics/rmse'}
            plan = fd.plan_update(project, 'paper', 1, {'Q1.rmse':dep}, ['Q1.result'])
            ledger = fd.read(project/'paper/strategy/Q1-claim-ledger.json')
            claim = next(c for c in ledger['claims'] if any(n['source_path']=='metrics.rmse' for n in c.get('number_evidence', [])))
            value = proof['question']['metrics']['rmse']
            binding = {'dependency_id':'Q1.rmse','display_value':format(value,'.4f'),'display_rule':'.4f',
                       'claim_id':claim['claim_id'],'claim_source_path':'metrics.rmse'}
            index = fd.apply_update(project, 'paper', plan, {'Q1.result':{'base_sha256':index['blocks']['Q1.result']['content_sha256'],
                'content':'登记回测误差为 {{NUM:rmse}}。','status':'resolved','placeholders':[], 'dependency_ids':['Q1.rmse'],'number_bindings':{'rmse':binding}}})
            self.assertEqual(index['blocks']['Q1.method']['status'], 'placeholder')
            self.assertNotIn('Q1.result:rmse', '\n'.join(fd.validate_candidate(project,'paper',2)['findings']))
            self.assertFalse(fd.check_formal_handoff(project,'paper',2,{})['ready_for_formal_handoff'])
            self.assertEqual(state, (project/'state/project-state.yaml').read_bytes())
            bad = dict(binding); bad['display_value'] = '999'
            plan = fd.plan_update(project,'paper',2,{},['Q1.result'])
            index = fd.apply_update(project,'paper',plan,{'Q1.result':{'base_sha256':index['blocks']['Q1.result']['content_sha256'],
                'content':'登记回测误差为 {{NUM:rmse}}。','number_bindings':{'rmse':bad}}})
            self.assertIn('DISPLAY_VALUE_MISMATCH','\n'.join(fd.validate_candidate(project,'paper',3)['findings']))

    def test_original_human_gate_and_successful_handoff_chain(self):
        with tempfile.TemporaryDirectory() as temp:
            project, _, _, _ = real_project(Path(temp))
            index = resolve(project, fd.create_draft(project,'paper',REQUEST,['Q1']))
            ref = review(project,index)
            with self.assertRaises((ValueError, FileNotFoundError)):
                fd.check_formal_handoff(project,'paper',2,ref)
            complete_human_inputs(project)
            enhance_paper(project=project,question_id='Q1')
            # Argument corrects this synthetic generated interpretation using the
            # exact registered claims. No validator/production template is changed.
            (project/'paper/strategy/Q1-result-interpretation.md').write_bytes(
                (project/'paper/drafts/Q1-technical.md').read_bytes())
            result = fd.check_formal_handoff(project,'paper',2,ref)
            self.assertTrue(result['ready_for_formal_handoff'])
            manifest = fd.read(fd.safe(project,result['manifest']['path']))
            content = manifest['producer_payload']['assembled_content']
            before = fd.safe(project,manifest['producer_payload']['creation_verification_record']['path']).read_bytes()
            verification = fd.verify_formal_handoff(project,result['manifest']['path'],[content],'review')
            self.assertTrue(verification['passed'], verification)
            self.assertEqual(before,fd.safe(project,manifest['producer_payload']['creation_verification_record']['path']).read_bytes())
            human = project/'human/model-choices/Q1.yaml'
            if not human.exists():
                human = next((project/'human').glob('*/Q1.yaml'))
            human.write_bytes(human.read_bytes()+b'\n')
            self.assertFalse(fd.verify_formal_handoff(project,result['manifest']['path'],[content],'review')['passed'])

    def test_real_preview_and_missing_runtime(self):
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp)
            fd.create_draft(project,'paper',REQUEST,['Q1','Q2'])
            module = load_preview()
            with self.assertRaisesRegex(ValueError,'TOOL_UNAVAILABLE'):
                module.preview(project,'paper',1,project/'missing-xelatex')
            report_verification_status('PASS','absent preview runtime refusal (executed here)',
                                       'an explicit missing xelatex path is refused with PREVIEW_TOOL_UNAVAILABLE; no pass-by-absence')
            runtime = os.environ.get('QIMEN_TEST_XELATEX')
            if not runtime:
                message = ('SKIPPED / NOT PASSED: the real XeLaTeX compile and the per-page '
                           '"DRAFT / NOT FOR SUBMISSION" verification did NOT run because QIMEN_TEST_XELATEX is '
                           'unset in this environment. This case is UNEXECUTED (NOT_EVALUATED) here and must not be '
                           'reported as a pass. Set QIMEN_TEST_XELATEX=<path to xelatex> and install Poppler '
                           '(pdfinfo, pdftotext) to execute it.')
                report_verification_status('SKIPPED / NOT PASSED','real preview compile + per-page draft marker', message)
                self.skipTest(message)
            result = module.preview(project,'paper',1,Path(runtime))
            self.assertTrue(result['passed'])
            self.assertTrue(result['marker_every_page'])
            self.assertFalse(result['submission_ready'])
            report_verification_status('PASS','real preview compile + per-page draft marker',
                                       f"compiled with {runtime}; every page carries DRAFT / NOT FOR SUBMISSION and submission_ready is false")


if __name__=='__main__':
    unittest.main()
