from __future__ import annotations

import tempfile
import unittest
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np

from cumcm_lab.figures.academic_svg import render_academic_svg
from cumcm_lab.figures.backend import detect_backends
from cumcm_lab.figures.export import combined_qa, export_figure
from cumcm_lab.figures.qa import inspect_figure_object
from cumcm_lab.figures.runner import render_from_spec
from cumcm_lab.figures.spec import sha256_file
from cumcm_lab.figures.style import PROFILES
from cumcm_lab.figures.templates import TEMPLATE_RENDERERS, render_template
from tests.test_claim_semantics_failure_driven import _claim, _contract, _ledger


FIXTURES = {
    "trend-uncertainty": {
        "x": [1, 2, 3, 4],
        "y": [0.3, 0.45, 0.62, 0.78],
        "lower": [0.22, 0.35, 0.51, 0.66],
        "upper": [0.39, 0.56, 0.72, 0.86],
        "threshold": 0.7,
    },
    "model-comparison": {
        "labels": ["Baseline", "Model A", "Model B"],
        "values": [0.82, 0.74, 0.69],
        "lower": [0.78, 0.70, 0.65],
        "upper": [0.86, 0.78, 0.73],
        "selected_index": 2,
    },
    "residual-diagnostic": {
        "fitted": np.linspace(1, 8, 16),
        "residuals": np.asarray([0.2, -0.1, 0.05, 0.3, -0.4, 0.1, -0.2, 0.15, 0.02, -0.08, 0.18, -0.12, 0.06, 0.11, -0.19, 0.03]),
    },
    "sensitivity-robustness": {
        "labels": ["-10% demand", "+10% demand", "low capacity", "high cost"],
        "values": [9.4, 10.8, 8.9, 9.7],
        "baseline": 10.0,
    },
    "pareto-feasible-region": {
        "x": [1, 2, 2.5, 3, 4],
        "y": [8, 6, 7, 4.8, 4.6],
        "feasible": [False, True, False, True, True],
        "frontier": [False, True, False, True, True],
        "selected_index": 3,
    },
    "heatmap-ranking-stability": {
        "matrix": [[1.0, 0.9, 0.7], [0.9, 1.0, 0.8], [0.7, 0.8, 1.0]],
        "row_labels": ["Method A", "Method B", "Equal weight"],
        "column_labels": ["A", "B", "EW"],
    },
    "structure-path-2d3d": {
        "nodes": [
            {"id": "s", "x": 0, "y": 0, "terminal": True, "label": "S"},
            {"id": "a", "x": 1, "y": 1, "label": "A"},
            {"id": "b", "x": 2, "y": 0.6, "label": "B"},
            {"id": "t", "x": 3, "y": 1.2, "terminal": True, "label": "T"},
        ],
        "edges": [["s", "a"], ["a", "b"], ["b", "t"], ["s", "b"]],
        "path_edges": [["s", "a"], ["a", "b"], ["b", "t"]],
    },
    "mechanism-strategy": {
        "nodes": [
            {"id": "input", "x": 0.12, "y": 0.62, "label": "Registered input", "role": "input"},
            {"id": "assumption", "x": 0.38, "y": 0.62, "label": "Assumption", "role": "assumption"},
            {"id": "calc", "x": 0.64, "y": 0.62, "label": "Calculation", "role": "calculation"},
            {"id": "evidence", "x": 0.88, "y": 0.62, "label": "Evidence", "role": "evidence"},
        ],
        "edges": [
            {"source": "input", "target": "assumption"},
            {"source": "assumption", "target": "calc"},
            {"source": "calc", "target": "evidence"},
        ],
    },
    "threshold-phase": {
        "x": [0.1, 0.25, 0.42, 0.6, 0.8],
        "y": [1.8, 2.4, 4.9, 5.0, 5.02],
        "x_threshold": 0.42,
        "phase_labels": ["growth region", "stable region"],
    },
    "search-space-compression": {
        "stages": ["Original", "Monotonicity", "Pruning", "Local search"],
        "counts": [1000000, 20000, 1200, 50],
    },
    "bar-chart": {
        "labels": ["B0", "Ours"],
        "values": [12.0, 8.1],
        "baseline_index": 0,
        "proposed_index": 1,
        "ylabel": "time / s",
    },
    "boxplot": {
        "groups": [[1.1, 1.2, 1.0, 1.3], [0.8, 0.9, 0.85, 0.95]],
        "labels": ["baseline", "proposed"],
        "ylabel": "error",
    },
    "trajectory": {
        "x": [0.0, 1.0, 2.0, 2.5],
        "y": [0.0, 0.4, 0.2, 1.0],
        "equal_aspect": True,
    },
    "coverage-region": {
        "sites": [[0.0, 0.0], [1.0, 0.0], [0.5, 0.8]],
        "radius": 0.7,
        "domain_radius": 1.8,
    },
    "convergence": {
        "iteration": [1, 2, 3, 4, 5],
        "objective": [10.0, 6.0, 4.2, 3.8, 3.7],
        "baseline": [10.0, 8.5, 7.9, 7.6, 7.5],
    },
}


