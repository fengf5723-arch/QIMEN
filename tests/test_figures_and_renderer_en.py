"""Comprehensive tests for bilingual publication-grade figures and English domain paper rendering."""

from __future__ import annotations

import csv
import json
import re
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from cumcm_lab.figures.caption import build_caption
from cumcm_lab.figures.consistency import (
    FigureConsistencyError,
    audit_formal_figure,
    validate_purpose,
)
from cumcm_lab.figures.editable_svg import build as build_editable_svg
from cumcm_lab.figures.export import combined_qa, export_figure
from cumcm_lab.figures.figure_review import review as review_figure_workflow
from cumcm_lab.figures.figure_workflow import prepare as prepare_figure_workflow
from cumcm_lab.figures.planner import PlanningRequest, evidence_keys, plan_figures
from cumcm_lab.figures.spec import sha256_file
from cumcm_lab.figures.style import (
    LATIN_SANS,
    LATIN_SERIF,
    PROFILES,
    publication_style,
    rc_params,
    resolve_language,
)
from cumcm_lab.reporting import paper_renderer
from cumcm_lab.reporting.paper_renderer import (
    render_evaluation_fragments,
    render_optimization_fragments,
    render_prediction_fragments,
    render_statistics_fragments,
    result_fragment_findings,
)
from tests.modeling_reasoning_helpers import install_reasoning_contract


REPO_ROOT = Path(__file__).resolve().parents[1]
CJK_OR_FULLWIDTH_RE = re.compile(r"[\u2e80-\u9fff\uf900-\ufaff\u3000-\u303f\uff00-\uffef]")
CJK_FONTS = {"SimSun", "Microsoft YaHei", "SimHei", "FangSong", "KaiTi"}


def _assert_zero_cjk(testcase: unittest.TestCase, text: str, label: str = "") -> None:
    matches = CJK_OR_FULLWIDTH_RE.findall(text)
    testcase.assertEqual(
        [],
        matches,
        f"Unexpected CJK/fullwidth characters in {label or 'English output'}: {matches[:10]}",
    )


