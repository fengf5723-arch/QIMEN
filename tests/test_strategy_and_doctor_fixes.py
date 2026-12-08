"""Regression and feature tests for doctor.py GBK safety, strategy_advisor, and evaluation auto-selection."""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import doctor as doctor_module
from scripts.init_project import create_workspace
from src.cumcm_lab.evaluation.config import load_evaluation_config
from src.cumcm_lab.evaluation.pipeline import (
    resolve_evaluation_selection,
    run_evaluation_pipeline,
)
from src.cumcm_lab.paper_agent import fidelity, strategy_advisor

ROOT = Path(__file__).resolve().parents[1]
EVAL_FIXTURES = ROOT / "evals" / "fixtures" / "evaluation"
EVAL_SCHEMA = ROOT / "schemas" / "evaluation-config.schema.json"


def _fake_eval_figures(*, output_directory: Path, prefix: str, **_: object) -> list[Path]:
    path = output_directory / f"{prefix}-test-figure.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"deterministic-test-figure")
    return [path]


def _prepare_eval_project(parent: Path, fixture: str = "a") -> tuple[Path, Path, dict]:
    project = parent / f"eval-{fixture}"
    create_workspace(
        project,
        f"eval-{fixture}",
        "learning",
        "CUMCM synthetic engineering validation",
        2026,
    )
    config_path = project / f"fixture-{fixture}-config.json"
    shutil.copy2(EVAL_FIXTURES / f"fixture-{fixture}-config.json", config_path)
    shutil.copy2(
        EVAL_FIXTURES / f"fixture-{fixture}-data.csv",
        project / "data" / "raw" / f"fixture-{fixture}-data.csv",
    )
    shutil.copy2(
        EVAL_FIXTURES / f"fixture-{fixture}-indicators.json",
        project / f"fixture-{fixture}-indicators.json",
    )
    config, _ = load_evaluation_config(config_path, EVAL_SCHEMA)
    config["stability"]["perturbation_iterations"] = 6
    config["stability"]["bootstrap_iterations"] = 6
    return project, config_path, config


class _NonReconfigurableGBKStream:
    """Strict GBK stream without .reconfigure() to exercise fallback handling."""

    encoding = "gbk"

    def __init__(self) -> None:
        self._buf = io.BytesIO()

    def write(self, text: str) -> int:
        encoded = text.encode("gbk", errors="strict")
        self._buf.write(encoded)
        return len(text)

    def flush(self) -> None:
        pass

    def getvalue_bytes(self) -> bytes:
        return self._buf.getvalue()


