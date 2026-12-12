"""Regression cases for prediction, ranking and manuscript evidence."""
import tempfile
import unittest
from pathlib import Path

import numpy as np

from cumcm_lab.evaluation.stability import weight_perturbation_stability
from cumcm_lab.paper_agent.evidence_freshness import render_ablation_table
from cumcm_lab.paper_agent.writers import write_claim_ledger
from cumcm_lab.paper_strategy.deai_audit import verify_deai_rewrite
from cumcm_lab.paper_strategy.number_lint import lint_text_numbers
from cumcm_lab.statistics.tabular_ml import evaluate_tabular_classifiers


class ModelPaperTests(unittest.TestCase):
    def test_invalid_classes_and_auc(self):
        x = np.arange(80).reshape(40, 2)
        with self.assertRaisesRegex(ValueError, "Missing class"):
            evaluate_tabular_classifiers(x, [0, 1, 0, np.nan] * 10)
        with self.assertRaisesRegex(ValueError, "ROC AUC"):
            evaluate_tabular_classifiers(x, [0, 1]*5 + [1]*30, cv_splits=3,
                                         split_strategy="time", selection_metric="roc_auc")

    def test_co_winners(self):
        matrix = np.array([[1, 0], [0, 1], [.5, .5], [0, 0]])
        for values in (matrix, matrix[[2, 1, 0, 3]]):
            result = weight_perturbation_stability(values, [.5, .5], top_k=1, iterations=50)
            self.assertAlmostEqual(result.first_place_retention, 1/3)

    def test_protocol_and_ledger(self):
        base = dict(role="baseline", question_id="Q1", model_name="甲", experiment_id="E1", scope="test",
                    comparison="lower", status="SUCCEEDED", primary_metric="RMSE", metric_value=12.34)
        other = dict(base, role="candidate", model_name="乙", experiment_id="E2", metric_value=21.43)
        for changes in ({"primary_metric": "MAE"}, {"status": "FAILED"}, {"status": "INFEASIBLE"},
                        {"direction": "higher"}):
            rows = [base, dict(other, **changes)]
            comparison = render_ablation_table({"experiment_records": rows})
            self.assertIsNone(comparison["rows"][1]["delta_value"])
        with tempfile.TemporaryDirectory() as tmp:
            for status in ("SUCCEEDED", "FAILED", "INFEASIBLE"):
                records = [base, dict(other, status=status)]
                ledger = write_claim_ledger(Path(tmp), {}, {}, pack={"experiment_records": records})
                if status == "SUCCEEDED":
                    for text in ("|模型|RMSE|\n|---|---|\n|甲|21.43|\n|乙|12.34|", "甲、乙的RMSE分别为21.43和12.34。"):
                        self.assertEqual(lint_text_numbers(text, ledger)["untraced_count"], 2)
                else:
                    self.assertEqual(lint_text_numbers("乙的RMSE为21.43。", ledger)["traced_count"], 0)

    def test_rewrite_changes(self):
        original = "模型甲的准确率为82%。模型乙的准确率为96%。"
        self.assertEqual(verify_deai_rewrite(original, "模型甲和模型乙的准确率分别为82%和96%。")["status"], "PASS")
        for before, after in (
            (original, "模型甲和模型乙的准确率分别为96%和82%。"),
            ("耗时12.5秒。", "耗时12.5分钟。"), ("保留3组。", "保留9组。"),
            ("差异未达到显著水平。", "差异达到显著水平。"),
            ("从82%提高至96%。", "从96%提高至82%。"),
            ("结果。", r"结果 $a=b$。"), ("结果。", r"结果 \cite{fake}。"),
            ("Model A achieved 82% and Model B achieved 96%.",
             "Model A achieved 96% and Model B achieved 82%."),
        ):
            self.assertEqual(verify_deai_rewrite(before, after)["status"], "FAIL", after)

    def test_rounding_empty_cells_multilingual_prose_and_legitimate_polish(self):
        import pandas as pd
        from cumcm_lab.audit.time_series import parse_timestamps

        # 1. YYYYMM numeric dates parse cleanly without becoming epoch nanoseconds.
        months = parse_timestamps(pd.Series([202401, 202402, 202403]))
        self.assertEqual([d.strftime("%Y-%m") for d in months], ["2024-01", "2024-02", "2024-03"])

        # 2. Rounded table values pass, while swapped values in tables/LaTeX/ZH/EN prose fail.
        recs = [
            {"role": "baseline", "question_id": "Q1", "model_name": "ModelA", "experiment_id": "E1",
             "status": "SUCCEEDED", "primary_metric": "Accuracy", "metric_value": 0.8234, "unit": ""},
            {"role": "candidate", "question_id": "Q1", "model_name": "ModelB", "experiment_id": "E2",
             "status": "SUCCEEDED", "primary_metric": "Accuracy", "metric_value": 0.9612, "unit": ""},
        ]
        with tempfile.TemporaryDirectory() as tmp:
            ledger = write_claim_ledger(Path(tmp), {}, {}, pack={"experiment_records": recs})
            ledger["claims"].append({
                "claim_id": "rounded",
                "number_evidence": [
                    {"source_value": 0.8234, "display_value": "82.3%", "rounding_rule": "one_decimal", "unit": ""},
                    {"source_value": 0.9612, "display_value": "96.1%", "rounding_rule": "one_decimal", "unit": ""},
                    {"source_value": 0.8234, "display_value": "0.823", "rounding_rule": "three_decimals", "unit": ""},
                    {"source_value": 0.9612, "display_value": "0.961", "rounding_rule": "three_decimals", "unit": ""},
                    {"source_value": 0.1378, "display_value": "13.78%", "rounding_rule": "exact", "unit": ""},
                    {"source_value": 5, "display_value": "5", "rounding_rule": "exact", "unit": ""},
                ],
            })
            for valid_text in (
                "| Model | Accuracy |\n|---|---|\n| ModelA | 82.3% |\n| ModelB | 96.1% |",
                "| Model | Accuracy |\n|---|---|\n| ModelA | 0.823 |\n| ModelB | 0.961 |",
                "| Model | Note | Accuracy |\n|---|---|---|\n| ModelA | | 82.3% |\n| ModelB | | **96.1%** |",
                "ModelB比ModelA提高了13.78%，在5折交叉验证下ModelB达到96.12%。",
            ):
                res = lint_text_numbers(valid_text, ledger)
                self.assertEqual(res["untraced_count"], 0, (valid_text, res))
                self.assertGreaterEqual(res["binding_count"], 1, (valid_text, res))
            implicit_res = lint_text_numbers("ModelB比ModelA提高了13.78%，在5折交叉验证下达到96.12%。", ledger)
            self.assertEqual(implicit_res["untraced_count"], 0, implicit_res)

            for swapped_text in (
                "| Model | Accuracy |\n|---|---|\n| ModelA | 96.1% |\n| ModelB | 82.3% |",
                "| Model | Note | Accuracy |\n|---|---|---|\n| ModelA | | 96.12% |\n| ModelB | | 82.34% |",
                r"Model & Accuracy \\ \midrule ModelA & \textbf{96.12\%} \\ ModelB & 82.34\% \\",
                "ModelA准确率为96.12%，ModelB准确率为82.34%。",
                "ModelA的准确率达到96.12%，优于ModelB的82.34%。",
                "ModelA accuracy is 96.12%, while ModelB accuracy is 82.34%.",
                "ModelA achieved 96.12% and ModelB achieved 82.34%.",
            ):
                res = lint_text_numbers(swapped_text, ledger)
                self.assertEqual(res["untraced_count"], 2, (swapped_text, res))
                self.assertTrue(
                    all(f["status"] == "ENTITY_VALUE_MISMATCH" for f in res["findings"] if f["status"] != "traced"),
                    (swapped_text, res),
                )

        # 3. Legitimate de-AI polish should pass without false positives.
        for before, after in (
            ("本节从3个维度分析实验结果：模型甲准确率为82.4%，结果具有显著性差异。",
             "本节分析实验结果：模型甲准确率为82.4%，差异显著。"),
            ("模型甲的准确率为82.4%，模型乙的准确率为96.1%。",
             "实验表明，模型甲准确率为82.4%，而模型乙达到96.1%。"),
            ("差异未达到显著水平。", "差异不显著。"),
        ):
            rep = verify_deai_rewrite(before, after)
            self.assertEqual(rep["status"], "PASS", (after, rep))

        # 4. Swapped de-AI prose must still fail even when connectives/verbs change.
        self.assertEqual(
            verify_deai_rewrite(
                "模型甲的准确率为82.4%，模型乙的准确率为96.1%。",
                "实验表明，模型甲准确率为96.1%，而模型乙达到82.4%。",
            )["status"],
            "FAIL",
        )
        self.assertEqual(
            verify_deai_rewrite("差异不显著。", "差异显著。")["status"],
            "FAIL",
        )