class EnglishFigureStyleAndExportTests(unittest.TestCase):
    def tearDown(self) -> None:
        plt.close("all")

    def test_language_resolution_and_zh_backward_compatibility(self) -> None:
        self.assertEqual("zh", resolve_language())
        self.assertEqual("zh", resolve_language("zh"))
        for token in ("en", "english", "apmcm", "mcm", "icm", "2026 APMCM"):
            self.assertEqual("en", resolve_language(token), token)
        self.assertEqual("en", resolve_language(contest="APMCM"))
        self.assertEqual("en", resolve_language(context={"contest": "MCM/ICM"}))
        self.assertEqual("zh", resolve_language(context={"contest": "APMCM", "language": "zh"}))

        zh_rc = rc_params("single_column")
        self.assertEqual(zh_rc, rc_params("single_column", language="zh"))
        self.assertIn("SimSun", zh_rc["font.sans-serif"][:6])
        self.assertLess(
            zh_rc["font.sans-serif"].index("SimSun"),
            zh_rc["font.sans-serif"].index("Arial"),
        )

    def test_english_rc_params_prioritizes_latin_fonts_ahead_of_cjk(self) -> None:
        for lang in ("en", "english", "apmcm", "mcm"):
            rc = rc_params("competition_double_column", language=lang)
            self.assertEqual(list(LATIN_SERIF), rc["font.serif"][:2])
            self.assertEqual(list(LATIN_SANS), rc["font.sans-serif"][:3])
            self.assertEqual(list(LATIN_SERIF), rc["font.family"][:2])
            for cjk_font in ("SimSun", "Microsoft YaHei", "SimHei"):
                self.assertGreater(
                    rc["font.sans-serif"].index(cjk_font),
                    rc["font.sans-serif"].index("DejaVu Sans"),
                )
                self.assertGreater(
                    rc["font.serif"].index(cjk_font),
                    rc["font.serif"].index("DejaVu Serif"),
                )

    def test_english_publication_style_exports_editable_svg_and_png(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_base = Path(tmp) / "apmcm_dispatch"
            with publication_style("competition_single_column", language="en") as prof:
                self.assertEqual(PROFILES["competition_single_column"], prof)
                self.assertEqual("Arial", plt.rcParams["font.sans-serif"][0])
                fig, ax = plt.subplots(figsize=prof.figsize)
                fig.subplots_adjust(left=0.22, right=0.95, bottom=0.24, top=0.88)
                ax.plot([1, 2, 3, 4], [14.2, 11.8, 10.1, 9.4], label="MILP Schedule")
                ax.plot([1, 2, 3, 4], [16.0, 14.9, 13.8, 13.1], label="Greedy Baseline")
                ax.set_xlabel("Planning Horizon (days)")
                ax.set_ylabel("Dispatch Cost (kUSD)")
                ax.legend(loc="upper right")
                manifest = export_figure(
                    fig,
                    out_base,
                    profile=prof,
                    provenance={"contest": "APMCM", "language": "en"},
                )
            self.assertTrue(combined_qa(manifest).passed, manifest)
            svg_path = out_base.with_suffix(".svg")
            png_path = out_base.with_suffix(".png")
            self.assertTrue(svg_path.is_file())
            self.assertTrue(png_path.is_file())
            self.assertGreater(png_path.stat().st_size, 1500)
            svg_text = svg_path.read_text(encoding="utf-8")
            self.assertIn("<text", svg_text)
            self.assertIn("Planning Horizon (days)", svg_text)
            self.assertIn("Dispatch Cost (kUSD)", svg_text)
            _assert_zero_cjk(self, svg_text, "exported English SVG")


class EnglishCaptionConsistencyAndWorkflowTests(unittest.TestCase):
    def test_english_caption_has_zero_cjk_and_exact_academic_structure(self) -> None:
        full_caption = build_caption(
            figure_id="Figure 1",
            purpose="Compare out-of-sample load error across rolling forecast horizons",
            xlabel="Forecast Horizon (hours)",
            ylabel="RMSE",
            series=["Linear Drift", "Naive Persistence"],
            comparison="Evaluated under identical rolling origins",
            trend="Error grows sublinearly beyond 12 hours",
            units="MW",
            claim="Drift reduces error at 24 hours",
            numbers={"rmse_24h": 4.125, "horizon": 24},
            panels={"a": "Point error", "b": "Interval width"},
            language="en",
        )
        for key, value in full_caption.items():
            _assert_zero_cjk(self, value, f"caption[{key}]")
        self.assertIn("Axes: Forecast Horizon (hours); RMSE", full_caption["methods"])
        self.assertIn("Series: Linear Drift, Naive Persistence", full_caption["methods"])
        self.assertIn("Comparison: Evaluated under identical rolling origins", full_caption["methods"])
        self.assertIn("rmse_24h=4.125", full_caption["text"])
        self.assertIn("(Unit: MW)", full_caption["text"])
        self.assertIn("Trends hold within the registered experimental domain.", full_caption["text"])

        minimal_caption = build_caption(
            figure_id="Figure 2",
            purpose="Illustrate boundary flux decay across refined spatial grids",
            contest="APMCM",
        )
        self.assertEqual(
            "Data derived from registered experimental runs.",
            minimal_caption["methods"],
        )
        self.assertEqual(
            "Trends hold within the registered experimental domain.",
            minimal_caption["limitations"],
        )
        _assert_zero_cjk(self, minimal_caption["text"], "minimal APMCM caption")

    def test_consistency_catches_lazy_english_generic_purposes(self) -> None:
        lazy_purposes = [
            "Draw a chart of the results for Question 1",
            "Plot a curve showing the model output values",
            "Make a chart of the evaluation scores",
            "This figure is just a diagram of our steps",
            "Schematic only for visual presentation",
        ]
        for bad in lazy_purposes:
            with self.subTest(purpose=bad):
                with self.assertRaisesRegex(FigureConsistencyError, "FIGURE_PURPOSE_GENERIC"):
                    validate_purpose(bad)

        caption = build_caption(
            figure_id="Fig. 3",
            purpose="Quantify feasible cost reduction across battery capacity bounds",
            xlabel="Battery Capacity",
            ylabel="Total Cost",
            units="kUSD",
            numbers={"min_cost": 18.4},
            language="en",
        )
        report = audit_formal_figure(
            purpose="Quantify feasible cost reduction across battery capacity bounds",
            values=[24.0, 20.5, 18.4],
            caption=caption["text"],
            source_status="formal",
            claim_value=18.4,
            displayed_value=18.4,
        )
        self.assertTrue(report["passed"])

    def test_planner_supports_english_and_emits_zero_cjk(self) -> None:
        plan = plan_figures(
            PlanningRequest(
                task_type="optimization",
                claim_type="decision",
                core_conclusion="Selected storage capacity lies on the evaluated Pareto frontier.",
                available_evidence=evidence_keys(["feasible_points", "frontier", "scenarios"]),
                contest="APMCM",
            )
        )
        self.assertEqual("en", plan["language"])
        self.assertEqual("FIGURES_SELECTED", plan["decision"])
        _assert_zero_cjk(self, json.dumps(plan, ensure_ascii=False), "English figure plan")

    def test_figure_workflow_and_review_english_mode_zero_cjk(self) -> None:
        import sys
        from types import SimpleNamespace
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            science = {
                "title": "Rolling Dispatch Verification Workflow",
                "subtitle": "Coupled primal residual and grid-refinement checks",
                "footer": "Source: registered run EXP-Q1-001",
                "caption": "Figure 1 Verification workflow linking formulation, solver execution, and independent primal residual checks.",
                "objects": {
                    "formulation": {
                        "kind": "node",
                        "label": "MILP Formulation",
                        "role": "primary",
                        "provenance": "Model equations (1)-(4)",
                    },
                    "solver": {
                        "kind": "node",
                        "label": "HiGHS Branch-and-Cut",
                        "role": "secondary",
                        "provenance": "EXP-Q1-001 solver log",
                    },
                    "audit": {
                        "kind": "node",
                        "label": "Primal Residual Check",
                        "role": "feasible",
                        "provenance": "constraints.csv",
                    },
                },
                "relations": {
                    "solve_step": {
                        "source": "formulation",
                        "target": "solver",
                        "label": "canonical matrix",
                    },
                    "verify_step": {
                        "source": "solver",
                        "target": "audit",
                        "label": "incumbent vector",
                    },
                },
            }
            science_path = root / "science.json"
            science_path.write_text(json.dumps(science, indent=2) + "\n", encoding="utf-8")
            intent = {
                "schema_version": 1,
                "contest": "APMCM",
                "language": "en",
                "figure_id": "fig-dispatch-overview",
                "figure_type": "overview",
                "message": "Independent residual audit separates solver output from verified feasibility.",
                "reader_task": "Trace how the incumbent vector is checked before entering the manifest.",
                "original_idea": "Explicit verification gate after solver termination.",
                "acceptance": "All three stages and directed transitions remain editable and readable.",
                "science_source": {
                    "path": "science.json",
                    "sha256": sha256_file(science_path),
                },
                "required_objects": ["formulation", "solver", "audit"],
                "required_relations": ["solve_step", "verify_step"],
                "layout_hints": {"layers": [["formulation"], ["solver"], ["audit"]]},
                "page_target": {"width_mm": 165, "minimum_text_pt": 7.0},
            }
            intent_path = root / "intent.json"
            intent_path.write_text(json.dumps(intent, indent=2) + "\n", encoding="utf-8")

            concepts = prepare_figure_workflow(intent_path, root / "concepts", language="en")
            self.assertTrue(concepts)
            _assert_zero_cjk(
                self,
                (root / "concepts" / "concepts.json").read_text(encoding="utf-8"),
                "English concepts.json",
            )
            selected_path = root / "selected-concept.json"
            selected_path.write_text(json.dumps(concepts[0], indent=2) + "\n", encoding="utf-8")

            out_dir = root / "built"
            build_editable_svg(intent_path, selected_path, out_dir)
            _assert_zero_cjk(self, (out_dir / "figure.svg").read_text(encoding="utf-8"), "figure.svg")

            try:
                import pymupdf
            except ImportError as exc:
                raise unittest.SkipTest(f"PyMuPDF unavailable: {exc}") from exc

            cairo_mod = None
            try:
                import cairosvg as _real_cairosvg

                cairo_mod = _real_cairosvg
            except (ImportError, OSError):
                def _svg2pdf(*, bytestring: bytes, write_to: str | None = None) -> bytes | None:
                    with pymupdf.open(stream=bytestring, filetype="svg") as svg_doc:
                        pdf_bytes = svg_doc.convert_to_pdf()
                    if write_to is not None:
                        Path(write_to).write_bytes(pdf_bytes)
                        return None
                    return pdf_bytes

                def _svg2png(*, bytestring: bytes, write_to: str, scale: float = 2.0) -> None:
                    px_scale = scale * (96.0 / 72.0)
                    with pymupdf.open(stream=bytestring, filetype="svg") as svg_doc:
                        svg_doc[0].get_pixmap(matrix=pymupdf.Matrix(px_scale, px_scale)).save(write_to)

                cairo_mod = SimpleNamespace(svg2pdf=_svg2pdf, svg2png=_svg2png)

            with patch.dict(sys.modules, {"cairosvg": cairo_mod}):
                report = review_figure_workflow(intent_path, out_dir, language="en")
            self.assertTrue(report["automated_passed"], report["findings"])
            _assert_zero_cjk(self, (out_dir / "review.json").read_text(encoding="utf-8"), "review.json")
            with pymupdf.open(out_dir / "page.pdf") as doc:
                page_text = doc[0].get_text()
                self.assertIn("QIMEN / Scientific Figure Workflow Review", page_text)
                self.assertIn("Candidate preview sheet", page_text)
                _assert_zero_cjk(self, page_text, "page.pdf text")


class EnglishPaperRendererTests(unittest.TestCase):
    def test_paper_renderer_module_stays_below_750_lines(self) -> None:
        renderer_path = REPO_ROOT / "src" / "cumcm_lab" / "reporting" / "paper_renderer.py"
        line_count = len(renderer_path.read_text(encoding="utf-8").splitlines())
        self.assertLess(line_count, 750, f"paper_renderer.py has {line_count} lines (must be < 750)")
        self.assertTrue(callable(paper_renderer.render_template))
        self.assertTrue(callable(paper_renderer.realize_approved_content))
        self.assertTrue(callable(paper_renderer.result_fragment_findings))

    def test_english_prediction_fragments_zero_cjk_and_exact_numbers(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {
                "contest": "APMCM",
                "questions": {
                    "Q1": {
                        "selected_model": "drift",
                        "source_experiment": "EXP-Q1-001",
                        "forecast_horizon": 6,
                        "metrics": {"rmse": 2.345, "mae": 1.875, "smape": 5.12},
                        "baseline_comparison": {
                            "baseline_model": "last_value",
                            "primary_metric": "rmse",
                            "relative_improvement": 0.184,
                        },
                        "future_predictions_file": "outputs/tables/Q1-future.csv",
                        "backtest_predictions_file": "outputs/tables/Q1-backtest.csv",
                        "validation": ["analysis/Q1-rolling-backtest.json"],
                        "limitations": ["Forecasts assume historical load seasonality persists over the 6-step horizon."],
                    }
                },
            }
            manifest_path = root / "outputs" / "results-manifest.json"
            manifest_path.parent.mkdir(parents=True)
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            install_reasoning_contract(root, "Q1", "EXP-Q1-001", selected_model="drift")

            paths = render_prediction_fragments(
                manifest_path=manifest_path,
                question_id="Q1",
                output_directory=root / "paper",
                review_directory=root / "review",
                language="en",
            )
            self.assertEqual(5, len(paths))
            for path in paths:
                content = path.read_text(encoding="utf-8")
                _assert_zero_cjk(self, content, path.name)
                self.assertNotIn("```json", content)
            results_md = (root / "paper" / "Q1-results.md").read_text(encoding="utf-8")
            for expected in ("2.345", "1.875", "5.12%", "18.40%", "EXP-Q1-001", "model estimate"):
                self.assertIn(expected, results_md)

    def test_english_optimization_fragments_honest_optimality_and_zero_cjk(self) -> None:
        for status, proven in (("time_limit", False), ("optimal", True)):
            with self.subTest(status=status), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                manifest = {
                    "questions": {
                        "Q2": {
                            "result_type": "optimization",
                            "selected_model": "microgrid_milp",
                            "source_experiment": "EXP-Q2-001",
                            "task_type": "mixed_integer_programming",
                            "objective_sense": "minimize",
                            "objective_value": 142.75,
                            "solver": {"used": "ortools"},
                            "solution_status": status,
                            "proven_optimal": proven,
                            "relative_gap": 0.0312 if not proven else 0.0,
                            "runtime_seconds": 1.48,
                            "formulation_summary": {
                                "variable_count": 48,
                                "integer_variable_count": 12,
                                "binary_variable_count": 12,
                                "constraint_count": 36,
                            },
                            "feasibility": {
                                "feasible": True,
                                "maximum_bound_violation": 0.0,
                                "maximum_integrality_violation": 0.0,
                                "maximum_constraint_violation": 1e-12,
                                "objective_recalculation_error": 0.0,
                            },
                            "decision_variables_file": "outputs/tables/Q2-decisions.csv",
                            "constraint_check_file": "outputs/tables/Q2-constraints.csv",
                            "baseline_comparison": {
                                "method": "greedy_dispatch",
                                "feasible": True,
                                "objective_value": 168.5,
                            },
                            "sensitivity": ["outputs/tables/Q2-sensitivity.csv"],
                            "validation": ["analysis/Q2-feasibility.json"],
                            "limitations": ["Piecewise-constant hourly load neglects sub-minute inverter transients."],
                        }
                    }
                }
                manifest_path = root / "outputs" / "results-manifest.json"
                manifest_path.parent.mkdir(parents=True)
                manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
                install_reasoning_contract(root, "Q2", "EXP-Q2-001", selected_model="microgrid_milp")

                paths = render_optimization_fragments(
                    manifest_path=manifest_path,
                    question_id="Q2",
                    output_directory=root / "paper",
                    review_directory=root / "review",
                    language="en",
                )
                self.assertEqual(6, len(paths))
                for path in paths:
                    content = path.read_text(encoding="utf-8")
                    _assert_zero_cjk(self, content, path.name)
                    self.assertNotIn("`True`", content)
                    self.assertNotIn("`False`", content)
                sol_md = (root / "paper" / "Q2-optimization-solution.md").read_text(encoding="utf-8")
                self.assertIn("142.75", sol_md)
                self.assertIn("168.5", sol_md)
                if not proven:
                    self.assertIn("feasible candidate rather than a proven optimum", sol_md)
                    self.assertIn("0.0312", sol_md)
                    self.assertNotIn("globally optimal", sol_md.lower())
                else:
                    self.assertIn("certified optimal", sol_md)

    def test_english_evaluation_fragments_zero_cjk_and_no_dict_dumps(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest = {
                "questions": {
                    "Q3": {
                        "result_type": "evaluation",
                        "selected_model": "entropy_weight+topsis",
                        "source_experiment": "EXP-Q3-001",
                        "task_type": "ranking",
                        "task_purpose": "Rank regional microgrid resilience-cost alternatives.",
                        "indicator_summary": [
                            {
                                "indicator_id": "I1",
                                "name": "Grid Resilience",
                                "direction": "benefit",
                                "unit": None,
                                "data_source": "",
                            },
                            {
                                "indicator_id": "I2",
                                "name": "Annualized Cost",
                                "direction": "cost",
                                "unit": "MUSD",
                                "data_source": "Table 2",
                            },
                        ],
                        "preprocessing_summary": {"alignment": "cost_inverted", "missing_imputed": 0},
                        "selected_weight_method": "entropy_weight",
                        "selected_evaluation_method": "topsis",
                        "normalization_method": "min_max",
                        "object_count": 12,
                        "indicator_count": 2,
                        "weights": {"I1": 0.58, "I2": 0.42},
                        "weight_sum": 1.0,
                        "baseline_comparison": {"baseline_method": "equal_weight", "top1_match": True},
                        "rank_stability": {
                            "spearman": 0.945,
                            "kendall": 0.848,
                            "top_k_consistency": 1.0,
                        },
                        "ranking_file": "outputs/tables/Q3-ranking.csv",
                        "score_file": "outputs/tables/Q3-scores.csv",
                        "weight_file": "outputs/tables/Q3-weights.csv",
                        "stability_file": "outputs/tables/Q3-stability.csv",
                        "top_objects": [
                            {"rank": 1, "object_name": "Region Alpha", "score": 0.872},
                            {"rank": 2, "object_name": "Region Beta", "score": 0.791},
                        ],
                        "unresolved_warnings": [],
                        "validation": ["analysis/Q3-stability.json"],
                        "limitations": ["Entropy weights reflect sample dispersion across the 12 evaluated regions."],
                    }
                }
            }
            manifest_path = root / "outputs" / "results-manifest.json"
            manifest_path.parent.mkdir(parents=True)
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
            install_reasoning_contract(root, "Q3", "EXP-Q3-001", selected_model="entropy_weight+topsis")

            paths = render_evaluation_fragments(
                manifest_path=manifest_path,
                question_id="Q3",
                output_directory=root / "paper",
                review_directory=root / "review",
                contest="MCM",
            )
            self.assertEqual(7, len(paths))
            for path in paths:
                content = path.read_text(encoding="utf-8")
                _assert_zero_cjk(self, content, path.name)
                self.assertNotIn("{'", content)
            res_md = (root / "paper" / "Q3-evaluation-results.md").read_text(encoding="utf-8")
            stab_md = (root / "paper" / "Q3-evaluation-stability.md").read_text(encoding="utf-8")
            self.assertIn("Region Alpha", res_md)
            self.assertIn("0.872", res_md)
            self.assertIn("0.945", stab_md)
            self.assertIn("0.848", stab_md)

    def test_english_statistics_fragments_zero_cjk_no_json_dumps_and_non_causal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "apmcm-stat"
            tables_dir = project / "outputs" / "tables"
            run_dir = project / "experiments" / "runs" / "EXP-Q4-001"
            tables_dir.mkdir(parents=True)
            run_dir.mkdir(parents=True)
            install_reasoning_contract(project, "Q4", "EXP-Q4-001", selected_model="ols")

            def _write_csv(suffix: str, fieldnames: list[str], rows: list[dict[str, object]]) -> str:
                p = tables_dir / f"EXP-Q4-001-{suffix}.csv"
                with p.open("w", encoding="utf-8", newline="") as fh:
                    writer = csv.DictWriter(fh, fieldnames=fieldnames)
                    writer.writeheader()
                    writer.writerows(rows)
                return p.relative_to(project).as_posix()

            coef_rel = _write_csv(
                "coefficients",
                ["term", "estimate", "standard_error", "statistic", "p_value", "ci_lower", "ci_upper", "source_model"],
                [
                    {
                        "term": "solar_share",
                        "estimate": "1.42",
                        "standard_error": "0.21",
                        "statistic": "6.76",
                        "p_value": "0.0001",
                        "ci_lower": "1.00",
                        "ci_upper": "1.84",
                        "source_model": "ols",
                    }
                ],
            )
            diag_rel = _write_csv("diagnostics", ["metric", "value"], [{"metric": "max_vif", "value": "1.35"}])
            comp_rel = _write_csv("model-comparison", ["model", "rmse"], [{"model": "ols", "rmse": "0.84"}])
            hyp_rel = _write_csv(
                "hypothesis-results",
                ["hypothesis_id", "test", "term", "statistic", "p_value", "adjusted_p_value", "rejected", "ci_lower", "ci_upper"],
                [
                    {
                        "hypothesis_id": "H1",
                        "test": "t_test",
                        "term": "solar_share",
                        "statistic": "6.76",
                        "p_value": "0.0001",
                        "adjusted_p_value": "0.0002",
                        "rejected": "True",
                        "ci_lower": "1.00",
                        "ci_upper": "1.84",
                    }
                ],
            )
            eff_rel = _write_csv(
                "effect-sizes",
                ["effect", "term", "estimate", "ci_lower", "ci_upper", "source_model", "interpretation"],
                [
                    {
                        "effect": "partial_eta_sq",
                        "term": "solar_share",
                        "estimate": "0.36",
                        "ci_lower": "0.19",
                        "ci_upper": "0.51",
                        "source_model": "ols",
                        "interpretation": "large",
                    }
                ],
            )
            snap_path = run_dir / "warnings-snapshot.json"
            snap_path.write_text(json.dumps({"schema_version": 1, "warnings": []}), encoding="utf-8")

            manifest = {
                "contest": "APMCM",
                "questions": {
                    "Q4": {
                        "result_type": "statistics",
                        "status": "validated",
                        "source_experiment": "EXP-Q4-001",
                        "analysis_objective": "adjusted_association",
                        "model_type": "ols",
                        "sample_size": 120,
                        "outcome": "grid_stability_index",
                        "predictors": ["solar_share"],
                        "controls": ["peak_demand"],
                        "coefficients_file": coef_rel,
                        "diagnostics_file": diag_rel,
                        "model_comparison_file": comp_rel,
                        "hypothesis_results_file": hyp_rel,
                        "effect_sizes_file": eff_rel,
                        "primary_results": {
                            "solar_share_beta": 1.42,
                            "confidence_interval": [1.0, 1.84],
                            "adjusted_p_value": 0.0002,
                        },
                        "validation": {
                            "status": "passed",
                            "gates": {g: True for g in paper_renderer.STATISTICS_VALIDATION_GATES},
                            "details": {
                                "multiple_testing_required": True,
                                "out_of_sample_r2": 0.61,
                            },
                        },
                        "robustness": {"hc3_standard_error": 0.23, "bootstrap_replicates": 500},
                        "warning_snapshot_file": snap_path.relative_to(project).as_posix(),
                        "limitations": ["Cross-sectional regional data cannot rule out unobserved institutional confounders."],
                    }
                },
            }
            manifest_path = project / "outputs" / "results-manifest.json"
            manifest_path.write_text(json.dumps(manifest), encoding="utf-8")

            paths = render_statistics_fragments(
                manifest_path=manifest_path,
                question_id="Q4",
                output_directory=project / "paper",
                review_directory=project / "review",
                warnings_path=snap_path,
                synthetic=False,
                language="en",
            )
            self.assertEqual(8, len(paths))
            for path in paths:
                content = path.read_text(encoding="utf-8")
                _assert_zero_cjk(self, content, path.name)
                self.assertNotIn("```json", content, f"Raw JSON dump found in {path.name}")
            results_md = (project / "paper" / "Q4-statistics-results.md").read_text(encoding="utf-8")
            for expected in ("1.42", "[1, 1.84]", "0.0002", "0.36", "95% CI Lower", "Adjusted p-value"):
                self.assertIn(expected, results_md)
            lim_md = (project / "paper" / "Q4-statistics-limitations.md").read_text(encoding="utf-8")
            self.assertIn("do not establish causality", lim_md)

    def test_english_epistemic_gate_blocks_overclaims(self) -> None:
        opt_findings = result_fragment_findings(
            {"result_type": "optimization", "proven_optimal": False, "solution_status": "feasible"},
            "Within the scope of the registered results, this heuristic schedule is globally optimal.",
            language="en",
        )
        self.assertIn("EMPIRICAL_TO_GLOBAL_OPTIMUM", opt_findings)

        stat_findings = result_fragment_findings(
            {"result_type": "statistics"},
            "Within the scope of the registered results, higher X causes Y to increase.",
            language="en",
        )
        self.assertIn("ASSOCIATION_TO_CAUSAL", stat_findings)

        pred_findings = result_fragment_findings(
            {"result_type": "prediction"},
            "Within the scope of the registered results, this model estimate has a guaranteed forecast.",
            language="en",
        )
        self.assertIn("PREDICTION_GUARANTEE_UPGRADE", pred_findings)


if __name__ == "__main__":
    unittest.main()
