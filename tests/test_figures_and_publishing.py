"""End-to-end tests for 25 publication figures, figure QA, 4-target typesetting, IEEE conference, and thesis."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from cumcm_lab.figures import (
    COMPOSITE_TEMPLATE_RENDERERS,
    TEMPLATE_RENDERERS,
    audit_figures_dir,
    combined_qa,
    export_figure,
    list_templates,
    main as figure_cli_main,
    render_template,
)
from cumcm_lab.paper_agent import (
    CONTEST_TEMPLATE_IDS,
    export_docx_main,
    export_latex_main,
    export_markdown_to_docx,
    export_markdown_to_latex,
    export_markdown_to_typst,
    export_typst_main,
    latex_math_to_typst,
)
from cumcm_lab.conference import audit_conference_dir, convert_to_ieee_conference
from cumcm_lab.conference.cli import main as conference_cli_main
from cumcm_lab.thesis.cli import main as thesis_cli_main
from cumcm_lab.thesis.derivation import derive


def _sample_template_payloads() -> dict[str, dict]:
    x = np.linspace(0.0, 5.0, 12).tolist()
    y = (np.linspace(0.0, 5.0, 12) * 1.4 + 0.5).tolist()
    lo = [v - 0.4 for v in y]
    hi = [v + 0.4 for v in y]
    rng = np.random.default_rng(7)
    grid_x = np.linspace(-1.0, 1.0, 6)
    grid_y = np.linspace(-1.0, 1.0, 5)
    xx, yy = np.meshgrid(grid_x, grid_y)
    zz = (xx ** 2 + yy ** 2).tolist()
    feats = rng.normal(size=(24, 3))
    shaps = rng.normal(scale=0.3, size=(24, 3))
    ref = rng.normal(0.0, 1.0, size=30)
    pred1 = ref * 0.9 + rng.normal(0.0, 0.25, size=30)
    pred2 = ref * 0.6 + rng.normal(0.0, 0.5, size=30)
    return {
        "trend-uncertainty": {"x": x, "y": y, "lower": lo, "upper": hi, "threshold": 4.0},
        "model-comparison": {"labels": ["Base", "Ridge", "Proposed"], "values": [0.72, 0.81, 0.89], "lower": [0.69, 0.78, 0.86], "upper": [0.75, 0.84, 0.92], "selected_index": 2, "baseline": 0.72},
        "residual-diagnostic": {"fitted": y, "residuals": [0.1, -0.2, 0.15, -0.05, 0.08, -0.12, 0.04, -0.09, 0.11, -0.03, 0.07, -0.06]},
        "sensitivity-robustness": {"labels": ["alpha", "beta", "gamma"], "baseline": 10.0, "low_values": [9.2, 9.5, 9.8], "high_values": [11.1, 10.6, 10.3], "decision_threshold": 10.8},
        "pareto-feasible-region": {"x": [1, 2, 3, 4, 5], "y": [5, 3, 2, 2.5, 4], "feasible": [True, True, True, True, False], "frontier": [True, True, True, False, False], "selected_index": 1, "connect_frontier": True},
        "heatmap-ranking-stability": {"matrix": [[0.9, 0.8, 0.7], [0.85, 0.92, 0.78]], "row_labels": ["M1", "M2"], "column_labels": ["S1", "S2", "S3"]},
        "structure-path-2d3d": {"nodes": [{"id": "A", "x": 0, "y": 0, "terminal": True}, {"id": "B", "x": 1, "y": 1}, {"id": "C", "x": 2, "y": 0.5, "terminal": True}], "edges": [["A", "B"], ["B", "C"]], "path_edges": [["A", "B"], ["B", "C"]]},
        "mechanism-strategy": {"nodes": [{"id": "in", "x": 0.2, "y": 0.5, "label": "Input", "role": "input"}, {"id": "m", "x": 0.5, "y": 0.5, "label": "Solver", "role": "calculation"}, {"id": "out", "x": 0.8, "y": 0.5, "label": "Result", "role": "evidence"}], "edges": [{"source": "in", "target": "m"}, {"source": "m", "target": "out"}], "boxes": True},
        "threshold-phase": {"x": x, "y": y, "x_threshold": 2.5, "phase_labels": ["Regime I", "Regime II"]},
        "search-space-compression": {"stages": ["Raw", "Pruned", "Exact"], "counts": [10000, 500, 12]},
        "distribution": {"values": rng.normal(10, 2, size=40).tolist(), "bins": 10, "mean": 10.0},
        "parameter-contour": {"x": grid_x.tolist(), "y": grid_y.tolist(), "z": zz, "optimum": [0.0, 0.0]},
        "scatter-fit": {"x": x, "y": y, "x_fit": x, "y_fit": y, "identity_line": True},
        "bar-chart": {"labels": ["Base", "Model A", "Model B"], "values": [12.3, 15.1, 16.8], "baseline_index": 0, "proposed_index": 2, "annotate": True},
        "boxplot": {"groups": [[1.0, 1.2, 1.5, 1.1], [2.0, 2.3, 2.1, 2.5]], "labels": ["Base", "Prop"]},
        "trajectory": {"x": x, "y": y, "equal_aspect": True},
        "coverage-region": {"sites": [[0.0, 0.0], [2.0, 1.0]], "radius": 1.2, "domain_radius": 3.5},
        "surface-3d": {"x": grid_x.tolist(), "y": grid_y.tolist(), "z": zz},
        "convergence": {"iteration": list(range(1, 11)), "objective": [10, 8, 6, 5, 4.2, 3.8, 3.5, 3.3, 3.2, 3.1], "baseline": [10, 9, 8.5, 8, 7.8, 7.6, 7.5, 7.4, 7.3, 7.2]},
        "paired-raincloud": {"groups": [rng.normal(0.70, 0.05, 15).tolist(), rng.normal(0.84, 0.04, 15).tolist()], "labels": ["Baseline", "Proposed"], "paired": True},
        "cv-roc-ci": {"models": [{"name": "Proposed", "folds": [{"fpr": [0.0, 0.2, 0.5, 1.0], "tpr": [0.0, 0.72, 0.90, 1.0]}, {"fpr": [0.0, 0.15, 0.45, 1.0], "tpr": [0.0, 0.75, 0.92, 1.0]}]}]},
        "taylor-diagram": {"reference": ref.tolist(), "models": [{"name": "M1", "predictions": pred1.tolist()}, {"name": "M2", "predictions": pred2.tolist()}]},
        "prediction-marginal-grid": {"y_true": ref.tolist(), "y_pred": pred1.tolist()},
        "corr-split-violin": {"features": feats.tolist(), "feature_names": ["F1", "F2", "F3"], "group_labels": ["A"] * 12 + ["B"] * 12},
        "shap-summary-combo": {"shap_values": shaps.tolist(), "feature_values": feats.tolist(), "feature_names": ["Temp", "Load", "Humidity"]},
    }


class TestFiguresAndPublishing(unittest.TestCase):
    def test_25_templates_render_and_cli_list_render_audit(self) -> None:
        listed = list_templates()
        self.assertEqual(len(listed), 25)
        self.assertEqual(len(TEMPLATE_RENDERERS), 25)
        self.assertEqual(len(COMPOSITE_TEMPLATE_RENDERERS), 6)
        payloads = _sample_template_payloads()
        self.assertEqual(set(payloads), set(TEMPLATE_RENDERERS))

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            # Render all 25 templates; verify PNG/PDF export + grayscale preview on first base & first composite.
            for idx, (tid, data) in enumerate(payloads.items()):
                prof = "double_column" if tid in set(COMPOSITE_TEMPLATE_RENDERERS) | {"residual-diagnostic"} else "single_column"
                fig = render_template(tid, data, profile=prof)
                try:
                    if idx == 0 or tid == "shap-summary-combo":
                        man = export_figure(fig, td / tid, profile=prof, formats=("png", "pdf", "svg"), grayscale_preview=True, language="en")
                        self.assertTrue(combined_qa(man).passed)
                        self.assertTrue((td / f"{tid}.png").is_file())
                        self.assertTrue((td / f"{tid}.grayscale.png").is_file())
                finally:
                    plt.close(fig)

            # CLI list + render + audit
            self.assertEqual(figure_cli_main(["list", "--json"]), 0)
            data_json = td / "trend.json"
            data_json.write_text(json.dumps(payloads["trend-uncertainty"]), encoding="utf-8")
            out_png = td / "cli_trend.png"
            self.assertEqual(figure_cli_main(["render", "--template", "trend-uncertainty", "--data", str(data_json), "--out", str(out_png), "--grayscale-preview"]), 0)
            self.assertTrue(out_png.is_file())

            # Audit clean English 300-DPI figures
            rep = audit_figures_dir(td, min_dpi=300, english_only=True, check_grayscale=True, output=td / "audit.json")
            self.assertEqual(rep["status"], "PASS")
            self.assertTrue((td / "audit.json").is_file())

            # Audit detects low DPI, blank image, and CJK in SVG
            from PIL import Image
            bad_dir = td / "bad_figs"
            bad_dir.mkdir()
            Image.new("RGB", (300, 200), (255, 255, 255)).save(bad_dir / "blank_lowdpi.png", dpi=(72, 72))
            (bad_dir / "zh_chart.svg").write_text("<svg><text>中文标签</text></svg>", encoding="utf-8")
            bad_rep = audit_figures_dir(bad_dir, min_dpi=300, english_only=True, check_grayscale=True, strict=True)
            codes = {f["code"] for f in bad_rep["findings"]}
            self.assertEqual(bad_rep["status"], "FAIL")
            self.assertIn("BLANK_OR_FLAT_FIGURE", codes)
            self.assertIn("LOW_DPI", codes)
            self.assertIn("CJK_TEXT_DETECTED", codes)
            self.assertEqual(figure_cli_main(["audit", str(bad_dir), "--english-only", "--strict"]), 1)

    def test_typst_six_contests_and_docx_latex_exporters(self) -> None:
        self.assertEqual(set(CONTEST_TEMPLATE_IDS), {"cumcm", "huaweibei", "huashubei", "mathorcup", "mcm-icm", "apmcm"})
        typ_eq = latex_math_to_typst(r"\frac{\alpha_i + \beta^2}{\sqrt{x}} \le \sum_{i=1}^{n} y_i")
        self.assertIn("alpha", typ_eq)
        self.assertIn("sqrt(x)", typ_eq)
        self.assertIn("<=", typ_eq)

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            fig = render_template("bar-chart", _sample_template_payloads()["bar-chart"], profile="single_column")
            try:
                export_figure(fig, td / "fig1", profile="single_column", formats=("png", "svg", "pdf"), language="en")
            finally:
                plt.close(fig)

            en_md = td / "paper_en.md"
            en_md.write_text(
                "# Smart Grid Storage Optimization\n\n"
                "## Summary\n\nWe reduce peak cost by 14.2% using MILP.\n\nKeywords: Smart Grid; MILP; Sensitivity Analysis\n\n"
                "## 1. Model Formulation\n\nAs shown in Figure 1 and \\eqref{eq:obj}, total cost satisfies:\n\n"
                "$$\\min_{x} \\sum_{t=1}^{T} c_t x_t \\label{eq:obj}$$\n\n"
                "![Figure 1: Model comparison](fig1.png)\n\n"
                "Table 1: Key Metrics\n\n| Model | RMSE | R2 |\n| --- | --- | --- |\n| Baseline | 1.42 | 0.78 |\n| Proposed | 0.91 | 0.93 |\n\n"
                "## Policy Memo\n\nTo: Grid Operations Board\nSubject: Phased Storage Rollout\nDate: 2026\n\nDeploy modular storage in two phases.\n\n"
                "## References\n\n[1] Smith J. Grid Storage Optimization[J]. IEEE Trans. Power Systems, 2024, 39(2): 100-112.\n",
                encoding="utf-8",
            )
            zh_md = td / "paper_zh.md"
            zh_md.write_text(
                "# 城市冷链路径优化研究\n\n## 摘要\n\n本文建立混合整数规划模型。\n\n关键词：冷链物流；混合整数规划；灵敏度分析\n\n"
                "## 1. 问题分析\n\n如图1所示，表1给出对比结果。\n\n![图1 模型对比](fig1.png)\n\n"
                "表1 性能对比\n\n| 模型 | 成本 | 耗时 |\n| --- | --- | --- |\n| 基线 | 120 | 5.2 |\n| 本文 | 98 | 4.1 |\n\n"
                "## 参考文献\n\n[1] 张三. 冷链物流路径优化[J]. 系统工程理论与实践, 2024, 44(1): 10-20.\n",
                encoding="utf-8",
            )

            # Export all 6 Typst contest templates
            for cid in CONTEST_TEMPLATE_IDS:
                out_c = td / f"typ_{cid}"
                src_md = en_md if cid in {"apmcm", "mcm-icm"} else zh_md
                res = export_markdown_to_typst(src_md, out_c, contest=cid, team_number="2601234", problem_code="A", compile_pdf=False)
                self.assertEqual(res["template_id"], cid)
                self.assertTrue(Path(res["main_typ"]).is_file())
                tpl_txt = (out_c / "template.typ").read_text(encoding="utf-8")
                if cid == "apmcm":
                    self.assertIn("outline(", tpl_txt)
                    sec_joined = "\n".join(Path(p).read_text(encoding="utf-8") for p in res["sections"])
                    self.assertIn("#qimen-memo(", sec_joined)
                    self.assertIn("#qimen-table(", sec_joined)

            # CLI + custom DOCX/LaTeX templates
            from docx import Document
            custom_docx_tpl = td / "custom_tpl.docx"
            d0 = Document()
            d0.add_paragraph("CUSTOM_SCHOOL_HEADER")
            d0.save(str(custom_docx_tpl))
            res_docx = export_markdown_to_docx(en_md, output_dir=td / "docx_out", contest="apmcm", team_number="2601234", docx_template=custom_docx_tpl)
            self.assertTrue(Path(res_docx["docx"]).is_file())
            d_check = Document(res_docx["docx"])
            joined_docx = "\n".join(p.text for p in d_check.paragraphs) + "\n" + "\n".join(c.text for t in d_check.tables for r in t.rows for c in r.cells)
            self.assertIn("CUSTOM_SCHOOL_HEADER", joined_docx)
            self.assertIn("MEMORANDUM", joined_docx)

            custom_tex_tpl = td / "custom_tpl.tex"
            custom_tex_tpl.write_text("\\documentclass{article}\n\\begin{document}\n% CUSTOM_TEX\n{{TITLE}}\n{{ABSTRACT}}\n{{BODY}}\n\\end{document}\n", encoding="utf-8")
            res_tex = export_markdown_to_latex(en_md, td / "tex_custom", contest="apmcm", latex_template=custom_tex_tpl, compile_pdf=False)
            self.assertIn("% CUSTOM_TEX", Path(res_tex["tex"]).read_text(encoding="utf-8"))
            res_tex_apmcm = export_markdown_to_latex(en_md, td / "tex_apmcm", contest="apmcm", team_number="2601234", compile_pdf=False)
            tex_apmcm_txt = Path(res_tex_apmcm["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\begin{apmcmmemo}", tex_apmcm_txt)
            self.assertIn(r"\toprule", tex_apmcm_txt)

            self.assertEqual(export_typst_main([str(zh_md), "--out", str(td / "cli_typ"), "--contest", "cumcm"]), 0)
            self.assertEqual(export_docx_main([str(zh_md), "--out", str(td / "cli_docx"), "--contest", "cumcm"]), 0)
            self.assertEqual(export_latex_main([str(zh_md), "--out", str(td / "cli_tex"), "--contest", "cumcm"]), 0)

    def test_ieee_conference_convert_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            proj = td / "comp_proj"
            (proj / "figures").mkdir(parents=True)
            (proj / "outputs").mkdir(parents=True)
            fig = render_template("shap-summary-combo", _sample_template_payloads()["shap-summary-combo"], profile="double_column")
            try:
                export_figure(fig, proj / "figures" / "fig_shap", profile="double_column", formats=("png", "pdf"), language="en")
            finally:
                plt.close(fig)
            (proj / "outputs" / "results-manifest.json").write_text(json.dumps({
                "schema_version": 1,
                "questions": {
                    "Q1": {"status": "validated", "selected_model": "XGBoost", "metrics": {"roc_auc": 0.912},
                           "baseline_comparison": {"roc_auc": 0.785}, "figures": [{"path": "figures/fig_shap.png", "caption": "SHAP summary"}]}
                },
            }), encoding="utf-8")
            (proj / "paper.md").write_text(
                "# Robust Demand Forecasting\n\n## Abstract\n\nWe achieve ROC-AUC = 0.912 versus baseline 0.785.\n\n"
                "Keywords: Forecasting, Gradient Boosting, Uncertainty\n\n"
                "## 1. Introduction\n\nPrior work [1] studied linear forecasts.\n\n"
                "## 2. Model Formulation\n\n$$y_t = \\beta_0 + \\beta_1 x_t$$\n\n"
                "## 3. Experimental Results\n\n![SHAP combo](figures/fig_shap.png)\n\n"
                "| Method | ROC-AUC | RMSE |\n| --- | --- | --- |\n| Baseline | 0.785 | 1.40 |\n| XGBoost | 0.912 | 0.92 |\n\n"
                "## 4. Sensitivity Analysis\n\nPerturbing features by 5% shifts ROC-AUC by less than 0.01.\n\n"
                "## 5. Conclusion\n\nXGBoost improves calibration.\n\n"
                "## References\n\n[1] Doe J. Demand Forecasting under Uncertainty[J]. IEEE Trans. Smart Grid, 2023, 14(3): 210-221.\n",
                encoding="utf-8",
            )
            out_conf = td / "ieee_out"
            conv = convert_to_ieee_conference(proj, out_conf, compile_pdf=False)
            tex_txt = Path(conv["main_tex"]).read_text(encoding="utf-8")
            bib_txt = Path(conv["references_bib"]).read_text(encoding="utf-8")
            self.assertIn(r"\documentclass[conference]{IEEEtran}", tex_txt)
            self.assertIn(r"\begin{figure*}", tex_txt)
            self.assertIn(r"\toprule", tex_txt)
            self.assertIn("@article{ref1,", bib_txt)
            self.assertEqual(conv["language_audit"]["cjk_count"], 0)
            self.assertTrue(conv["all_claims_verified"])

            aud = audit_conference_dir(out_conf)
            self.assertTrue(aud["tex_file_synced"])
            self.assertTrue(aud["references_bib_synced"])
            self.assertEqual(aud["figure_links"]["missing"], [])
            self.assertEqual(aud["unresolved_citations"], [])
            self.assertEqual(conference_cli_main(["audit", str(out_conf), "--json"]), 0)

            # Test .tex input conversion too
            tex_src = td / "contest_src.tex"
            tex_src.write_text(
                "\\documentclass{article}\n\\title{Energy Dispatch via MILP}\n\\begin{document}\n"
                "\\begin{abstract}We evaluate RMSE = 0.92.\n\\end{abstract}\n"
                "\\section{Introduction}Prior study [1] explored dispatch.\n"
                "\\section{Methodology}Linear relaxation.\n"
                "\\begin{thebibliography}{99}\n\\bibitem{ref1} Lee K. Energy Dispatch. IEEE Trans. Smart Grid, 2024.\n\\end{thebibliography}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            conv_tex = convert_to_ieee_conference(tex_src, td / "ieee_from_tex", compile_pdf=False)
            self.assertEqual(conv_tex["source_mode"], "standalone_tex")
            self.assertIn(r"\documentclass[conference]{IEEEtran}", Path(conv_tex["main_tex"]).read_text(encoding="utf-8"))

            # Tamper main.tex to confirm audit catches hash drift
            Path(conv["main_tex"]).write_text(tex_txt + "\n% tampered\n", encoding="utf-8")
            aud_bad = audit_conference_dir(out_conf)
            self.assertEqual(aud_bad["status"], "AUDIT_ISSUES_FOUND")
            self.assertEqual(conference_cli_main(["audit", str(out_conf)]), 1)

    def test_thesis_init_derive_build_status_and_templates(self) -> None:
        drv = derive("(x + 2)**2 + 3*x", variable="x")
        self.assertEqual(drv["expanded"], "x**2 + 7*x + 4")
        self.assertEqual(drv["derivative"], "2*x + 7")
        self.assertFalse(drv["claim_adopted"])
        with self.assertRaises(ValueError):
            derive("__import__('os').system('echo x')")

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            for kind in ("engineering", "mathematics"):
                proj = td / f"thesis_{kind}"
                self.assertEqual(thesis_cli_main(["init", "--project", str(proj), "--type", kind]), 0)
                mat_p = proj / "materials.json"
                mat = json.loads(mat_p.read_text(encoding="utf-8"))
                mat["title"] = f"测试{kind}毕业论文"
                mat["problem_facts"]["objectives"] = ["验证核心方法稳定性"]
                mat["problem_facts"]["constraints"] = ["计算耗时不超过 10 秒"]
                mat["formalization"]["definitions"] = ["令 X 为状态空间"]
                mat["derivation_requests"] = [{"expression": "(a + b)**2", "variable": "a"}]
                mat["sections"] = {"abstract": "本文给出系统建模与验证。", "problem": "研究背景与目标。", "symbols": "符号定义。", "analysis": "方案比较。", "model": "核心模型。", "results": "实验结果良好。", "conclusion": "总结与展望。"}
                if kind == "engineering":
                    tpl_tex = td / "school.tex"
                    tpl_tex.write_text("\\documentclass{article}\n\\begin{document}\n% SCHOOL_TPL\n{{TITLE}}\n{{BODY}}\n\\end{document}\n", encoding="utf-8")
                    mat["school_format"]["latex_template"] = str(tpl_tex)
                mat_p.write_text(json.dumps(mat, ensure_ascii=False, indent=2), encoding="utf-8")

                self.assertEqual(thesis_cli_main(["build", "--project", str(proj), "--run-id", "run1"]), 0)
                self.assertEqual(thesis_cli_main(["status", "--project", str(proj)]), 0)
                run_dir = proj / "thesis-runs" / "run1"
                self.assertTrue((run_dir / "paper" / "candidate.md").is_file())
                self.assertTrue((run_dir / "paper" / "main.tex").is_file())
                self.assertTrue((run_dir / "paper" / "thesis.docx").is_file())
                queue = json.loads((run_dir / "reviews" / "human-review-queue.json").read_text(encoding="utf-8"))
                self.assertFalse(queue["all_human_reviews_approved"])
                self.assertTrue(all(not it["approved"] for it in queue["items"]))
                st = json.loads((proj / "thesis-state.json").read_text(encoding="utf-8"))
                self.assertFalse(st["ready_for_delivery"])
                if kind == "engineering":
                    self.assertIn("% SCHOOL_TPL", (run_dir / "paper" / "main.tex").read_text(encoding="utf-8"))
                    # Also verify building from Markdown chapters directory & docx_template
                    chap_dir = td / "custom_chapters"
                    chap_dir.mkdir()
                    (chap_dir / "01_intro.md").write_text("## 绪论\n\n基于外部 Markdown 章节构建。", encoding="utf-8")
                    self.assertEqual(thesis_cli_main(["build", "--project", str(proj), "--run-id", "run_md", "--sections", str(chap_dir)]), 0)
                    self.assertIn("外部 Markdown 章节", (proj / "thesis-runs" / "run_md" / "paper" / "candidate.md").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
