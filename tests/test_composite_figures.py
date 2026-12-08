"""Tests for publication-grade composite figure templates and grayscale QA preview."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
import warnings
from pathlib import Path

import matplotlib

matplotlib.use("Agg")

import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

from cumcm_lab.figures.composite_templates import COMPOSITE_TEMPLATE_RENDERERS, _beeswarm_offsets, _t_critical_95
from cumcm_lab.figures.export import combined_qa, export_figure
from cumcm_lab.figures.qa import inspect_export_bundle, inspect_figure_object
from cumcm_lab.figures.spec import sha256_file
from cumcm_lab.figures.style import PROFILES
from cumcm_lab.figures.templates import TEMPLATE_RENDERERS, render_template
from cumcm_lab.runtime.discovery import discover_fonts


EXPECTED_COMPOSITE_IDS = (
    "paired-raincloud",
    "cv-roc-ci",
    "taylor-diagram",
    "prediction-marginal-grid",
    "corr-split-violin",
    "shap-summary-combo",
)


def _sample_fixtures() -> dict[str, dict[str, object]]:
    rng = np.random.default_rng(12345)
    base = rng.normal(12.0, 1.4, size=24)
    proposed = base - rng.normal(1.8, 0.5, size=24)

    fpr_base = np.linspace(0.0, 1.0, 25)
    folds_a = [
        {"fpr": fpr_base, "tpr": np.clip(fpr_base ** (0.30 + 0.03 * k), 0.0, 1.0)}
        for k in range(5)
    ]
    folds_b = [
        {"fpr": fpr_base, "tpr": np.clip(fpr_base ** (0.50 + 0.03 * k), 0.0, 1.0)}
        for k in range(5)
    ]

    y_true = rng.normal(50.0, 8.0, size=60)
    y_pred = y_true * 0.96 + 2.0 + rng.normal(0.0, 1.9, size=60)

    n_per = 32
    f1_a = rng.normal(0.0, 1.0, size=n_per)
    f2_a = 0.7 * f1_a + rng.normal(0.0, 0.6, size=n_per)
    f3_a = -0.5 * f1_a + rng.normal(0.5, 0.8, size=n_per)
    f4_a = rng.normal(-0.2, 0.9, size=n_per)
    group_a = np.column_stack([f1_a, f2_a, f3_a, f4_a])

    f1_b = rng.normal(1.2, 0.9, size=n_per)
    f2_b = 0.6 * f1_b + rng.normal(0.4, 0.6, size=n_per)
    f3_b = -0.4 * f1_b + rng.normal(-0.3, 0.8, size=n_per)
    f4_b = rng.normal(0.6, 0.85, size=n_per)
    group_b = np.column_stack([f1_b, f2_b, f3_b, f4_b])
    features = np.vstack([group_a, group_b])
    group_labels = ["Control"] * n_per + ["Treatment"] * n_per

    feat_mat = rng.normal(0.0, 1.0, size=(48, 5))
    weights = np.array([1.2, -0.85, 0.55, 0.30, -0.15])
    shap_mat = feat_mat * weights + rng.normal(0.0, 0.12, size=feat_mat.shape)

    return {
        "paired-raincloud": {
            "groups": [base, proposed],
            "labels": ["Baseline", "Proposed"],
            "ylabel": "Dispatch cost (kUSD)",
            "paired": True,
            "highlight_index": 1,
        },
        "cv-roc-ci": {
            "models": [
                {"name": "Proposed", "folds": folds_a},
                {"name": "Baseline", "folds": folds_b},
            ],
            "xlabel": "False Positive Rate",
            "ylabel": "True Positive Rate",
        },
        "taylor-diagram": {
            "reference_std": 2.4,
            "models": [
                {"name": "Baseline", "std": 2.8, "corr": 0.78},
                {"name": "Model A", "std": 2.5, "corr": 0.89},
                {"name": "Proposed", "std": 2.35, "corr": 0.95},
            ],
        },
        "prediction-marginal-grid": {
            "y_true": y_true,
            "y_pred": y_pred,
            "xlabel": "Observed load (MW)",
            "ylabel": "Predicted load (MW)",
        },
        "corr-split-violin": {
            "features": features,
            "group_labels": group_labels,
            "feature_names": ["Load", "Solar", "Price", "Reserve"],
            "group_names": ["Baseline", "High-RES"],
        },
        "shap-summary-combo": {
            "shap_values": shap_mat,
            "feature_values": feat_mat,
            "feature_names": ["Temp", "Wind", "Demand", "Storage", "Tariff"],
        },
    }


class CompositeTemplatesTests(unittest.TestCase):
    def tearDown(self) -> None:
        plt.close("all")

    def test_composite_templates_registered_without_losing_existing(self) -> None:
        self.assertEqual(set(EXPECTED_COMPOSITE_IDS), set(COMPOSITE_TEMPLATE_RENDERERS))
        self.assertEqual(25, len(TEMPLATE_RENDERERS))
        for template_id in EXPECTED_COMPOSITE_IDS:
            self.assertIn(template_id, TEMPLATE_RENDERERS)
        for legacy_id in ("trend-uncertainty", "model-comparison", "parameter-contour", "convergence"):
            self.assertIn(legacy_id, TEMPLATE_RENDERERS)

    def test_all_six_templates_pass_qa_english_and_chinese_profiles(self) -> None:
        fixtures = _sample_fixtures()
        zh_overrides: dict[str, dict[str, object]] = {
            "paired-raincloud": {
                "labels": ["基线方案", "改进方案"],
                "ylabel": "调度成本（万元）",
                "language": "zh",
            },
            "cv-roc-ci": {
                "xlabel": "假阳性率",
                "ylabel": "真阳性率",
                "chance_label": "随机基线 (AUC = 0.500)",
                "language": "zh",
            },
            "taylor-diagram": {
                "reference_label": "实测参考",
                "std_label": "标准差",
                "corr_label": "相关系数",
                "language": "zh",
            },
            "prediction-marginal-grid": {
                "xlabel": "观测负荷（MW）",
                "ylabel": "预测负荷（MW）",
                "observation_label": "测试样本",
                "fit_label": "线性拟合",
                "language": "zh",
            },
            "corr-split-violin": {
                "feature_names": ["负荷", "光伏", "电价", "备用"],
                "group_names": ["常规组", "高渗透组"],
                "colorbar_label": "皮尔逊相关",
                "violin_ylabel": "特征取值",
                "language": "zh",
            },
            "shap-summary-combo": {
                "feature_names": ["温度", "风速", "负荷", "储能", "电价"],
                "bar_xlabel": "平均 |SHAP|",
                "beeswarm_xlabel": "SHAP 贡献值",
                "colorbar_label": "特征值",
                "language": "zh",
            },
        }
        for template_id in EXPECTED_COMPOSITE_IDS:
            for profile_name, lang_mode in (
                ("double_column", "en"),
                ("competition_double_column", "zh"),
            ):
                payload = dict(fixtures[template_id])
                if lang_mode == "en":
                    payload["language"] = "en"
                else:
                    payload.update(zh_overrides[template_id])
                with self.subTest(template_id=template_id, profile=profile_name, lang=lang_mode):
                    if lang_mode == "zh" and not discover_fonts()["chinese_font_available"] and not os.environ.get("CI"):
                        self.skipTest("No CJK font installed on host")
                    fig = render_template(template_id, payload, profile_name)
                    expected = PROFILES[profile_name].figsize
                    self.assertAlmostEqual(expected[0], fig.get_figwidth(), places=5)
                    self.assertAlmostEqual(expected[1], fig.get_figheight(), places=5)
                    report = inspect_figure_object(fig, profile_name)
                    error_codes = {f.code for f in report.findings if f.severity == "error"}
                    self.assertNotIn("TEXT_TOO_SMALL", error_codes, report.to_dict())
                    self.assertNotIn("TEXT_OUTSIDE_CANVAS", error_codes, report.to_dict())
                    self.assertNotIn("FONT_GLYPH_MISSING", error_codes, report.to_dict())
                    self.assertTrue(report.passed, report.to_dict())
                    plt.close(fig)

    def test_paired_raincloud_variants_and_validation(self) -> None:
        rng = np.random.default_rng(7)
        g1 = rng.normal(5.0, 0.8, 12)
        g2 = rng.normal(4.3, 0.7, 12)
        g3 = rng.normal(3.9, 0.6, 12)
        fig = render_template(
            "paired-raincloud",
            {"groups": [g1, g2, g3], "labels": ["M0", "M1", "M2"], "paired": True},
            "double_column",
        )
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

        with self.assertRaises(ValueError):
            render_template("paired-raincloud", {"groups": [g1]}, "double_column")
        with self.assertRaises(ValueError):
            render_template(
                "paired-raincloud",
                {"groups": [g1, g2[:8]], "paired": True},
                "double_column",
            )

    def test_cv_roc_ci_single_model_and_validation(self) -> None:
        fpr = np.linspace(0.0, 1.0, 15)
        folds = [{"fpr": fpr, "tpr": np.clip(fpr ** 0.35, 0.0, 1.0)} for _ in range(4)]
        fig = render_template("cv-roc-ci", {"folds": folds, "model_name": "GBDT"}, "double_column")
        legend_texts = [t.get_text() for t in fig.axes[0].get_legend().get_texts()]
        self.assertTrue(any("GBDT" in text and "AUC" in text for text in legend_texts))
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

        with self.assertRaises(ValueError):
            render_template("cv-roc-ci", {"folds": [{"fpr": [0.0, 1.5], "tpr": [0.0, 1.0]}]}, "double_column")
        with self.assertRaises(ValueError):
            render_template("cv-roc-ci", {}, "double_column")

    def test_taylor_diagram_raw_predictions_negative_corr_and_validation(self) -> None:
        rng = np.random.default_rng(99)
        ref = rng.normal(10.0, 2.0, 50)
        fig = render_template(
            "taylor-diagram",
            {
                "reference": ref,
                "normalize": True,
                "models": [
                    {"name": "Good", "predictions": ref * 0.95 + rng.normal(0.0, 0.4, 50)},
                    {"name": "Inverse", "predictions": -0.5 * ref + rng.normal(0.0, 1.5, 50)},
                ],
            },
            "double_column",
        )
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

        with self.assertRaises(ValueError):
            render_template(
                "taylor-diagram",
                {"reference_std": -1.0, "models": [{"name": "A", "std": 1.0, "corr": 0.5}]},
                "double_column",
            )
        with self.assertRaises(ValueError):
            render_template(
                "taylor-diagram",
                {"reference_std": 1.0, "models": [{"name": "A", "std": 1.0, "corr": 1.4}]},
                "double_column",
            )

    def test_prediction_marginal_grid_metrics_and_validation(self) -> None:
        y_true = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        y_pred = np.array([1.1, 1.9, 3.2, 3.8, 5.1, 5.9])
        fig = render_template(
            "prediction-marginal-grid",
            {"y_true": y_true, "y_pred": y_pred, "groups": ["A", "A", "A", "B", "B", "B"]},
            "double_column",
        )
        all_text = "\n".join(t.get_text() for ax in fig.axes for t in ax.texts)
        self.assertIn("RMSE =", all_text)
        self.assertIn("MAE =", all_text)
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

        with self.assertRaises(ValueError):
            render_template("prediction-marginal-grid", {"y_true": [1.0, 2.0], "y_pred": [1.0, 2.0]}, "double_column")
        with self.assertRaises(ValueError):
            render_template("prediction-marginal-grid", {"y_true": [1.0, 2.0, 3.0], "y_pred": [1.0, 2.0]}, "double_column")

    def test_corr_split_violin_explicit_matrix_and_validation(self) -> None:
        rng = np.random.default_rng(11)
        corr = np.array([[1.0, 0.6, -0.3], [0.6, 1.0, 0.2], [-0.3, 0.2, 1.0]])
        ga = rng.normal(0.0, 1.0, size=(20, 3))
        gb = rng.normal(0.8, 1.1, size=(18, 3))
        fig = render_template(
            "corr-split-violin",
            {
                "corr_matrix": corr,
                "feature_names": ["X1", "X2", "X3"],
                "group_a": ga,
                "group_b": gb,
                "group_names": ["Low", "High"],
            },
            "double_column",
        )
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

        with self.assertRaises(ValueError):
            render_template(
                "corr-split-violin",
                {"corr_matrix": [[1.0, 0.2]], "group_a": ga, "group_b": gb},
                "double_column",
            )
        with self.assertRaises(ValueError):
            render_template(
                "corr-split-violin",
                {"features": ga, "group_labels": ["A"] * 10 + ["B"] * 5 + ["C"] * 5},
                "double_column",
            )

    def test_shap_summary_combo_ranking_and_validation(self) -> None:
        rng = np.random.default_rng(21)
        fvals = rng.normal(0.0, 1.0, size=(30, 4))
        svals = np.column_stack([fvals[:, 0] * 0.1, fvals[:, 1] * 2.0, fvals[:, 2] * 0.5, fvals[:, 3] * 1.1])
        fig = render_template(
            "shap-summary-combo",
            {
                "shap_values": svals,
                "feature_values": fvals,
                "feature_names": ["F0", "F1", "F2", "F3"],
                "max_features": 3,
            },
            "double_column",
        )
        # Most important feature F1 should appear at the top (last y-tick)
        ytick_labels = [t.get_text() for t in fig.axes[0].get_yticklabels()]
        self.assertEqual(["F2", "F3", "F1"], ytick_labels)
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

        with self.assertRaises(ValueError):
            render_template(
                "shap-summary-combo",
                {"shap_values": svals, "feature_values": fvals[:, :3], "feature_names": ["A", "B", "C", "D"]},
                "double_column",
            )

    def test_export_grayscale_preview_optional_and_manifest_recorded(self) -> None:
        fixtures = _sample_fixtures()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fig = render_template("paired-raincloud", fixtures["paired-raincloud"], "double_column")
            default_base = root / "no_gray"
            manifest_default = export_figure(fig, default_base, profile="double_column")
            self.assertFalse((root / "no_gray.grayscale.png").exists())
            self.assertNotIn("grayscale_preview", manifest_default)
            self.assertEqual({"svg", "pdf", "png"}, {item["format"] for item in manifest_default["outputs"]})
            self.assertTrue(combined_qa(manifest_default).passed, manifest_default)

            gray_base = root / "with_gray"
            manifest_gray = export_figure(
                fig,
                gray_base,
                profile="double_column",
                grayscale_preview=True,
            )
            gray_path = root / "with_gray.grayscale.png"
            self.assertTrue(gray_path.is_file())
            with Image.open(gray_path) as gray_img, Image.open(root / "with_gray.png") as rgb_img:
                self.assertEqual("L", gray_img.mode)
                self.assertEqual(rgb_img.size, gray_img.size)
            self.assertIn("grayscale_preview", manifest_gray)
            self.assertEqual("with_gray.grayscale.png", manifest_gray["grayscale_preview"]["path"])
            self.assertEqual("L", manifest_gray["grayscale_preview"]["mode"])
            self.assertEqual(sha256_file(gray_path), manifest_gray["grayscale_preview"]["sha256"])
            self.assertIn("grayscale_png", {item["format"] for item in manifest_gray["outputs"]})
            self.assertTrue(combined_qa(manifest_gray).passed, manifest_gray)

            written_manifest = json.loads((root / "with_gray.manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest_gray["grayscale_preview"], written_manifest["grayscale_preview"])

            # Also verify grayscale_preview works when png is not requested in formats
            svg_only_base = root / "svg_only"
            manifest_svg = export_figure(
                fig,
                svg_only_base,
                profile="double_column",
                formats=("svg",),
                grayscale_preview=True,
            )
            svg_gray_path = root / "svg_only.grayscale.png"
            self.assertTrue(svg_gray_path.is_file())
            with Image.open(svg_gray_path) as gray_img:
                self.assertEqual("L", gray_img.mode)
            self.assertEqual(sha256_file(svg_gray_path), manifest_svg["grayscale_preview"]["sha256"])
            self.assertIn("qa", manifest_gray["grayscale_preview"])
            gray_qa = manifest_gray["grayscale_preview"]["qa"]
            self.assertIn("dynamic_range", gray_qa["metrics"])
            self.assertIn("std", gray_qa["metrics"])
            self.assertGreater(gray_qa["metrics"]["dynamic_range"], 35.0)
            plt.close(fig)

    def test_grayscale_qa_flags_symmetric_colormaps_and_low_contrast(self) -> None:
        fixtures = _sample_fixtures()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # Default SHAP uses monotonic viridis (delta_L > 150) -> no symmetry warning
            fig_viridis = render_template(
                "shap-summary-combo", fixtures["shap-summary-combo"], "double_column"
            )
            m_viridis = export_figure(
                fig_viridis, root / "shap_viridis", profile="double_column", grayscale_preview=True
            )
            qa_v = m_viridis["grayscale_preview"]["qa"]
            v_codes = {f["code"] for f in qa_v["findings"]}
            self.assertNotIn("GRAYSCALE_COLORMAP_SYMMETRY_RISK", v_codes)
            self.assertTrue(
                any(
                    c["name"] == "viridis" and c["luminance_delta"] > 150.0 and not c["symmetry_risk"]
                    for c in qa_v["metrics"]["colormaps"]
                ),
                qa_v["metrics"]["colormaps"],
            )
            plt.close(fig_viridis)

            # Explicitly requesting coolwarm triggers GRAYSCALE_COLORMAP_SYMMETRY_RISK
            fig_cool = render_template(
                "shap-summary-combo",
                {**fixtures["shap-summary-combo"], "cmap": "coolwarm"},
                "double_column",
            )
            m_cool = export_figure(
                fig_cool, root / "shap_coolwarm", profile="double_column", grayscale_preview=True
            )
            qa_c = m_cool["grayscale_preview"]["qa"]
            sym_findings = [
                f for f in qa_c["findings"] if f["code"] == "GRAYSCALE_COLORMAP_SYMMETRY_RISK"
            ]
            self.assertEqual(1, len(sym_findings), qa_c)
            self.assertEqual("warning", sym_findings[0]["severity"])
            self.assertIn("coolwarm", sym_findings[0]["message"])
            self.assertIn("delta_L=", sym_findings[0]["message"])
            self.assertIn(
                "GRAYSCALE_COLORMAP_SYMMETRY_RISK",
                {f.code for f in combined_qa(m_cool).findings},
            )
            self.assertTrue(combined_qa(m_cool).passed)
            plt.close(fig_cool)

            # corr-split-violin (RdBu_r) also surfaces colormap symmetry risk warning
            fig_corr = render_template(
                "corr-split-violin", fixtures["corr-split-violin"], "double_column"
            )
            m_corr = export_figure(
                fig_corr, root / "corr_rdbu", profile="double_column", grayscale_preview=True
            )
            qa_r = m_corr["grayscale_preview"]["qa"]
            self.assertIn(
                "GRAYSCALE_COLORMAP_SYMMETRY_RISK",
                {f["code"] for f in qa_r["findings"]},
            )
            plt.close(fig_corr)

            # Uniform low-contrast pale figure triggers GRAYSCALE_LOW_CONTRAST warning
            fig_low, ax_low = plt.subplots(figsize=PROFILES["single_column"].figsize)
            ax_low.plot([0, 1, 2], [0, 1, 0.5], color="#C8C8C8", linewidth=3.0)
            ax_low.set_axis_off()
            m_low = export_figure(
                fig_low,
                root / "low_contrast",
                profile="single_column",
                formats=("png",),
                grayscale_preview=True,
            )
            qa_low = m_low["grayscale_preview"]["qa"]
            self.assertLess(qa_low["metrics"]["dynamic_range"], 35.0)
            self.assertIn("GRAYSCALE_LOW_CONTRAST", {f["code"] for f in qa_low["findings"]})
            plt.close(fig_low)

    def test_taylor_diagram_rmsd_precision_legend_and_zero_overlap(self) -> None:
        # reference_std=54.0 -> 0.25*54 = 13.5, 0.75*54 = 40.5 (previously rounded to '14'/'40')
        fig_en = render_template(
            "taylor-diagram",
            {
                "reference_std": 54.0,
                "models": [
                    {"name": "Baseline", "std": 60.0, "corr": 0.78},
                    {"name": "Model A", "std": 56.0, "corr": 0.89},
                    {"name": "Proposed", "std": 53.0, "corr": 0.95},
                ],
                "title": "Model Skill",
                "language": "en",
            },
            "double_column",
        )
        axis = fig_en.axes[0]
        arc_texts = [t.get_text() for t in axis.texts]
        self.assertIn("13.5", arc_texts)
        self.assertIn("40.5", arc_texts)
        self.assertNotIn("14", arc_texts)

        legend_texts = [t.get_text() for t in axis.get_legend().get_texts()]
        self.assertIn("Centered RMSD", legend_texts)

        report_en = inspect_figure_object(fig_en, "double_column")
        self.assertTrue(report_en.passed, report_en.to_dict())
        self.assertEqual(0, report_en.metrics["annotation_overlap_count"], report_en.to_dict())
        plt.close(fig_en)

        # Chinese profile includes localized RMSD legend and passes with zero overlaps
        if not discover_fonts()["chinese_font_available"] and not os.environ.get("CI"):
            return
        fig_zh = render_template(
            "taylor-diagram",
            {
                "reference_std": 54.0,
                "models": [
                    {"name": "基线模型", "std": 58.0, "corr": 0.82},
                    {"name": "反向基线", "std": 45.0, "corr": -0.45},
                    {"name": "改进模型", "std": 53.5, "corr": 0.96},
                ],
                "reference_label": "实测参考",
                "std_label": "标准差",
                "corr_label": "相关系数",
                "language": "zh",
            },
            "competition_double_column",
        )
        zh_legend = [t.get_text() for t in fig_zh.axes[0].get_legend().get_texts()]
        self.assertIn("中心化 RMSD", zh_legend)
        report_zh = inspect_figure_object(fig_zh, "competition_double_column")
        self.assertTrue(report_zh.passed, report_zh.to_dict())
        self.assertEqual(0, report_zh.metrics["annotation_overlap_count"], report_zh.to_dict())
        plt.close(fig_zh)

    def test_cv_roc_ci_upper_envelope_anchoring_and_true_ci95_vs_sd(self) -> None:
        # Folds missing (0, 0) & (1, 1) and containing duplicate fpr with unsorted vertical segments
        folds = [
            {"fpr": [0.2, 0.2, 0.2, 0.6, 0.9], "tpr": [0.40, 0.78, 0.55, 0.88, 0.96]},
            {"fpr": [0.2, 0.2, 0.6, 0.9], "tpr": [0.70, 0.50, 0.82, 0.94]},
            {"fpr": [0.2, 0.2, 0.6, 0.9], "tpr": [0.74, 0.45, 0.85, 0.95]},
            {"fpr": [0.2, 0.2, 0.6, 0.9], "tpr": [0.82, 0.60, 0.91, 0.97]},
            {"fpr": [0.2, 0.2, 0.6, 0.9], "tpr": [0.66, 0.48, 0.80, 0.93]},
        ]
        # Default band_mode="ci95"
        fig_ci = render_template(
            "cv-roc-ci",
            {"folds": folds, "model_name": "RF", "grid_points": 101},
            "double_column",
        )
        ax_ci = fig_ci.axes[0]
        # Mean ROC line is the last line added (after chance line and fold lines)
        mean_line = [ln for ln in ax_ci.lines if ln.get_label().startswith("RF")][0]
        x_mean, y_mean = mean_line.get_xdata(), mean_line.get_ydata()
        # Anchored at exact (0, 0) and (1, 1)
        self.assertAlmostEqual(0.0, float(x_mean[0]), places=9)
        self.assertAlmostEqual(0.0, float(y_mean[0]), places=9)
        self.assertAlmostEqual(1.0, float(x_mean[-1]), places=9)
        self.assertAlmostEqual(1.0, float(y_mean[-1]), places=9)
        # Upper envelope at fpr=0.2 (index 20 on 101-point grid): mean of [0.78, 0.70, 0.74, 0.82, 0.66] = 0.74
        idx_02 = int(np.argmin(np.abs(x_mean - 0.2)))
        expected_vals = np.array([0.78, 0.70, 0.74, 0.82, 0.66])
        self.assertAlmostEqual(float(np.mean(expected_vals)), float(y_mean[idx_02]), places=6)

        # Verify shaded polygon half-width matches 95% Student-t CI (NOT +/- 1 SD)
        ci_poly = ax_ci.collections[0].get_paths()[0].vertices
        at_02 = ci_poly[np.isclose(ci_poly[:, 0], 0.2, atol=1e-6), 1]
        ci_half_actual = 0.5 * (float(np.max(at_02)) - float(np.min(at_02)))
        sd_expected = float(np.std(expected_vals, ddof=1))
        ci_half_expected = _t_critical_95(4) * sd_expected / np.sqrt(5.0)
        self.assertAlmostEqual(ci_half_expected, ci_half_actual, places=5)
        self.assertNotAlmostEqual(sd_expected, ci_half_actual, places=2)

        ci_legend = [t.get_text() for t in ax_ci.get_legend().get_texts()]
        self.assertTrue(any("95% CI" in text for text in ci_legend), ci_legend)
        self.assertTrue(inspect_figure_object(fig_ci, "double_column").passed)
        plt.close(fig_ci)

        # Explicit band_mode="sd"
        fig_sd = render_template(
            "cv-roc-ci",
            {"folds": folds, "model_name": "RF", "grid_points": 101, "band_mode": "sd"},
            "double_column",
        )
        ax_sd = fig_sd.axes[0]
        sd_poly = ax_sd.collections[0].get_paths()[0].vertices
        at_02_sd = sd_poly[np.isclose(sd_poly[:, 0], 0.2, atol=1e-6), 1]
        sd_half_actual = 0.5 * (float(np.max(at_02_sd)) - float(np.min(at_02_sd)))
        self.assertAlmostEqual(sd_expected, sd_half_actual, places=5)
        sd_legend = [t.get_text() for t in ax_sd.get_legend().get_texts()]
        self.assertTrue(any("±1 SD" in text for text in sd_legend), sd_legend)
        self.assertTrue(inspect_figure_object(fig_sd, "double_column").passed)
        plt.close(fig_sd)

        with self.assertRaises(ValueError):
            render_template("cv-roc-ci", {"folds": folds, "band_mode": "bogus"}, "double_column")

    def test_prediction_marginal_grid_rejects_conflicting_metrics_and_allows_extras(self) -> None:
        y_true = np.array([1.0, 2.0, 3.0, 4.0, 5.0, 6.0])
        y_pred = np.array([1.4, 1.7, 3.6, 3.3, 5.4, 5.5])
        residuals = y_pred - y_true
        rmse_true = float(np.sqrt(np.mean(residuals ** 2)))
        mae_true = float(np.mean(np.abs(residuals)))
        r2_true = float(1.0 - np.sum(residuals ** 2) / np.sum((y_true - np.mean(y_true)) ** 2))

        # Fabricated R^2 / RMSE / MAE exceeding 1e-2 tolerance must raise ValueError
        for bad_metrics in (
            {"r2": 0.999},
            {"R2": r2_true + 0.05},
            {"rmse": 0.01},
            {"MAE": mae_true + 0.2},
        ):
            with self.subTest(bad_metrics=bad_metrics), self.assertRaises(ValueError):
                render_template(
                    "prediction-marginal-grid",
                    {"y_true": y_true, "y_pred": y_pred, "metrics": bad_metrics},
                    "double_column",
                )

        # Consistent metrics within tolerance + custom extra metric (e.g., MAPE) succeed
        fig = render_template(
            "prediction-marginal-grid",
            {
                "y_true": y_true,
                "y_pred": y_pred,
                "metrics": {"r2": round(r2_true, 3), "MAPE": "12.4%", "Bias": 0.017},
            },
            "double_column",
        )
        all_text = "\n".join(t.get_text() for ax in fig.axes for t in ax.texts)
        self.assertIn(f"RMSE = {rmse_true:.3f}", all_text)
        self.assertIn(f"MAE = {mae_true:.3f}", all_text)
        self.assertIn("MAPE = 12.4%", all_text)
        self.assertIn("Bias = 0.017", all_text)
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

    def test_corr_split_violin_explicit_signs_and_luminance_contrast_text(self) -> None:
        rng = np.random.default_rng(19)
        corr = np.array(
            [
                [1.0, 0.65, -0.45, 0.002],
                [0.65, 1.0, -0.82, 0.12],
                [-0.45, -0.82, 1.0, -0.25],
                [0.002, 0.12, -0.25, 1.0],
            ]
        )
        ga = rng.normal(0.0, 1.0, size=(24, 4))
        gb = rng.normal(0.7, 1.0, size=(24, 4))
        fig = render_template(
            "corr-split-violin",
            {
                "corr_matrix": corr,
                "feature_names": ["A", "B", "C", "D"],
                "group_a": ga,
                "group_b": gb,
            },
            "double_column",
        )
        ax_left = fig.axes[0]
        cell_texts = {t.get_text(): t.get_color() for t in ax_left.texts if t.get_text() != "a"}
        self.assertIn("+0.65", cell_texts)
        self.assertIn("-0.45", cell_texts)
        self.assertIn("-0.82", cell_texts)
        self.assertIn("+0.12", cell_texts)
        self.assertIn("0.00", cell_texts)
        self.assertIn("1.00", cell_texts)
        # Dark extreme cells (-0.82, 1.00) must use white text; light cells (+0.12, 0.00) dark text
        self.assertEqual("white", cell_texts["1.00"])
        self.assertEqual("white", cell_texts["-0.82"])
        self.assertNotEqual("white", cell_texts["+0.12"])
        self.assertNotEqual("white", cell_texts["0.00"])
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

    def test_shap_beeswarm_deterministic_and_viridis_default(self) -> None:
        rng = np.random.default_rng(31)
        vals = rng.normal(0.0, 1.0, size=60)
        off1 = _beeswarm_offsets(vals)
        off2 = _beeswarm_offsets(vals)
        np.testing.assert_array_equal(off1, off2)
        self.assertLessEqual(float(np.max(np.abs(off1))), 0.35 + 1e-9)

        fixtures = _sample_fixtures()
        fig = render_template("shap-summary-combo", fixtures["shap-summary-combo"], "double_column")
        ax_right = fig.axes[1]
        self.assertEqual("viridis", ax_right.collections[0].cmap.name)
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)

    def test_paired_raincloud_tapered_kde_stats_and_multigroup_no_violin_crossing(self) -> None:
        fixtures = _sample_fixtures()
        # 2-group paired raincloud: tapered KDE ends at zero width + paired Delta & p annotation
        fig2 = render_template("paired-raincloud", fixtures["paired-raincloud"], "double_column")
        ax2 = fig2.axes[0]
        all_text = "\n".join(t.get_text() for t in ax2.texts)
        self.assertIn("Δ", all_text)
        self.assertIn("Wilcoxon", all_text)
        self.assertIn("p ", all_text)
        # Verify half-violin polygons taper smoothly to baseline (zero width at endpoints)
        violin_polys = [c for c in ax2.collections if hasattr(c, "get_paths") and len(c.get_paths()) > 0 and c.get_sizes().size == 0]
        self.assertEqual(2, len(violin_polys))
        for poly in violin_polys:
            verts = poly.get_paths()[0].vertices
            y_min_v, y_max_v = float(np.min(verts[:, 1])), float(np.max(verts[:, 1]))
            bottom_xs = verts[np.isclose(verts[:, 1], y_min_v, atol=1e-6), 0]
            top_xs = verts[np.isclose(verts[:, 1], y_max_v, atol=1e-6), 0]
            self.assertLess(float(np.ptp(bottom_xs)), 1e-6)
            self.assertLess(float(np.ptp(top_xs)), 1e-6)
        self.assertTrue(inspect_figure_object(fig2, "double_column").passed)
        plt.close(fig2)

        # >2 groups paired raincloud: paired lines never cross any half-violin polygon
        rng = np.random.default_rng(77)
        g1 = rng.normal(12.0, 1.0, 16)
        g2 = g1 - rng.normal(1.2, 0.4, 16)
        g3 = g2 - rng.normal(0.9, 0.3, 16)
        fig3 = render_template(
            "paired-raincloud",
            {"groups": [g1, g2, g3], "labels": ["M0", "M1", "M2"], "paired": True},
            "double_column",
        )
        ax3 = fig3.axes[0]
        violin_polys3 = [
            c for c in ax3.collections
            if hasattr(c, "get_paths") and len(c.get_paths()) > 0 and c.get_sizes().size == 0
        ]
        self.assertEqual(3, len(violin_polys3))
        min_violin_x = min(float(np.min(p.get_paths()[0].vertices[:, 0])) for p in violin_polys3)
        # Paired connecting lines have zorder=1 and span across groups
        paired_lines = [ln for ln in ax3.lines if ln.get_zorder() == 1]
        self.assertEqual(2 * 16, len(paired_lines))
        max_line_x = max(float(np.max(ln.get_xdata())) for ln in paired_lines)
        self.assertLess(max_line_x, min_violin_x)
        self.assertTrue(inspect_figure_object(fig3, "double_column").passed)
        plt.close(fig3)

    def test_all_six_templates_export_bundle_and_zero_tight_layout_warnings(self) -> None:
        fixtures = _sample_fixtures()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for template_id in EXPECTED_COMPOSITE_IDS:
                with self.subTest(template_id=template_id), warnings.catch_warnings(record=True) as caught:
                    warnings.simplefilter("always")
                    fig = render_template(
                        template_id, {**fixtures[template_id], "language": "en"}, "double_column"
                    )
                    manifest = export_figure(
                        fig,
                        root / template_id,
                        profile="double_column",
                        grayscale_preview=True,
                    )
                    plt.close(fig)
                    tight_warns = [w for w in caught if "tight_layout" in str(w.message).lower()]
                    self.assertEqual([], tight_warns)
                    self.assertTrue(manifest["object_qa"]["passed"], manifest["object_qa"])
                    self.assertTrue(manifest["bundle_qa"]["passed"], manifest["bundle_qa"])
                    saved_paths = [
                        root / item["path"]
                        for item in manifest["outputs"]
                        if item["format"] in {"svg", "pdf", "png"}
                    ]
                    self.assertTrue(inspect_export_bundle(saved_paths).passed)

    def test_taylor_diagram_rmsd_label_avoids_model_markers_and_tightens_left_margin(self) -> None:
        # reference_std=18.0 -> RMSD levels 4.5, 9, 13.5, 18; model 3 (green diamond) sits near 4.5 arc
        models = [
            {"name": "Baseline", "std": 20.5, "corr": 0.78},
            {"name": "Model A", "std": 19.0, "corr": 0.89},
            {"name": "Proposed", "std": 17.5, "corr": 0.96},
        ]
        fig = render_template(
            "taylor-diagram",
            {
                "reference_std": 18.0,
                "models": models,
                "title": "Forecast Skill Comparison",
                "language": "en",
            },
            "double_column",
        )
        axis = fig.axes[0]
        fig.canvas.draw()
        renderer = fig.canvas.get_renderer()

        # Left margin should be tightened relative to the legacy 0.17 wide_canvas margin
        self.assertLessEqual(axis.get_position().x0, 0.12)

        rmsd_texts = [t for t in axis.texts if t.get_text().strip()]
        self.assertIn("4.5", [t.get_text().strip() for t in rmsd_texts])

        # Collect display-pixel centers and marker radii for reference star + all model scatter points
        marker_pts: list[tuple[float, float, float]] = []
        ref_disp = axis.transData.transform((0.0, 18.0))
        marker_pts.append((float(ref_disp[0]), float(ref_disp[1]), 8.0))
        for item in models:
            theta_m = float(np.arccos(item["corr"]))
            disp = axis.transData.transform((theta_m, float(item["std"])))
            marker_pts.append((float(disp[0]), float(disp[1]), 6.0))

        for txt in rmsd_texts:
            bbox = txt.get_window_extent(renderer=renderer)
            for mx, my, rad in marker_pts:
                dx = max(bbox.x0 - mx, 0.0, mx - bbox.x1)
                dy = max(bbox.y0 - my, 0.0, my - bbox.y1)
                clearance = float(np.hypot(dx, dy))
                self.assertGreater(
                    clearance,
                    rad,
                    f"RMSD label {txt.get_text()!r} too close to marker (clearance={clearance:.2f}px <= {rad}px)",
                )

        report = inspect_figure_object(fig, "double_column")
        self.assertTrue(report.passed, report.to_dict())
        self.assertEqual(0, report.metrics["annotation_overlap_count"], report.to_dict())
        plt.close(fig)

    def test_corr_split_violin_legend_clears_all_violin_tops(self) -> None:
        rng = np.random.default_rng(2026)
        n = 36
        # Rightmost feature "Penalty" has elevated high values in "Peak" group right beneath the legend
        ga = np.column_stack(
            [
                rng.normal(0.0, 0.8, n),
                rng.normal(0.2, 0.9, n),
                rng.normal(-0.3, 0.7, n),
                rng.normal(0.5, 0.9, n),
            ]
        )
        gb = np.column_stack(
            [
                rng.normal(0.6, 0.8, n),
                rng.normal(0.9, 0.9, n),
                rng.normal(0.4, 0.7, n),
                rng.normal(2.2, 1.0, n),
            ]
        )
        corr = np.corrcoef(np.vstack([ga, gb]), rowvar=False)
        for profile_name in ("double_column", "competition_double_column"):
            with self.subTest(profile=profile_name):
                fig = render_template(
                    "corr-split-violin",
                    {
                        "corr_matrix": corr,
                        "feature_names": ["Load", "Delay", "Queue", "Penalty"],
                        "group_a": ga,
                        "group_b": gb,
                        "group_names": ["Normal", "Peak"],
                        "language": "en",
                    },
                    profile_name,
                )
                ax_right = fig.axes[1]
                fig.canvas.draw()
                renderer = fig.canvas.get_renderer()
                legend = ax_right.get_legend()
                self.assertIsNotNone(legend)
                legend_box = legend.get_window_extent(renderer=renderer)

                violin_polys = [
                    c
                    for c in ax_right.collections
                    if hasattr(c, "get_paths") and len(c.get_paths()) > 0 and c.get_sizes().size == 0
                ]
                self.assertEqual(8, len(violin_polys))
                all_y_data = np.concatenate(
                    [p.get_paths()[0].vertices[:, 1] for p in violin_polys]
                )
                y_span = float(np.max(all_y_data) - np.min(all_y_data))
                self.assertGreaterEqual(
                    ax_right.get_ylim()[1] - float(np.max(all_y_data)),
                    0.18 * y_span,
                )

                max_violin_y_px = max(
                    float(np.max(ax_right.transData.transform(p.get_paths()[0].vertices)[:, 1]))
                    for p in violin_polys
                )
                self.assertGreater(
                    legend_box.y0,
                    max_violin_y_px,
                    f"Legend bottom {legend_box.y0:.1f}px overlaps violin top {max_violin_y_px:.1f}px",
                )
                report = inspect_figure_object(fig, profile_name)
                self.assertTrue(report.passed, report.to_dict())
                self.assertEqual(0, report.metrics["annotation_overlap_count"], report.to_dict())
                plt.close(fig)

    def test_grayscale_qa_flags_similar_luminance_solid_lines_and_passes_when_distinguished(
        self,
    ) -> None:
        x = np.linspace(0.0, 10.0, 20)
        # ITU-R BT.601: #CC2E2E -> L ~= 93.8, #1E7E34 -> L ~= 90.0 (delta_L ~= 3.8 < 18)
        red_hex = "#CC2E2E"
        green_hex = "#1E7E34"

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            # 1. Two solid unlabeled-marker lines with similar luminance -> MUST warn
            fig_bad, ax_bad = plt.subplots(figsize=PROFILES["single_column"].figsize)
            ax_bad.plot(x, np.sin(x), color=red_hex, linestyle="-", label="Red Model")
            ax_bad.plot(x, np.cos(x), color=green_hex, linestyle="-", label="Green Model")
            ax_bad.legend()
            m_bad = export_figure(
                fig_bad,
                root / "similar_solid",
                profile="single_column",
                formats=("png",),
                grayscale_preview=True,
            )
            qa_bad = m_bad["grayscale_preview"]["qa"]
            sim_findings = [
                f for f in qa_bad["findings"] if f["code"] == "GRAYSCALE_SERIES_SIMILAR_LUMINANCE"
            ]
            self.assertEqual(1, len(sim_findings), qa_bad)
            self.assertEqual("warning", sim_findings[0]["severity"])
            self.assertIn("Red Model", sim_findings[0]["message"])
            self.assertIn("Green Model", sim_findings[0]["message"])
            self.assertIn("delta_L=", sim_findings[0]["message"])
            self.assertEqual(1, len(qa_bad["metrics"]["similar_luminance_series_pairs"]))
            self.assertIn(
                "GRAYSCALE_SERIES_SIMILAR_LUMINANCE",
                {f.code for f in combined_qa(m_bad).findings},
            )
            plt.close(fig_bad)

            # 2. Same colors, but second curve uses dashed '--' -> NO warning
            fig_ls, ax_ls = plt.subplots(figsize=PROFILES["single_column"].figsize)
            ax_ls.plot(x, np.sin(x), color=red_hex, linestyle="-", label="Red Model")
            ax_ls.plot(x, np.cos(x), color=green_hex, linestyle="--", label="Green Model")
            ax_ls.legend()
            m_ls = export_figure(
                fig_ls,
                root / "diff_linestyle",
                profile="single_column",
                formats=("png",),
                grayscale_preview=True,
            )
            self.assertNotIn(
                "GRAYSCALE_SERIES_SIMILAR_LUMINANCE",
                {f["code"] for f in m_ls["grayscale_preview"]["qa"]["findings"]},
            )
            plt.close(fig_ls)

            # 3. Same colors and solid linestyle, but distinct markers -> NO warning
            fig_mk, ax_mk = plt.subplots(figsize=PROFILES["single_column"].figsize)
            ax_mk.plot(x, np.sin(x), color=red_hex, linestyle="-", marker="o", label="Red Model")
            ax_mk.plot(x, np.cos(x), color=green_hex, linestyle="-", marker="s", label="Green Model")
            ax_mk.legend()
            m_mk = export_figure(
                fig_mk,
                root / "diff_marker",
                profile="single_column",
                formats=("png",),
                grayscale_preview=True,
            )
            self.assertNotIn(
                "GRAYSCALE_SERIES_SIMILAR_LUMINANCE",
                {f["code"] for f in m_mk["grayscale_preview"]["qa"]["findings"]},
            )
            plt.close(fig_mk)

            # 4. Same colors, solid linestyle, AND identical marker -> MUST warn
            fig_same_mk, ax_same_mk = plt.subplots(figsize=PROFILES["single_column"].figsize)
            ax_same_mk.plot(x, np.sin(x), color=red_hex, linestyle="-", marker="o", label="Red Model")
            ax_same_mk.plot(x, np.cos(x), color=green_hex, linestyle="-", marker="o", label="Green Model")
            ax_same_mk.legend()
            m_same_mk = export_figure(
                fig_same_mk,
                root / "same_marker",
                profile="single_column",
                formats=("png",),
                grayscale_preview=True,
            )
            self.assertIn(
                "GRAYSCALE_SERIES_SIMILAR_LUMINANCE",
                {f["code"] for f in m_same_mk["grayscale_preview"]["qa"]["findings"]},
            )
            plt.close(fig_same_mk)

    def test_prediction_marginal_grid_alias_normalization_and_scale_sensitive_tolerance(self) -> None:
        y_true = np.linspace(0.0, 100.0, 40)
        # Alternating +-5.32 residuals -> exact RMSE = 5.32, MAE = 5.32
        offsets = np.where(np.arange(40) % 2 == 0, 5.32, -5.32)
        y_pred = y_true + offsets
        rmse_true = float(np.sqrt(np.mean(offsets ** 2)))
        mae_true = float(np.mean(np.abs(offsets)))
        r2_true = float(1.0 - np.sum(offsets ** 2) / np.sum((y_true - np.mean(y_true)) ** 2))

        # Bounded R2 rejects 0.008 deviation across all alias spellings (including R2_score)
        for bad_metrics in (
            {"r2": r2_true + 0.008},
            {"R²": r2_true - 0.008},
            {"r^2": r2_true + 0.008},
            {"R2_score": r2_true + 0.008},
            {"r_squared": r2_true - 0.008},
            {"rmse": 5.8},
            {"RMSE_val": 5.8},
            {"root_mean_squared_error": 5.8},
            {"mae": 5.8},
            {"MAE_val": 5.8},
            {"mean_absolute_error": 5.8},
        ):
            with self.subTest(bad_metrics=bad_metrics), self.assertRaises(ValueError):
                render_template(
                    "prediction-marginal-grid",
                    {"y_true": y_true, "y_pred": y_pred, "metrics": bad_metrics},
                    "double_column",
                )

        # Honest rounding: R2 within 0.005, and RMSE/MAE 5.32 -> 5.3 (diff 0.02 <= 0.0532) pass
        fig = render_template(
            "prediction-marginal-grid",
            {
                "y_true": y_true,
                "y_pred": y_pred,
                "metrics": {
                    "R2_score": round(r2_true, 3),
                    "RMSE_val": 5.3,
                    "mean_absolute_error": 5.3,
                    "MAPE": "8.4%",
                },
            },
            "double_column",
        )
        all_text = "\n".join(t.get_text() for ax in fig.axes for t in ax.texts)
        self.assertIn(f"RMSE = {rmse_true:.3f}", all_text)
        self.assertIn(f"MAE = {mae_true:.3f}", all_text)
        self.assertIn("MAPE = 8.4%", all_text)
        self.assertNotIn("R2_score =", all_text)
        self.assertNotIn("RMSE_val =", all_text)
        self.assertNotIn("mean_absolute_error =", all_text)
        self.assertTrue(inspect_figure_object(fig, "double_column").passed)
        plt.close(fig)


if __name__ == "__main__":
    unittest.main()
