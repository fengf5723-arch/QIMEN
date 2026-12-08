"""Generic negative acceptance contracts; no historical task-specific fixtures."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from cumcm_lab.cli import _parser
from cumcm_lab.innovation_structure.pipeline import solve_innovation_structure
from cumcm_lab.innovation_structure.structural_model import build_structural_model
from cumcm_lab.innovation_structure.backward import backward_goal
from cumcm_lab.innovation_structure.baseline import propose_baselines
from cumcm_lab.innovation_structure.ablation import design_ablation
from cumcm_lab.innovation_structure.ledger import build_ledger, paper_innovation_summary
from cumcm_lab.innovation_structure.validate import run_validation


class BlindBoundaryTests(unittest.TestCase):
    def ledger(self, origin='USER_TRANSFERRED_PRINCIPLE'):
        return build_ledger(insight='先保证可行，只使用会改变决策的信息。', insight_sha256='hash',
            formalization='untested decision hypothesis', certificates={'status':'NOT_APPLICABLE','certificates':[]},
            baselines={'baselines':[]}, ablation={'ablations':[]}, geometry={'translations':[]},
            insight_origin=origin, experiment={'status':'DESIGNED_NOT_RUN'})

    def test_transferred_principle_is_never_task_original_or_seeded(self):
        ledger=self.ledger();self.assertEqual(ledger['items'][0]['origin'],'USER_TRANSFERRED_PRINCIPLE')
        summary=paper_innovation_summary(ledger,experiment_bound=False)
        self.assertEqual(summary['user_original'],[]);self.assertEqual(summary['human_seeded'],[])
        self.assertEqual(summary['user_transferred_principle'],['U-CORE'])
        self.assertEqual(summary['highlights'],[])
        self.assertNotIn('F-GEOM',[i['innovation_id'] for i in ledger['items']])
        self.assertNotIn('F-CERT',[i['innovation_id'] for i in ledger['items']])

    def test_unknown_and_ai_core_origins_still_rejected(self):
        for origin in ('UNKNOWN','AI_SUPPLEMENT','AI_FORMALIZATION','LITERATURE_SUPPORTED'):
            with self.subTest(origin=origin),self.assertRaises(ValueError):self.ledger(origin)

    def test_cli_can_carry_explicit_transfer_origin(self):
        args=_parser().parse_args(['solve','--project','test-project','--insight-origin','USER_TRANSFERRED_PRINCIPLE'])
        self.assertEqual(args.insight_origin,'USER_TRANSFERRED_PRINCIPLE')

    def test_unbound_model_has_no_positive_completion_certificate(self):
        model=build_structural_model('在容量约束下分配资源，减少等待。','先保证可行。')
        self.assertEqual(model['certificates'],[])
        self.assertFalse(model['executable']);self.assertEqual(model['status'],'NEEDS_FORMALIZATION')
        back=backward_goal('资源分配','先保证可行。',model)
        self.assertEqual(back['status'],'PARTIAL');self.assertEqual(back['certificates'],[])
        self.assertNotIn('execution region',back['sufficient_knowledge'])

    def test_design_is_neither_execution_nor_effective_ablation(self):
        baseline=propose_baselines('B_path_schedule','分配资源')
        ablation=design_ablation('优先信息和成本',{'layers':[]})
        for result in (baseline,ablation):
            self.assertEqual(result['status'],'DESIGNED_NOT_RUN')
            self.assertEqual(result['execution_status'],'NOT_RUN')
        self.assertFalse(ablation['effective_input_changed'])

    def test_native_unregistered_task_preserves_transfer_and_abstains(self):
        with tempfile.TemporaryDirectory() as folder:
            result=solve_innovation_structure(project=Path(folder),problem='在容量约束下分配资源，减少等待。',
                insight='先保证可行，只使用会改变决策的信息。',insight_origin='USER_TRANSFERRED_PRINCIPLE')
            self.assertFalse(result['model_executable']);self.assertEqual(result['status'],'PARTIAL')
            self.assertEqual(result['scores']['EXPERIMENT_EXECUTION'],'NOT_RUN')
            self.assertEqual(result['scores']['ALGORITHM'],'NOT_RUN')
            self.assertEqual(result['scores']['BASELINE'],'NOT_RUN')
            self.assertEqual(result['scores']['ROBUSTNESS'],'NOT_EVALUATED')
            record=json.loads((Path(result['run_dir'])/'insight/SEEDING.json').read_text(encoding='utf-8'))
            self.assertEqual(record['origin'],'USER_TRANSFERRED_PRINCIPLE')
            self.assertIn('not a new task-original',record['note'])

    def test_toy_is_not_real_experiment_or_robustness(self):
        with tempfile.TemporaryDirectory() as folder,patch('cumcm_lab.innovation_structure.pipeline._toy_experiment',return_value={'status':'RAN_TOY','baseline_compared':True,'user_beats_or_differs':True}):
            result=solve_innovation_structure(project=Path(folder),problem='搜索区域',insight='观察后再行动。',insight_origin='USER_TRANSFERRED_PRINCIPLE')
            self.assertFalse(result['model_executable'])
            self.assertEqual(result['scores']['EXPERIMENT_EXECUTION'],'NOT_RUN')
            self.assertEqual(result['scores']['ROBUSTNESS'],'NOT_EVALUATED')

    def test_partial_scores_never_certify_readiness(self):
        fake={'scores':{'RAW_USER_INSIGHT_PRESERVED':'PASS','USER_INSIGHT_TRACEABILITY':'PASS'},'experiment_status':'RAN','task_id':'generic-test-fixture'}
        with tempfile.TemporaryDirectory() as folder,patch('cumcm_lab.innovation_structure.validate.solve_innovation_structure',return_value=fake):
            result=run_validation(Path(folder))
            self.assertEqual(result['VALIDATION_SUCCESS'],0)
            self.assertFalse(result['QIMEN_SPECIALIZED_INNOVATION_AGENT_READY'])


if __name__=='__main__':unittest.main()