class DoctorGBKSafetyTests(unittest.TestCase):
    def test_doctor_json_subprocess_under_forced_gbk_encoding(self) -> None:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "gbk"
        env["PYTHONPATH"] = str(ROOT / "src")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "doctor.py"), "--json"],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            timeout=60,
        )
        stderr_text = proc.stderr.decode("utf-8", errors="replace")
        self.assertNotIn("UnicodeEncodeError", stderr_text)
        self.assertEqual(proc.returncode, 0, stderr_text)
        # Must decode cleanly under BOTH UTF-8 and GBK readers
        decoded_utf8 = proc.stdout.decode("utf-8")
        decoded_gbk = proc.stdout.decode("gbk")
        parsed_utf8 = json.loads(decoded_utf8)
        parsed_gbk = json.loads(decoded_gbk)
        self.assertEqual(parsed_utf8, parsed_gbk)
        self.assertEqual(parsed_utf8["CORE_READY"], "PASS")
        self.assertIn("tool_probes", parsed_utf8)

    def test_doctor_non_json_subprocess_under_forced_gbk_encoding(self) -> None:
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "gbk"
        env["PYTHONPATH"] = str(ROOT / "src")
        proc = subprocess.run(
            [sys.executable, str(ROOT / "scripts" / "doctor.py")],
            cwd=str(ROOT),
            env=env,
            capture_output=True,
            timeout=60,
        )
        stderr_text = proc.stderr.decode("utf-8", errors="replace")
        self.assertNotIn("UnicodeEncodeError", stderr_text)
        self.assertEqual(proc.returncode, 0, stderr_text)
        text = proc.stdout.decode("utf-8", errors="replace")
        self.assertIn("CORE_READY = PASS", text)
        self.assertIn("FINDINGS =", text)

    def test_doctor_main_handles_copyright_and_unicode_on_strict_gbk_streams(self) -> None:
        fake_result = {
            "CORE_READY": "PASS",
            "MODELING_READY": "PASS",
            "VALIDATION_READY": "PASS",
            "FIGURE_READY": "PASS",
            "PUBLICATION_READY": "PASS",
            "QIMEN_RUNTIME_ORIGIN": "PASS",
            "tool_probes": {
                "latex": {
                    "available": True,
                    "status": "FOUND",
                    "detail": "XeTeX 3.141592653 Copyright © 2025 Hàn Thế Thành • Δ≥0",
                },
                "perl": {
                    "available": True,
                    "status": "FOUND",
                    "detail": "Copyright © 1987-2025, Larry Wall",
                },
            },
            "findings": [],
        }
        # 1. TextIOWrapper with GBK (supports reconfigure)
        raw_buf = io.BytesIO()
        gbk_wrapper = io.TextIOWrapper(raw_buf, encoding="gbk", errors="strict")
        with (
            patch.object(doctor_module, "run_doctor", return_value=fake_result),
            patch.object(sys, "stdout", gbk_wrapper),
        ):
            rc = doctor_module.main(["--json"])
            gbk_wrapper.flush()
        self.assertEqual(rc, 0)
        parsed = json.loads(raw_buf.getvalue().decode("gbk"))
        self.assertIn("©", parsed["tool_probes"]["latex"]["detail"])
        self.assertIn("ế", parsed["tool_probes"]["latex"]["detail"])
        self.assertIn("Δ", parsed["tool_probes"]["latex"]["detail"])

        # 2. Non-reconfigurable strict GBK stream (exercises pure fallback path)
        strict_stream = _NonReconfigurableGBKStream()
        with (
            patch.object(doctor_module, "run_doctor", return_value=fake_result),
            patch.object(sys, "stdout", strict_stream),
        ):
            rc2 = doctor_module.main(["--json"])
        self.assertEqual(rc2, 0)
        parsed2 = json.loads(strict_stream.getvalue_bytes().decode("gbk"))
        self.assertEqual(parsed2["tool_probes"]["perl"]["detail"], fake_result["tool_probes"]["perl"]["detail"])

        # 3. _safe_print non-JSON fallback on non-reconfigurable GBK stream
        strict_text_stream = _NonReconfigurableGBKStream()
        doctor_module._safe_print("Banner © 2025 Hàn Thế Thành", stream=strict_text_stream)
        rendered = strict_text_stream.getvalue_bytes().decode("gbk")
        self.assertIn("Banner", rendered)
        self.assertIn("2025", rendered)