class FigureRenderingTests(unittest.TestCase):
    def tearDown(self) -> None:
        plt.close("all")

    def test_competition_paper_profiles_are_explicit(self) -> None:
        expected = {
            "competition_single_column",
            "competition_double_column",
            "competition_full_width",
            "full_page_figure",
        }
        self.assertTrue(expected.issubset(PROFILES))
        self.assertLess(PROFILES["competition_single_column"].width_mm, PROFILES["competition_double_column"].width_mm)
        self.assertLessEqual(PROFILES["competition_double_column"].width_mm, PROFILES["competition_full_width"].width_mm)
        self.assertGreater(PROFILES["full_page_figure"].height_mm, PROFILES["competition_full_width"].height_mm)

    def test_all_competition_templates_render_at_declared_size(self) -> None:
        self.assertEqual(25, len(TEMPLATE_RENDERERS))
        for template_id, data in FIXTURES.items():
            profile = "double_column" if template_id == "residual-diagnostic" else "single_column"
            with self.subTest(template_id=template_id):
                figure = render_template(template_id, data, profile)
                expected = PROFILES[profile].figsize
                self.assertAlmostEqual(expected[0], figure.get_figwidth(), places=6)
                self.assertAlmostEqual(expected[1], figure.get_figheight(), places=6)
                report = inspect_figure_object(figure, profile)
                self.assertTrue(report.passed, report.to_dict())
                plt.close(figure)

    def test_export_bundle_contains_editable_svg_pdf_and_png(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            figure = render_template("trend-uncertainty", FIXTURES["trend-uncertainty"])
            manifest = export_figure(
                figure,
                Path(directory) / "trend",
                profile="single_column",
                provenance={"fixture": True},
            )
            self.assertEqual({"svg", "pdf", "png"}, {item["format"] for item in manifest["outputs"]})
            self.assertTrue(combined_qa(manifest).passed, manifest)
            svg = (Path(directory) / "trend.svg").read_text(encoding="utf-8")
            self.assertIn("<text", svg)

    def test_pareto_preserves_evaluated_points_and_rejects_infeasible_selection(self) -> None:
        data = dict(FIXTURES["pareto-feasible-region"])
        figure = render_template("pareto-feasible-region", data)
        self.assertEqual([], list(figure.axes[0].lines))
        labels = figure.axes[0].get_legend_handles_labels()[1]
        self.assertIn("Evaluated nondominated", labels)
        data["selected_index"] = 0
        with self.assertRaisesRegex(ValueError, "must be feasible"):
            render_template("pareto-feasible-region", data)
        data["selected_index"] = 3
        data["frontier"] = [True, True, False, True, True]
        with self.assertRaisesRegex(ValueError, "cannot be infeasible"):
            render_template("pareto-feasible-region", data)

    def test_two_sided_sensitivity_preserves_outcome_endpoints(self) -> None:
        data = {"labels": ["Demand", "Capacity"], "baseline": 10,
                "low_values": [8, 11], "high_values": [13, 9],
                "low_label": "-10% input", "high_label": "+10% input"}
        figure = render_template("sensitivity-robustness", data)
        axis = figure.axes[0]
        endpoints = [bar.get_x() + bar.get_width() for bar in axis.patches]
        self.assertEqual([11, 8, 9, 13], endpoints)
        self.assertEqual(["Capacity", "Demand"], [t.get_text() for t in axis.get_yticklabels()])
        with self.assertRaisesRegex(ValueError, "high_values"):
            render_template("sensitivity-robustness", {"labels": ["Demand"], "low_values": [8]})

    def test_constraint_grid_requires_matching_finite_evidence(self) -> None:
        data = {"x": [0, 1, 2], "y": [0, 1, 2],
                "z": [[0, 1, 2], [1, 2, 3], [2, 3, 4]],
                "constraints": [{"values": [[-1, 0, 1]] * 3, "level": 0, "label": "Capacity"}],
                "feasible": [[True, True, False]] * 3}
        figure = render_template("parameter-contour", data)
        self.assertEqual(2, len(figure.axes))
        self.assertTrue(any(text.get_text() == "Capacity" for text in figure.axes[0].texts))
        data["constraints"][0]["values"] = [[1, 2]]
        with self.assertRaisesRegex(ValueError, "match the objective grid"):
            render_template("parameter-contour", data)

    def test_composite_contour_and_heatmap_keep_colorbars_inside_their_slots(self) -> None:
        from cumcm_lab.figures.runner import _render_multipanel
        data = {"x": [0, 1, 2], "y": [0, 1, 2],
                "z": [[0, 1, 2], [1, 2, 3], [2, 3, 4]], "colorbar_label": "Cost"}
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            for name, value in (("a", data), ("b", FIXTURES["heatmap-ranking-stability"])):
                (project / f"{name}.json").write_text(json.dumps(value), encoding="utf-8")
            spec = {"layout": {"preset": "HORIZONTAL_2", "panel_labels": {"a": "a", "b": "b"}},
                    "panels": [{"panel_id": "a", "source_ids": ["a"], "visual": "parameter-contour"},
                               {"panel_id": "b", "source_ids": ["b"], "visual": "heatmap-ranking-stability"}],
                    "source_evidence": [{"source_id": name, "path": f"{name}.json"} for name in ("a", "b")]}
            figure, _, templates = _render_multipanel(project=project, spec=spec, profile=PROFILES["double_column"])
            self.assertEqual(4, len(figure.axes))
            self.assertEqual(PROFILES["double_column"].font_size_pt, figure.axes[0].xaxis.label.get_fontsize())
            self.assertTrue(inspect_figure_object(figure, "double_column").passed)
            self.assertEqual(["parameter-contour", "heatmap-ranking-stability"], templates)
            boxes = [axis.get_position() for axis in figure.axes]
            self.assertTrue(all(not box.overlaps(other) for i, box in enumerate(boxes) for other in boxes[i + 1:]))
            for main_index, colorbar_index in ((0, 1), (2, 3)):
                self.assertLess(boxes[main_index].x1, boxes[colorbar_index].x0)

    def test_heatmap_preserves_shared_scale_and_axis_meanings(self) -> None:
        data = {"matrix": [[10, 20], [30, 40]], "row_labels": ["Low", "High"],
                "column_labels": ["A", "B"], "vmin": 0, "vmax": 100,
                "cmap": "viridis", "xlabel": "Budget", "ylabel": "Demand"}
        figure = render_template("heatmap-ranking-stability", data)
        axis = figure.axes[0]
        self.assertEqual((0, 100), axis.images[0].get_clim())
        self.assertEqual("Budget", axis.get_xlabel())
        self.assertEqual("Demand", axis.get_ylabel())
        self.assertEqual(["10.00", "20.00", "30.00", "40.00"], [t.get_text() for t in axis.texts])

    def test_export_preserves_size_even_with_global_tight_crop(self) -> None:
        import xml.etree.ElementTree as ET
        from PIL import Image
        figure = render_template("model-comparison", {"labels": ["A", "B"], "values": [1, 2]})
        with tempfile.TemporaryDirectory() as directory, matplotlib.rc_context({"savefig.bbox": "tight"}):
            base = Path(directory) / "fixed"
            manifest = export_figure(figure, base, profile="single_column", png_dpi=450)
            svg = ET.parse(base.with_suffix(".svg")).getroot()
            self.assertAlmostEqual(float(svg.get("width").removesuffix("pt")), 89 / 25.4 * 72, places=4)
            with Image.open(base.with_suffix(".png")) as image:
                self.assertLessEqual(abs(image.width - 89 / 25.4 * 450), 1)
            self.assertEqual(450, manifest["export_settings"]["raster_dpi"])

    def test_deterministic_comparison_renders_points_without_error_bars(self) -> None:
        from matplotlib.collections import LineCollection

        figure = render_template(
            "model-comparison",
            {"labels": ["A", "B", "C"], "values": [12.0, 9.5, 10.2], "selected_index": 1},
        )
        axis = figure.axes[0]
        self.assertFalse(any(isinstance(item, LineCollection) for item in axis.collections))
        self.assertFalse(any("p" in item.get_text().lower() for item in axis.texts))

    def test_small_annotation_is_a_blocking_qa_error(self) -> None:
        profile = PROFILES["single_column"]
        figure = plt.figure(figsize=profile.figsize)
        figure.text(0.5, 0.5, "too small", fontsize=4)
        report = inspect_figure_object(figure, profile)
        self.assertFalse(report.passed)
        self.assertIn("TEXT_TOO_SMALL", {item.code for item in report.findings})

    def test_missing_font_glyph_is_a_blocking_qa_error(self) -> None:
        profile = PROFILES["single_column"]
        figure = plt.figure(figsize=profile.figsize)
        figure.text(0.5, 0.5, "中文", fontfamily="DejaVu Sans")
        report = inspect_figure_object(figure, profile)
        self.assertFalse(report.passed)
        self.assertIn("FONT_GLYPH_MISSING", {item.code for item in report.findings})

    def test_academic_svg_is_editable_and_refuses_overwrite(self) -> None:
        scene = FIXTURES["mechanism-strategy"]
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "mechanism.svg"
            manifest = render_academic_svg(scene, output)
            self.assertEqual("academic_svg", manifest["backend"])
            self.assertIn("<text", output.read_text(encoding="utf-8"))
            with self.assertRaises(FileExistsError):
                render_academic_svg(scene, output)

    def test_backend_detection_is_explicit(self) -> None:
        statuses = detect_backends()
        self.assertTrue(statuses["matplotlib"].available)
        self.assertTrue(statuses["academic_svg"].available)
        self.assertIn("drawio", statuses)
        self.assertIn("matlab", statuses)

    def test_project_runner_requires_registered_hashed_panel_data(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            project = Path(directory)
            data_path = project / "data" / "panel.json"
            data_path.parent.mkdir(parents=True)
            data_path.write_text(
                json.dumps(FIXTURES["trend-uncertainty"]), encoding="utf-8"
            )
            claim_ledger = _ledger(
                _claim("登记样本中的估计越过阈值。", _contract())
            )
            ledger_path = project / "paper" / "strategy" / "Q1-claim-ledger.json"
            ledger_path.parent.mkdir(parents=True)
            ledger_path.write_text(json.dumps(claim_ledger), encoding="utf-8")
            spec = {
                "schema_version": 1,
                "figure_id": "FIG-Q1-01",
                "question_id": "Q1",
                "core_conclusion": "The registered estimate crosses the threshold.",
                "reviewer_question": "Is the crossing visible with uncertainty?",
                "why_figure": "The estimate and interval must be read together.",
                "evidence_role": "conclusion",
                "modality": "trend_uncertainty",
                "backend": "matplotlib",
                "claim_ids": ["Q1-C001"],
                "source_evidence": [
                    {
                        "source_id": "panel",
                        "path": "data/panel.json",
                        "sha256": sha256_file(data_path),
                        "evidence_type": "frozen_panel_snapshot",
                    }
                ],
                "epistemic_boundary": {
                    "allowed_claims": ["The point estimate crosses the threshold."],
                    "required_qualifiers": ["The interval remains visible."],
                    "forbidden_claims": ["The true value is proven above the threshold."],
                },
                "panels": [
                    {
                        "panel_id": "a",
                        "question": "Where is the crossing?",
                        "visual": "Estimate, interval, and threshold.",
                        "source_ids": ["panel"],
                    }
                ],
                "layout": {
                    "profile": "single_column",
                    "width_mm": 89,
                    "height_mm": 62,
                    "minimum_text_pt": 5.5,
                },
                "caption": {
                    "lead": "The point estimate crosses the threshold.",
                    "methods": "Values come from the frozen panel snapshot.",
                    "limitations": "The interval does not certify the true value.",
                },
                "qa": {"required_checks": ["source_hash", "paper_scale"]},
                "status": "planned",
            }
            spec_path = project / "specs" / "figure.json"
            spec_path.parent.mkdir(parents=True)
            spec_path.write_text(json.dumps(spec), encoding="utf-8")
            result = render_from_spec(
                project=project,
                spec_path=spec_path,
                panel_data_path=data_path,
                output_directory=project / "figures" / "q1",
            )
            self.assertTrue(result["automated_qa_passed"])
            self.assertTrue(result["rendered_spec"].is_file())
            self.assertEqual(3, len(result["outputs"]))
            from cumcm_lab.paper_agent.incremental import refresh_figure_layout
            before = {path: path.read_bytes() for path in [data_path, ledger_path, spec_path, *result["outputs"]]}
            revised = refresh_figure_layout(
                project=project, spec_path=spec_path,
                output_directory=project / "figures/relabelled",
                layout_updates={"panel_labels": {"a": "Registered estimate"}})
            self.assertEqual(before, {path: path.read_bytes() for path in before})
            self.assertTrue(revised["automated_qa_passed"])
            svg = next(path for path in revised["outputs"] if path.suffix == ".svg")
            self.assertIn("Registered estimate", svg.read_text(encoding="utf-8"))
            revised_spec = json.loads(revised["rendered_spec"].read_text(encoding="utf-8"))
            self.assertEqual(revised_spec["source_evidence"], spec["source_evidence"])
            self.assertEqual(revised_spec["claim_ids"], spec["claim_ids"])
            with self.assertRaisesRegex(ValueError, "FIGURE_LAYOUT_ONLY"):
                refresh_figure_layout(project=project, spec_path=spec_path,
                    output_directory=project / "figures/bad",
                    layout_updates={"data": [999]})


    def test_mechanism_strategy_boxes_and_coverage_region_polygons_render(self) -> None:
        mech_data = {
            "boxes": True,
            "stages": [{"x0": 0.05, "y0": 0.15, "width": 0.90, "height": 0.70, "label": "Stage I"}],
            "nodes": [
                {"id": "n1", "x": 0.25, "y": 0.5, "label": "Input", "sublabel": "x(t)", "role": "input"},
                {"id": "n2", "x": 0.75, "y": 0.5, "label": "Certificate", "sublabel": "D(S)<=tau", "role": "evidence"},
            ],
            "edges": [{"source": "n1", "target": "n2", "label": "Bi-Lipschitz"}],
        }
        fig1 = render_template("mechanism-strategy", mech_data, "single_column")
        self.assertTrue(inspect_figure_object(fig1, "single_column").passed)
        plt.close(fig1)

        geom_data = {
            "polygons": [{"vertices": [[0.0, 0.0], [2.0, 0.0], [1.5, 1.5], [0.0, 1.2]], "label": "Control Volume", "fill": True}],
            "rays": [{"start": [0.0, 0.0], "end": [1.5, 1.5], "label": "Ray 1"}],
            "annotations": [{"x": 0.8, "y": 0.4, "text": "theta"}],
        }
        fig2 = render_template("coverage-region", geom_data, "single_column")
        self.assertTrue(inspect_figure_object(fig2, "single_column").passed)
        plt.close(fig2)


if __name__ == "__main__":
    unittest.main()