class StrategyAdvisorGeneralizationTests(unittest.TestCase):
    def test_reexport_and_no_hardcoded_problem_giveaways_in_source(self) -> None:
        self.assertIs(
            fidelity.recommend_modeling_strategy,
            strategy_advisor.recommend_modeling_strategy,
        )
        self.assertIs(
            fidelity.render_modeling_strategy_markdown,
            strategy_advisor.render_modeling_strategy_markdown,
        )
        self.assertIs(
            fidelity.profile_project_datasets,
            strategy_advisor.profile_project_datasets,
        )
        forbidden = (
            "抽样检测方法得到",
            "通过问题 1",
            "通过问题1",
            "零配件",
            "半成品",
            "调换损失",
            "货量",
            "种植",
        )
        for src_path in (
            ROOT / "src" / "cumcm_lab" / "paper_agent" / "strategy_advisor.py",
            ROOT / "src" / "cumcm_lab" / "paper_agent" / "fidelity.py",
        ):
            content = src_path.read_text(encoding="utf-8")
            for token in forbidden:
                self.assertNotIn(
                    token,
                    content,
                    f"Hardcoded problem giveaway {token!r} leaked in {src_path.name}",
                )

    def test_unseen_english_apmcm_multi_family_problem(self) -> None:
        apmcm_problem = """# 2026 APMCM Problem A: Thermal Management and Resilient Energy Dispatch
Problem 1: Formulate a coupled ordinary differential equation (ODE) model for heat generation and conductive-convective dissipation across battery cells, and calibrate kinetic parameters from experimental temperature curves.
Problem 2: Build a constrained mixed-integer linear programming schedule to allocate coolant pumps and shift backup generators to minimize peak operating cost subject to capacity and temperature constraints.
Problem 3: Forecast hourly ambient thermal load over the next 72 hours using five-year historical time-series logs and evaluate seasonal regime shifts during heatwaves.
Problem 4: Construct a comprehensive multi-criteria evaluation index to score, rank, and cluster 40 regional cooling architectures across safety, capital cost, and thermal uniformity.
"""
        strat = strategy_advisor.recommend_modeling_strategy(apmcm_problem)
        self.assertEqual(strat["language"], "en")
        self.assertEqual(strat["question_count"], 4)
        self.assertEqual([q["question_id"] for q in strat["questions"]], ["Q1", "Q2", "Q3", "Q4"])
        self.assertEqual(strat["questions"][0]["structure_family"], "mechanistic_dynamical")
        self.assertEqual(strat["questions"][0]["domain"], "mechanism")
        self.assertEqual(strat["questions"][1]["structure_family"], "constrained_optimization")
        self.assertEqual(strat["questions"][1]["domain"], "optimization")
        self.assertEqual(strat["questions"][2]["structure_family"], "time_series_forecasting")
        self.assertEqual(strat["questions"][2]["domain"], "prediction")
        self.assertEqual(strat["questions"][3]["structure_family"], "multicriteria_evaluation")
        self.assertEqual(strat["questions"][3]["domain"], "evaluation")

        # Validate C-R-F cards and ensure zero 2024-B leakage
        for q in strat["questions"]:
            crf = q["crf_innovation_card"]
            for key in ("pain_point", "candidate_structure", "rival_structure", "mechanism", "falsifier_plan"):
                self.assertTrue(str(crf.get(key) or "").strip(), f"Empty C-R-F field {key} on {q['question_id']}")
        self.assertIn("Modeling Strategy & C-R-F Structural Innovation Plan", strat["markdown_report"])
        for leaked in ("零配件", "半成品", "调换损失", "种植", "货量"):
            self.assertNotIn(leaked, strat["markdown_report"])
        # Cross-lingual KB retrieval should find relevant historical problems
        self.assertTrue(len(strat["similar_historical_problems"]) >= 1)

    def test_unseen_english_inference_sampling_stochastic_and_uncertainty_tasks(self) -> None:
        en_problem = """# 2026 APMCM Problem C: Urban Transit Policy and Reserve Planning
Task 1: Examine whether congestion pricing is associated with transit ridership changes using panel regression and ANOVA, controlling for confounders and reporting effect sizes with 95% confidence intervals.
Task 2: Design a sequential acceptance sampling plan that minimizes expected inspection sample size while rejecting lots above the defect threshold at 95% confidence and bounding Type I and Type II errors.
Task 3: Formulate a multi-stage Markov dynamic programming policy for bus fleet maintenance and rework across serial service stages to minimize expected lifecycle cost.
Task 4: Assuming the ridership elasticities estimated in Task 1 carry sampling uncertainty, propagate posterior uncertainty into the reserve policy and minimize downside CVaR regret.
"""
        strat = strategy_advisor.recommend_modeling_strategy(en_problem)
        self.assertEqual(strat["language"], "en")
        self.assertEqual([q["question_id"] for q in strat["questions"]], ["Q1", "Q2", "Q3", "Q4"])
        self.assertEqual(strat["questions"][0]["structure_family"], "statistical_inference")
        self.assertEqual(strat["questions"][0]["domain"], "statistical_inference")
        self.assertEqual(strat["questions"][1]["structure_family"], "statistical_inference")
        self.assertEqual(strat["questions"][1]["domain"], "statistical_decision")
        self.assertEqual(strat["questions"][2]["structure_family"], "stochastic_sequential_decision")
        self.assertEqual(strat["questions"][2]["domain"], "stochastic_production_optimization")
        self.assertEqual(strat["questions"][3]["structure_family"], "stochastic_sequential_decision")
        self.assertEqual(strat["questions"][3]["domain"], "uncertainty_propagation_robust_decision")
        self.assertIn("Wald Sequential Probability Ratio Test", strat["markdown_report"])

    def test_unseen_chinese_multi_family_problem(self) -> None:
        zh_problem = """# 城市绿色基础设施评估与应急调度研究
问题一：基于多维度统计指标构建综合评价体系，对30个城市的绿色转型水平进行打分、排名与聚类分级。
问题二：建立污染物扩散与衰减动力学微分方程模型，结合监测数据标定扩散系数与衰减速率。
问题三：检验限行政策实施前后空气质量是否存在显著差异，建立多元回归模型控制气象混杂因素并报告效应量与置信区间。
问题四：在车辆容量与预算约束下，建立应急物资配送路径与调度整数规划模型以最小化总响应时间。
"""
        strat = strategy_advisor.recommend_modeling_strategy(zh_problem)
        self.assertEqual(strat["language"], "zh")
        self.assertEqual([q["question_id"] for q in strat["questions"]], ["Q1", "Q2", "Q3", "Q4"])
        self.assertEqual(strat["questions"][0]["domain"], "evaluation")
        self.assertEqual(strat["questions"][1]["domain"], "mechanism")
        self.assertEqual(strat["questions"][2]["domain"], "statistical_inference")
        self.assertEqual(strat["questions"][3]["domain"], "optimization")
        for leaked in ("零配件", "半成品", "调换损失", "货量", "种植"):
            self.assertNotIn(leaked, strat["markdown_report"])

    def test_data_profiles_diagnostics_and_english_kb_matching(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            raw_dir = root / "data" / "raw"
            raw_dir.mkdir(parents=True, exist_ok=True)
            # Small sample (N=12), missingness >= 20%, zero-inflation >= 25%, high CV, collinear x1/x2
            rows = [
                "id,x1,x2,demand",
                "1,1.0,2.0,0",
                "2,2.0,4.0,0",
                "3,3.0,6.0,0",
                "4,4.0,8.0,5",
                "5,5.0,10.0,0",
                "6,6.0,12.0,180",
                "7,7.0,14.0,NA",
                "8,8.0,16.0,NA",
                "9,9.0,18.0,NA",
                "10,10.0,20.0,2",
                "11,11.0,22.0,3",
                "12,12.0,24.0,4",
            ]
            (raw_dir / "telemetry.csv").write_text("\n".join(rows) + "\n", encoding="utf-8")

            kb_dir = root / "knowledge" / "cumcm-history" / "index"
            kb_dir.mkdir(parents=True, exist_ok=True)
            kb_rows = [
                {
                    "contest": "APMCM",
                    "year": "2025",
                    "problem_code": "A",
                    "stable_id": "APMCM-2025-A-Q1",
                    "title": "Battery Thermal ODE Modeling",
                    "summary": "Develop a coupled ODE thermal dissipation model for battery packs",
                    "tags": ["mechanistic_model", "physical_modeling"],
                    "baselines": ["Linearized lumped thermal model"],
                    "candidate_models": ["Coupled ODE with RK45/Radau verification"],
                    "risks": ["Unchecked numerical stiffness"],
                },
                {
                    "contest": "MCM",
                    "year": "2025",
                    "problem_code": "C",
                    "stable_id": "MCM-2025-C-Q1",
                    "title": "Forecasting Regional Energy Load",
                    "summary": "Forecast daily electricity load with seasonal regime shifts",
                    "tags": ["forecasting", "time_series"],
                    "baselines": ["Seasonal naive"],
                    "candidate_models": ["Regime-gated hybrid forecast"],
                    "risks": ["Chronological data leakage"],
                },
            ]
            (kb_dir / "questions.jsonl").write_text(
                "\n".join(json.dumps(r) for r in kb_rows) + "\n",
                encoding="utf-8",
            )

            profiles = strategy_advisor.profile_project_datasets(root)
            self.assertEqual(len(profiles), 1)
            prof = profiles[0]
            self.assertEqual(prof["n_rows"], 12)
            self.assertGreaterEqual(prof["missing_rate"], 0.20)
            self.assertGreaterEqual(prof["zero_rate"], 0.20)
            self.assertGreaterEqual(prof["cv"], 1.0)
            self.assertGreaterEqual(prof["max_abs_corr"], 0.99)

            strat = strategy_advisor.recommend_modeling_strategy(
                "Q1: Develop a coupled ODE thermal model for battery packs and forecast daily load.",
                data_profiles=profiles,
                bundle_root=root,
            )
            notes_joined = "\n".join(strat["data_regime_notes"]).lower()
            self.assertIn("missingness", notes_joined)
            self.assertIn("zero-inflation", notes_joined)
            self.assertIn("heavy-tail", notes_joined)
            self.assertIn("small sample", notes_joined)
            self.assertIn("collinearity", notes_joined)
            pids = [item["problem_id"] for item in strat["similar_historical_problems"]]
            self.assertIn("APMCM-2025-A", pids)


class EvaluationMethodSelectionWiringTests(unittest.TestCase):
    def test_explicit_config_preserves_behavior_and_records_selection_diagnostics(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, config_path, config = _prepare_eval_project(Path(tmp), "a")
            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_eval_figures,
            ):
                summary = run_evaluation_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
            self.assertEqual(summary.selected_weight_method, "entropy")
            self.assertEqual(summary.selected_evaluation_method, "topsis")
            self.assertEqual(summary.project_state, "VALIDATED")
            sel_path = project / "analysis" / f"{summary.experiment_id}-Q1-method-selection.json"
            sel_payload = json.loads(sel_path.read_text(encoding="utf-8"))
            self.assertEqual(sel_payload["selection_mode"], "explicit")
            self.assertEqual(sel_payload["auto_resolved_fields"], [])
            self.assertIn("structural_selection", sel_payload)
            self.assertEqual(
                sel_payload["structural_selection"]["selected_weight_method"],
                "entropy",
            )
            self.assertEqual(
                sel_payload["structural_selection"]["selected_evaluation_method"],
                "topsis",
            )
            self.assertTrue(sel_payload["matches_structural_recommendation"])
            sel_md = (project / "analysis" / f"{summary.experiment_id}-Q1-method-selection.md").read_text(
                encoding="utf-8"
            )
            self.assertIn("select_evaluation_methods", sel_md)

    def test_auto_mode_selects_equal_and_topsis_for_scheme_selection(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, config_path, config = _prepare_eval_project(Path(tmp), "a")
            config["task"]["type"] = "scheme_selection"
            config["task"]["purpose"] = "Select the best alternative by distance to ideal point."
            config["weighting"]["methods"] = "auto"
            config["weighting"]["selected_method"] = "auto"
            config["evaluation"]["methods"] = "auto"
            config["evaluation"]["selected_method"] = "auto"
            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_eval_figures,
            ):
                summary = run_evaluation_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
            self.assertEqual(summary.selected_weight_method, "equal")
            self.assertEqual(summary.selected_evaluation_method, "topsis")
            self.assertEqual(summary.project_state, "VALIDATED")
            sel_path = project / "analysis" / f"{summary.experiment_id}-Q1-method-selection.json"
            sel_payload = json.loads(sel_path.read_text(encoding="utf-8"))
            self.assertEqual(sel_payload["selection_mode"], "auto")
            self.assertEqual(
                set(sel_payload["auto_resolved_fields"]),
                {
                    "weighting.methods",
                    "weighting.selected_method",
                    "evaluation.methods",
                    "evaluation.selected_method",
                },
            )
            self.assertIn("weighted_score", sel_payload["candidate_evaluation_methods"])
            self.assertIn("topsis", sel_payload["candidate_evaluation_methods"])

    def test_auto_mode_detects_high_correlation_and_selects_critic(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, config_path, config = _prepare_eval_project(Path(tmp), "a")
            # Overwrite data with strongly correlated indicators (r > 0.99 between innovation and resilience)
            data_path = project / "data" / "raw" / "fixture-a-data.csv"
            corr_rows = [
                "object_id,object_name,innovation,service,cost,emissions,resilience",
                "S1,Scheme 1,60,72,52,34,60.2",
                "S2,Scheme 2,68,85,46,29,67.8",
                "S3,Scheme 3,75,70,58,36,75.3",
                "S4,Scheme 4,82,80,41,25,81.9",
                "S5,Scheme 5,89,76,49,31,89.1",
                "S6,Scheme 6,95,88,38,22,94.9",
            ]
            data_path.write_text("\n".join(corr_rows) + "\n", encoding="utf-8")
            config["task"]["type"] = "comprehensive_ranking"
            config["task"]["purpose"] = "Rank regional options objectively."
            config["weighting"]["methods"] = []
            config["weighting"]["selected_method"] = ""
            config["evaluation"]["methods"] = []
            config["evaluation"]["selected_method"] = ""
            with patch(
                "src.cumcm_lab.evaluation._workflow_finalize.generate_evaluation_figures",
                side_effect=_fake_eval_figures,
            ):
                summary = run_evaluation_pipeline(
                    project=project,
                    config=config,
                    config_path=config_path,
                )
            self.assertEqual(summary.selected_weight_method, "critic")
            self.assertEqual(summary.selected_evaluation_method, "weighted_score")
            self.assertEqual(summary.project_state, "VALIDATED")
            sel_path = project / "analysis" / f"{summary.experiment_id}-Q1-method-selection.json"
            sel_payload = json.loads(sel_path.read_text(encoding="utf-8"))
            self.assertEqual(sel_payload["selection_mode"], "auto")
            self.assertTrue(sel_payload["selection_context"]["high_indicator_correlation"])
            self.assertEqual(sel_payload["structural_selection"]["selected_weight_method"], "critic")

    def test_auto_mode_rejects_unsourced_ahp_fail_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project, _, config = _prepare_eval_project(Path(tmp), "a")
            config["weighting"]["methods"] = "auto"
            config["weighting"]["selected_method"] = "auto"
            config["weighting"]["ahp"] = {
                "matrix_file": "data/raw/ahp.csv",
                "source": "",
                "confirmed_by_human": True,
            }
            with self.assertRaisesRegex(ValueError, "source is not recorded"):
                resolve_evaluation_selection(project=project, config=config)


if __name__ == "__main__":
    unittest.main()
