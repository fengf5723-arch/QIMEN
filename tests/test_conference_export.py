"""Tests for cumcm_lab.conference competition-to-IEEE conversion and audit."""

from __future__ import annotations

import base64
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from cumcm_lab.conference import (
    audit_conference_dir,
    audit_tex_language,
    convert_to_ieee_conference,
)
from cumcm_lab.conference.cli import main as conference_cli_main
from cumcm_lab.runtime.resources import locate_bundle_root

# Minimal valid 1x1 PNG bytes for deterministic figure fixture testing.
_DUMMY_PNG = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aN1sAAAAASUVORK5CYII="
)


def _write_synthetic_qimen_project(root: Path, *, include_cjk_body: bool = False) -> Path:
    project = root / "demo_project"
    (project / "outputs").mkdir(parents=True)
    (project / "inputs").mkdir(parents=True)
    (project / "paper").mkdir(parents=True)
    (project / "figures").mkdir(parents=True)

    fig_path = project / "figures" / "forecast_curve.png"
    fig_path.write_bytes(_DUMMY_PNG)

    manifest = {
        "manifest_version": 1,
        "project": {"name": "Urban Demand Forecasting", "updated_at": "2026-01-01T00:00:00Z"},
        "questions": {
            "Q1": {
                "result_type": "prediction",
                "selected_model": "RidgeLagModel",
                "source_experiment": "EXP-PRED-001",
                "forecast_horizon": 7,
                "metrics": {"rmse": 0.142, "mae": 0.105},
                "key_results": {"r2": 0.941},
                "baseline_comparison": {"naive_last_rmse": 0.285},
                "future_predictions_file": "outputs/pred.csv",
                "backtest_predictions_file": "outputs/backtest.csv",
                "figures": [
                    {
                        "path": "figures/forecast_curve.png",
                        "generated_by": "scripts/plot.py",
                        "experiment_id": "EXP-PRED-001",
                    }
                ],
                "tables": [],
                "conclusions": [{"text": "RidgeLagModel reduces RMSE over naive baseline.", "supports": ["EXP-PRED-001"]}],
                "validation": ["Rolling-origin 5-fold time-series backtest completed."],
                "limitations": ["Evaluated on single-city hourly demand observations without holiday shocks."],
                "status": "validated",
            }
        },
        "change_log": [],
    }
    (project / "outputs" / "results-manifest.json").write_text(
        json.dumps(manifest, indent=2), encoding="utf-8"
    )

    body_extra = "\n这里是尚未翻译的中文实验补充说明。\n" if include_cjk_body else ""
    paper_md = f"""# Regularized Multi-Horizon Demand Forecasting for Urban Grids

## 摘要

We propose a regularized lag-regression forecasting framework evaluated on hourly urban load series. The model achieves RMSE = 0.142 against a naive baseline.

Keywords: demand forecasting, ridge regression, sensitivity analysis

## 问题重述

This section restates the CUMCM national first prize contest task and should be dropped automatically.

## 1. Introduction

Accurate short-term load forecasting supports operational scheduling [1].
PASS: results-manifest.json gate checked internally.

## 2. Problem 1: Model Formulation

For Problem 1, we formulate the regularized least-squares objective:

$$\\min_w \\|Xw - y\\|_2^2 + \\lambda \\|w\\|_2^2$$

## 3. Experimental Setup and Results

The validated run achieves RMSE = {{{{result:Q1.metrics.rmse}}}} and MAE = 0.105 on rolling backtests. An auxiliary unlogged accuracy = 98.7% is mentioned only in prose.{body_extra}

![Figure 1: Backtest forecast trajectory](figures/forecast_curve.png)

## 4. Sensitivity Analysis and Limitations

Perturbing regularization weight $\\lambda$ by $\\pm 20\\%$ changes RMSE by less than 2%.

## 5. Conclusion

The framework provides reproducible forecasting accuracy with transparent scope boundaries.

## References

[1] R. J. Hyndman and G. Athanasopoulos, Forecasting: Principles and Practice, OTexts, 2021.

## Appendix: Source Code

```python
print("raw contest dump")
```
"""
    (project / "paper" / "candidate.md").write_text(paper_md, encoding="utf-8")
    return project


class ConferenceExportTests(unittest.TestCase):
    def test_full_qimen_project_conversion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = _write_synthetic_qimen_project(root)
            out_dir = root / "ieee_out"

            result = convert_to_ieee_conference(project, out_dir, compile_pdf=False)
            self.assertEqual(result["status"], "CONVERTED")
            self.assertEqual(result["source_mode"], "qimen_project")
            self.assertEqual(result["compilation"]["status"], "COMPILE_SKIPPED")

            tex_path = out_dir / "main.tex"
            audit_json = out_dir / "conversion-audit.json"
            audit_md = out_dir / "conversion-audit.md"
            self.assertTrue(tex_path.is_file())
            self.assertTrue(audit_json.is_file())
            self.assertTrue(audit_md.is_file())

            tex = tex_path.read_text(encoding="utf-8")
            self.assertIn(r"\documentclass[conference]{IEEEtran}", tex)
            self.assertIn(r"\section{Introduction}", tex)
            self.assertIn(r"\section{Related Work}", tex)
            self.assertIn(r"\section{Problem Formulation and Methodology}", tex)
            self.assertIn(r"\section{Experimental Setup and Results}", tex)
            self.assertIn(r"\section{Sensitivity Analysis and Limitations}", tex)
            self.assertIn(r"\section{Conclusion}", tex)
            self.assertIn(r"[AUTHOR\_NAME\_TBD]", tex)
            self.assertIn(r"[AFFILIATION\_TBD]", tex)
            self.assertIn(r"\cite{ref1}", tex)
            self.assertIn("0.142", tex)
            self.assertNotIn("CUMCM", tex)
            self.assertNotIn("results-manifest.json", tex)
            self.assertNotIn("raw contest dump", tex)

            # Check boilerplate stripping recorded in section_map
            dropped = [r for r in result["section_map"] if r["action"] == "dropped_competition_boilerplate"]
            dropped_heads = {r["original_heading"] for r in dropped}
            self.assertIn("问题重述", dropped_heads)
            self.assertIn("Appendix: Source Code", dropped_heads)

            # Check grounded vs manuscript-only claims
            manifest_claims = [c for c in result["claim_evidence"] if c["source_path"].startswith("results-manifest.json")]
            unrepro_claims = [c for c in result["claim_evidence"] if c["source_path"] == "manuscript_only_unreproduced"]
            self.assertTrue(any(c["tier"] == "TIER_1_HEADLINE" and c["status"] == "retained" for c in manifest_claims))
            self.assertTrue(any("98.7%" in c["metric_or_claim"] and c["tier"] == "UNVERIFIED" for c in unrepro_claims))

            # Check figure copied with valid SHA-256
            self.assertEqual(len(result["figure_ledger"]), 1)
            fig_entry = result["figure_ledger"][0]
            self.assertEqual(fig_entry["status"], "kept")
            self.assertEqual(fig_entry["target_relative_path"], "figures/forecast_curve.png")
            self.assertTrue((out_dir / "figures" / "forecast_curve.png").is_file())
            self.assertEqual(len(fig_entry["sha256"]), 64)

            # Check submission_todos has all 5 mandatory author items
            todo_keys = {t["item"] for t in result["submission_todos"]}
            for required_item in ("author_names", "affiliations", "emails", "funding", "target_venue_and_page_limit"):
                self.assertIn(required_item, todo_keys)

            # Clean English output check
            self.assertEqual(result["language_audit"]["cjk_count"], 0)
            self.assertTrue(result["language_audit"]["clean_english"])

    def test_standalone_markdown_marks_unreproduced_claims(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md = root / "standalone.md"
            md.write_text(
                "# Standalone Modeling Study\n\n"
                "## Abstract\n\nA standalone prototype reports RMSE = 1.25 and accuracy = 91.4%.\n\n"
                "## Method\n\nWe fit a linear surrogate.\n\n"
                "## Results\n\nObserved MAE = 0.88 on local trials.\n",
                encoding="utf-8",
            )
            result = convert_to_ieee_conference(md)
            expected_default_out = root / "conference_ieee"
            self.assertEqual(Path(result["output_dir"]), expected_default_out.resolve())
            self.assertEqual(result["source_mode"], "standalone_markdown")
            self.assertGreaterEqual(len(result["claim_evidence"]), 3)
            for claim in result["claim_evidence"]:
                self.assertEqual(claim["source_path"], "manuscript_only_unreproduced")
                self.assertEqual(claim["data_nature"], "unverified")
                self.assertEqual(claim["tier"], "UNVERIFIED")
                self.assertEqual(claim["status"], "downgraded")

    def test_cjk_leak_detection_and_clean_english(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_project = _write_synthetic_qimen_project(root / "clean", include_cjk_body=False)
            clean_res = convert_to_ieee_conference(clean_project, root / "out_clean")
            self.assertEqual(clean_res["language_audit"]["cjk_count"], 0)
            self.assertEqual(clean_res["language_audit"]["cjk_snippets"], [])
            self.assertTrue(clean_res["language_audit"]["clean_english"])

            cjk_project = _write_synthetic_qimen_project(root / "cjk", include_cjk_body=True)
            cjk_res = convert_to_ieee_conference(cjk_project, root / "out_cjk")
            self.assertGreater(cjk_res["language_audit"]["cjk_count"], 0)
            self.assertTrue(cjk_res["language_audit"]["cjk_snippets"])
            self.assertFalse(cjk_res["language_audit"]["clean_english"])
            todo_keys = {t["item"] for t in cjk_res["submission_todos"]}
            self.assertIn("english_translation_completion", todo_keys)

            direct_audit = audit_tex_language("Clean IEEE English text without leaks.")
            self.assertEqual(direct_audit["cjk_count"], 0)
            self.assertTrue(direct_audit["clean_english"])

    def test_overwrite_protection_and_repo_boundary(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = _write_synthetic_qimen_project(root)
            out_dir = root / "protected_out"

            convert_to_ieee_conference(project, out_dir)
            with self.assertRaises(FileExistsError):
                convert_to_ieee_conference(project, out_dir, overwrite=False)

            overwritten = convert_to_ieee_conference(project, out_dir, overwrite=True, title="Updated Conference Title")
            self.assertEqual(overwritten["title"], "Updated Conference Title")
            self.assertIn("Updated Conference Title", (out_dir / "main.tex").read_text(encoding="utf-8"))

            # Never write inside QIMEN repo root
            repo_root = locate_bundle_root()
            with self.assertRaises(ValueError):
                convert_to_ieee_conference(project, repo_root / "should_never_write_here")

    def test_cli_convert_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = _write_synthetic_qimen_project(root)
            out_dir = root / "cli_out"

            buf_conv = io.StringIO()
            with redirect_stdout(buf_conv):
                rc_conv = conference_cli_main([
                    "convert",
                    "--source", str(project),
                    "--output", str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc_conv, 0)
            conv_payload = json.loads(buf_conv.getvalue())
            self.assertEqual(conv_payload["status"], "CONVERTED")

            # Overwrite blocked via CLI without --overwrite -> exit code 2
            buf_block = io.StringIO()
            with redirect_stdout(buf_block):
                rc_block = conference_cli_main([
                    "convert",
                    "--source", str(project),
                    "--output", str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc_block, 2)

            # Audit via CLI
            buf_aud = io.StringIO()
            with redirect_stdout(buf_aud):
                rc_aud = conference_cli_main([
                    "audit",
                    "--dir", str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc_aud, 0)
            aud_payload = json.loads(buf_aud.getvalue())
            self.assertEqual(aud_payload["status"], "NEEDS_AUTHOR_ACTION")
            self.assertTrue(aud_payload["manifest_in_sync"])
            self.assertEqual(aud_payload["figure_links"]["valid"], 1)
            self.assertEqual(aud_payload["figure_links"]["missing"], [])

            # Tamper main.tex -> audit detects manifest out of sync (exit code 1)
            (out_dir / "main.tex").write_text(
                (out_dir / "main.tex").read_text(encoding="utf-8") + "\n% tampered\n",
                encoding="utf-8",
            )
            tampered = audit_conference_dir(out_dir)
            self.assertEqual(tampered["status"], "AUDIT_ISSUES_FOUND")
            self.assertFalse(tampered["manifest_in_sync"])

            buf_fail = io.StringIO()
            with redirect_stdout(buf_fail):
                rc_fail = conference_cli_main(["audit", "--dir", str(out_dir), "--json"])
            self.assertEqual(rc_fail, 1)

    def test_compiler_unavailable_missing_figure_and_merged_sections(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = _write_synthetic_qimen_project(root)
            # Add a claim-ledger and extra methodology section + missing figure reference
            (project / "outputs" / "claim-ledger.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "question_id": "Q1",
                    "claims": [
                        {
                            "claim_id": "C-01",
                            "claim_text": "RidgeLagModel improves rolling RMSE over naive baseline",
                            "source_experiment": "EXP-PRED-001",
                            "verification_status": "verified",
                        },
                        {
                            "claim_id": "C-02",
                            "claim_text": "Unverified extrapolation claim",
                            "source_experiment": None,
                            "verification_status": "unsupported",
                        },
                    ],
                }),
                encoding="utf-8",
            )
            md_path = project / "paper" / "candidate.md"
            md_path.write_text(
                md_path.read_text(encoding="utf-8")
                + "\n## 2.5 Assumptions and Notation\n\nAll demand observations are nonnegative.\n\n"
                + "![Figure 2: Missing chart](figures/does_not_exist.png)\n",
                encoding="utf-8",
            )
            out_dir = root / "edge_out"
            with mock.patch("shutil.which", return_value=None):
                res = convert_to_ieee_conference(project, out_dir, compile_pdf=True)

            self.assertEqual(res["compilation"]["status"], "COMPILER_UNAVAILABLE")
            merged_rows = [r for r in res["section_map"] if r["action"] == "merged"]
            self.assertGreaterEqual(len(merged_rows), 2)
            missing_figs = [f for f in res["figure_ledger"] if f["status"] == "dropped_or_missing"]
            self.assertEqual(len(missing_figs), 1)
            todo_items = {t["item"] for t in res["submission_todos"]}
            self.assertIn("missing_figures", todo_items)
            self.assertIn("[RELATED_WORK_TODO]", res["language_audit"]["template_placeholders"])
            dropped_claims = [c for c in res["claim_evidence"] if c["status"] == "dropped"]
            self.assertEqual(len(dropped_claims), 1)

    def test_references_bib_generation_and_empty_placeholder(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_with_refs = root / "with_refs.md"
            md_with_refs.write_text(
                "# Multi-Stage Grid Optimization\n\n"
                "## Abstract\n\nWe formulate a multi-stage optimization framework.\n\n"
                "Keywords: grid optimization, robust dispatch\n\n"
                "## 1. Introduction\n\n"
                "Prior forecasting and dispatch methods have been studied extensively [1-3].\n\n"
                "## 2. Method\n\nWe extend the model for Problem 2 using convex relaxation.\n\n"
                "## 3. Conclusion\n\nVerified gains are achieved.\n\n"
                "## References\n\n"
                '[1] A. Smith, "Load Forecasting via Regularization," IEEE Trans. Power Syst., 2022. DOI: 10.1109/TPWRS.2022.00001.\n'
                "[2] B. Lee and C. Park, Optimization Methods in Energy Grids, Springer, 2021.\n"
                '[3] D. Patel, "Stochastic Dispatch," Proc. IEEE PES General Meeting, 2023.\n',
                encoding="utf-8",
            )
            out_refs = root / "out_refs"
            res = convert_to_ieee_conference(md_with_refs, out_refs)
            bib_path = out_refs / "references.bib"
            self.assertTrue(bib_path.is_file())
            bib_text = bib_path.read_text(encoding="utf-8")
            self.assertIn("@article{ref1,", bib_text)
            self.assertIn("@misc{ref2,", bib_text)
            self.assertIn("@inproceedings{ref3,", bib_text)
            self.assertEqual(res["reference_keys"], ["ref1", "ref2", "ref3"])

            tex = (out_refs / "main.tex").read_text(encoding="utf-8")
            self.assertIn(r"\cite{ref1,ref2,ref3}", tex)
            self.assertIn("in Stage 2 using convex relaxation", tex)
            self.assertNotIn("In Stage 2 using convex relaxation", tex)

            aud = audit_conference_dir(out_refs)
            self.assertTrue(aud["references_bib_present"])
            self.assertTrue(aud["references_bib_synced"])
            self.assertEqual(aud["unresolved_citations"], [])

            # Empty references -> honest comment placeholder in references.bib + warning
            md_no_refs = root / "no_refs.md"
            md_no_refs.write_text(
                "# Paper Without References\n\n## Abstract\n\nShort summary.\n\n"
                "Keywords: modeling\n\n## 1. Introduction\n\nBackground text.\n",
                encoding="utf-8",
            )
            out_empty = root / "out_empty"
            res_empty = convert_to_ieee_conference(md_no_refs, out_empty)
            empty_bib = (out_empty / "references.bib").read_text(encoding="utf-8")
            self.assertIn("[REFERENCES_TODO]", empty_bib)
            self.assertNotIn("@article{", empty_bib)
            self.assertTrue(any(w["code"] == "REFERENCES_MISSING" for w in res_empty["warnings"]))
            self.assertIn("references", {t["item"] for t in res_empty["submission_todos"]})

    def test_no_fabricated_keywords_and_default_data_nature_unverified(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Case 1: Chinese keywords must NOT be replaced by generic English filler words
            md_cjk_kw = root / "cjk_kw.md"
            md_cjk_kw.write_text(
                "# Demand Prediction Study\n\n"
                "## Abstract\n\nWe evaluate a regularized forecaster.\n\n"
                "**关键词：** 数学建模；时间序列；灵敏度分析\n\n"
                "## 1. Introduction\n\nShort motivation.\n",
                encoding="utf-8",
            )
            out_cjk = root / "out_cjk_kw"
            res_cjk = convert_to_ieee_conference(md_cjk_kw, out_cjk)
            tex_cjk = (out_cjk / "main.tex").read_text(encoding="utf-8")
            self.assertIn(r"[KEYWORDS\_TODO]", tex_cjk)
            self.assertNotIn("mathematical modeling, quantitative analysis", tex_cjk.lower())
            self.assertEqual(res_cjk["language_audit"]["cjk_count"], 0)
            self.assertTrue(any(w["code"] == "KEYWORDS_TODO_OR_NON_ENGLISH" for w in res_cjk["warnings"]))
            self.assertIn("keywords", {t["item"] for t in res_cjk["submission_todos"]})

            # Case 2: Missing keywords also yields [KEYWORDS_TODO]
            md_missing_kw = root / "no_kw.md"
            md_missing_kw.write_text("# No Keyword Paper\n\n## Abstract\n\nBody text.\n", encoding="utf-8")
            res_miss = convert_to_ieee_conference(md_missing_kw, root / "out_no_kw")
            self.assertIn(r"[KEYWORDS\_TODO]", (root / "out_no_kw" / "main.tex").read_text(encoding="utf-8"))
            self.assertTrue(any(w["code"] == "KEYWORDS_TODO_OR_NON_ENGLISH" for w in res_miss["warnings"]))

            # Case 3: data_nature defaults to 'unverified' unless explicitly declared in manifest
            proj_default = _write_synthetic_qimen_project(root / "proj_default")
            res_def = convert_to_ieee_conference(proj_default, root / "out_def")
            manifest_claims_def = [
                c for c in res_def["claim_evidence"] if c["source_path"].startswith("results-manifest.json")
            ]
            self.assertTrue(manifest_claims_def)
            for claim in manifest_claims_def:
                self.assertEqual(claim["data_nature"], "unverified")

            # Explicit manifest data_nature is preserved
            m_path = proj_default / "outputs" / "results-manifest.json"
            m_data = json.loads(m_path.read_text(encoding="utf-8"))
            m_data["questions"]["Q1"]["data_nature"] = "official"
            m_path.write_text(json.dumps(m_data, indent=2), encoding="utf-8")
            res_expl = convert_to_ieee_conference(proj_default, root / "out_expl")
            manifest_claims_expl = [
                c for c in res_expl["claim_evidence"] if c["source_path"].startswith("results-manifest.json")
            ]
            self.assertTrue(all(c["data_nature"] == "official" for c in manifest_claims_expl))

    def test_layout_figure_star_policy_memo_human_tables_and_rerun_cleanup(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            figs_dir = root / "figs"
            figs_dir.mkdir()
            # Wide composite figure (1800x900, aspect 2.0) + manifest double_column
            wide_png = figs_dir / "cv_roc_ci.png"
            Image.new("RGB", (1800, 900), color=(40, 103, 158)).save(wide_png, format="PNG")
            (figs_dir / "cv_roc_ci.manifest.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "profile": {"name": "double_column", "width_mm": 183.0, "height_mm": 105.0},
                    "provenance": {"template": "cv-roc-ci", "metrics": {"roc_auc": 0.92, "baseline_roc_auc": 0.84}},
                }),
                encoding="utf-8",
            )
            # Narrow single-column figure (400x360)
            narrow_png = figs_dir / "residual_hist.png"
            Image.new("RGB", (400, 360), color=(47, 125, 91)).save(narrow_png, format="PNG")

            results_manifest = root / "results-manifest.json"
            results_manifest.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "data_nature": "measured",
                    "results": [
                        {
                            "question_id": "Q1",
                            "experiment_id": "EXP-001",
                            "metric": "roc_auc",
                            "value": 0.92,
                            "baseline_value": 0.84,
                            "delta_pct": 9.52,
                            "verified": True,
                        }
                    ],
                }),
                encoding="utf-8",
            )
            md = root / "paper.md"
            md.write_text(
                "# Clinical Risk Stratification\n\n"
                "## Abstract\n\n"
                "Our classifier attains AUC 0.92 vs 0.84 on cross-validation.\n\n"
                "Keywords: risk stratification, ROC analysis\n\n"
                "## 1. Introduction\n\nMotivation and problem scope.\n\n"
                "## 2. Experimental Setup and Results\n\n"
                "Cross-validated AUC improved from 0.84 to 0.92, outperforming the baseline ROC-AUC of 0.84.\n\n"
                "![Figure 1: Cross-validation ROC curves with confidence bands](cv_roc_ci.png)\n\n"
                "![Figure 2: Single-column calibration residuals](residual_hist.png)\n\n"
                "## Policy Memo\n\n"
                "To: Hospital Operations Committee\n"
                "From: Modeling Analytics Team\n"
                "Date: 2026-03-10\n"
                "Subject: Clinical Triage Threshold Deployment\n\n"
                "Based on validated calibration, we recommend phased clinical adoption.\n\n"
                "Recommendation 1: Deploy calibrated alert thresholds in triage workflows.\n"
                "Recommendation 2: Re-audit quarterly performance drift across wards.\n",
                encoding="utf-8",
            )
            out_dir = root / "ieee_out"
            res = convert_to_ieee_conference(
                md, out_dir, results_path=results_manifest, figures_dir=figs_dir,
            )
            tex = (out_dir / "main.tex").read_text(encoding="utf-8")
            # No [!t] floats and flafter loaded
            self.assertIn(r"\usepackage{flafter}", tex)
            self.assertNotIn("[!t]", tex)
            # Composite wide figure uses figure* + 0.92\textwidth; narrow figure uses single-column figure
            self.assertIn(r"\begin{figure*}[tbp]", tex)
            self.assertIn(r"width=0.92\textwidth", tex)
            self.assertIn(r"\begin{figure}[htbp]", tex)
            self.assertIn(r"width=0.95\columnwidth", tex)
            # Policy Memo headers stripped and recommendations formatted as itemize
            self.assertNotIn("To: Hospital Operations Committee", tex)
            self.assertNotIn("Subject: Clinical Triage Threshold Deployment", tex)
            self.assertNotIn("Date: 2026-03-10", tex)
            self.assertIn(r"\begin{itemize}", tex)
            self.assertIn("Deploy calibrated alert thresholds", tex)
            # Human-readable table headers & metric names, no raw internal IDs or generic Summary Table
            self.assertIn("ROC-AUC", tex)
            self.assertIn("Proposed", tex)
            self.assertIn("Baseline", tex)
            self.assertIn("Improvement", tex)
            self.assertIn("+9.52", tex)
            self.assertNotIn("EXP-001", tex)
            self.assertNotIn(r"roc\_auc", tex)
            self.assertNotIn("Summary Table 1", tex)
            self.assertTrue(res["all_claims_verified"])

            # Verify multi-metric question does not copy one metric's delta_pct onto a different metric
            multi_m = root / "multi-manifest.json"
            multi_m.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "questions": {
                        "Q1": {
                            "selected_model": "CalibratedGBM",
                            "metrics": {"roc_auc": 0.92, "baseline_roc_auc": 0.84, "delta_pct": 9.52, "rmse": 0.142},
                            "baseline_comparison": {"naive_rmse": 0.285},
                            "status": "validated",
                        }
                    },
                }),
                encoding="utf-8",
            )
            multi_out = root / "multi_out"
            convert_to_ieee_conference(md, multi_out, results_path=multi_m, figures_dir=figs_dir)
            multi_tex = (multi_out / "main.tex").read_text(encoding="utf-8")
            self.assertIn("+9.52", multi_tex)
            self.assertIn("-50.2", multi_tex)

            # Simulate stale hash leftover and updated image bytes on re-run -> clean overwrite, zero buildup
            stale = out_dir / "figures" / "cv_roc_ci_deadbeef.png"
            stale.write_bytes(_DUMMY_PNG)
            Image.new("RGB", (1800, 900), color=(216, 132, 47)).save(wide_png, format="PNG")
            convert_to_ieee_conference(
                md, out_dir, results_path=results_manifest, figures_dir=figs_dir, overwrite=True,
            )
            fig_files = sorted(p.name for p in (out_dir / "figures").iterdir())
            self.assertEqual(fig_files, ["cv_roc_ci.png", "residual_hist.png"])
            self.assertFalse(stale.exists())

    def test_prose_baseline_reconciliation_and_figure_manifest_mismatch(self) -> None:
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            figs_dir = root / "figs"
            figs_dir.mkdir()
            roc_png = figs_dir / "roc_combo.png"
            Image.new("RGB", (1200, 600), color=(50, 100, 150)).save(roc_png, format="PNG")
            # Intentionally conflicting figure manifest (0.745 / 0.649 vs results-manifest 0.92 / 0.84)
            (figs_dir / "roc_combo.manifest.json").write_text(
                json.dumps({
                    "schema_version": 1,
                    "profile": {"name": "double_column", "width_mm": 183.0, "height_mm": 105.0},
                    "provenance": {
                        "question_id": "Q1",
                        "metrics": {"roc_auc": 0.745, "baseline_roc_auc": 0.649},
                    },
                }),
                encoding="utf-8",
            )
            results_manifest = root / "results-manifest.json"
            results_manifest.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "results": [
                        {
                            "question_id": "Q1",
                            "experiment_id": "EXP-001",
                            "metric": "roc_auc",
                            "value": 0.92,
                            "baseline_value": 0.84,
                            "verified": True,
                        }
                    ],
                }),
                encoding="utf-8",
            )
            # Also include a mismatched baseline (0.79 vs 0.84) and unlogged RMSE of 4.12 in prose
            md = root / "mismatch.md"
            md.write_text(
                "# Contradiction Detection Test\n\n"
                "## Abstract\n\n"
                "The proposed model achieves AUC 0.92 vs 0.79 and RMSE of 4.12.\n\n"
                "Keywords: auditing, verification\n\n"
                "## Results\n\n"
                "Performance improved from 0.79 to 0.92 across folds.\n\n"
                "![Figure 1: ROC Comparison](roc_combo.png)\n",
                encoding="utf-8",
            )
            out_dir = root / "out_mismatch"
            res = convert_to_ieee_conference(
                md, out_dir, results_path=results_manifest, figures_dir=figs_dir,
            )
            self.assertFalse(res["all_claims_verified"])
            fig_mismatches = [w for w in res["warnings"] if w["code"] == "FIGURE_MANIFEST_MISMATCH"]
            self.assertEqual(len(fig_mismatches), 2)
            self.assertEqual(res["figure_ledger"][0]["manifest_status"], "mismatch")
            self.assertIn("figure_manifest_mismatch", {t["item"] for t in res["submission_todos"]})

            # Prose catches BOTH unverified baseline 0.79 AND unverified RMSE 4.12
            unrepro_labels = [
                c["metric_or_claim"] for c in res["claim_evidence"]
                if c["source_path"] == "manuscript_only_unreproduced"
            ]
            self.assertTrue(any("0.79" in lbl and "baseline" in lbl.lower() for lbl in unrepro_labels))
            self.assertTrue(any("4.12" in lbl for lbl in unrepro_labels))

            # Audit clearly distinguishes tex_file_synced=True vs all_claims_verified=False and flags AUDIT_ISSUES_FOUND
            aud = audit_conference_dir(out_dir)
            self.assertTrue(aud["tex_file_synced"])
            self.assertFalse(aud["all_claims_verified"])
            self.assertEqual(aud["status"], "AUDIT_ISSUES_FOUND")
            self.assertEqual(len(aud["figure_manifest_mismatches"]), 2)

    def test_cli_out_and_manifest_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = _write_synthetic_qimen_project(root)
            out_dir = root / "alias_out"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = conference_cli_main([
                    "convert",
                    "--source", str(project / "paper" / "candidate.md"),
                    "--out", str(out_dir),
                    "--manifest", str(project / "outputs" / "results-manifest.json"),
                    "--figures-dir", str(project / "figures"),
                    "--json",
                ])
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "CONVERTED")
            self.assertTrue((out_dir / "references.bib").is_file())

    def test_gbt_and_academic_bibtex_parsing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md = root / "gbt_refs.md"
            md.write_text(
                "# Robust Machine Learning and Simplex Benchmarks\n\n"
                "## Abstract\n\nWe benchmark supervised learning and simplex solvers.\n\n"
                "Keywords: machine learning, linear programming, benchmarking\n\n"
                "## 1. Introduction\n\n"
                "Foundational libraries and algorithms are widely used [1-6].\n\n"
                "## 2. Method\n\nWe evaluate standard baselines.\n\n"
                "## 3. Conclusion\n\nVerified comparisons are summarized.\n\n"
                "## References\n\n"
                "[1] Pedregosa F, Varoquaux G, Gramfort A, et al. Scikit-learn: Machine Learning in Python[J]. Journal of Machine Learning Research, 2011, 12: 2825-2830.\n"
                "[2] Pedregosa F, et al. Scikit-learn: Machine learning in Python. Journal of Machine Learning Research, 2011, 12(85): 2825-2830.\n"
                "[3] Huangfu Q, Hall J A J. Parallelizing the dual revised simplex method[J]. Mathematical Programming Computation, 2018, 10(1): 119-142.\n"
                "[4] Chen T, Guestrin C. XGBoost: A scalable tree boosting system[C]//Proceedings of the 22nd ACM SIGKDD International Conference on Knowledge Discovery and Data Mining. New York: ACM, 2016: 785-794.\n"
                '[5] J. Doe, K. Roe, and L. Poe, "Deep Grid Control," IEEE Trans. Smart Grid, vol. 14, no. 2, pp. 812-825, 2023.\n'
                "[6] Breiman, L. (2001). Random forests. Machine Learning, 45(1), 5-32.\n",
                encoding="utf-8",
            )
            out_dir = root / "out_gbt"
            res = convert_to_ieee_conference(md, out_dir)
            self.assertEqual(res["reference_keys"], ["ref1", "ref2", "ref3", "ref4", "ref5", "ref6"])
            bib = (out_dir / "references.bib").read_text(encoding="utf-8")

            # ref1: GB/T with [J] and multiple authors + et al.
            self.assertIn("@article{ref1,", bib)
            self.assertIn("author = {Pedregosa, F. and Varoquaux, G. and Gramfort, A. and others}", bib)
            self.assertIn("title = {{Scikit-learn: Machine Learning in Python}}", bib)
            self.assertIn("journal = {Journal of Machine Learning Research}", bib)
            self.assertIn("volume = {12}", bib)
            self.assertIn("pages = {2825--2830}", bib)
            self.assertIn("year = {2011}", bib)

            # ref2: GB/T without [J], single author + et al., vol(issue): pages
            self.assertIn("@article{ref2,", bib)
            self.assertIn("author = {Pedregosa, F. and others}", bib)
            self.assertIn("title = {{Scikit-learn: Machine learning in Python}}", bib)
            self.assertIn("number = {85}", bib)
            self.assertNotIn("title = {{et al.", bib)

            # ref3: GB/T multi-initial second author (Hall J A J)
            self.assertIn("@article{ref3,", bib)
            self.assertIn("author = {Huangfu, Q. and Hall, J. A. J.}", bib)
            self.assertIn("title = {{Parallelizing the dual revised simplex method}}", bib)
            self.assertIn("journal = {Mathematical Programming Computation}", bib)
            self.assertIn("volume = {10}", bib)
            self.assertIn("number = {1}", bib)
            self.assertIn("pages = {119--142}", bib)
            self.assertNotIn("title = {{Hall J A J", bib)

            # ref4: GB/T conference [C]//
            self.assertIn("@inproceedings{ref4,", bib)
            self.assertIn("author = {Chen, T. and Guestrin, C.}", bib)
            self.assertIn("title = {{XGBoost: A scalable tree boosting system}}", bib)
            self.assertIn("booktitle = {Proceedings of the 22nd ACM SIGKDD", bib)
            self.assertIn("pages = {785--794}", bib)
            self.assertIn("year = {2016}", bib)

            # ref5: IEEE quoted multi-author with vol/no/pp
            self.assertIn("@article{ref5,", bib)
            self.assertIn("author = {J. Doe and K. Roe and L. Poe}", bib)
            self.assertIn("title = {{Deep Grid Control}}", bib)
            self.assertIn("journal = {IEEE Trans. Smart Grid}", bib)
            self.assertIn("volume = {14}", bib)
            self.assertIn("number = {2}", bib)
            self.assertIn("pages = {812--825}", bib)

            # ref6: APA style
            self.assertIn("@article{ref6,", bib)
            self.assertIn("author = {Breiman, L.}", bib)
            self.assertIn("title = {{Random forests}}", bib)
            self.assertIn("journal = {Machine Learning}", bib)
            self.assertIn("volume = {45}", bib)
            self.assertIn("pages = {5--32}", bib)
            self.assertIn("year = {2001}", bib)

    def test_manifest_results_task_numbering_aligns_with_question(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            manifest_path = root / "results-manifest.json"
            manifest_path.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "data_nature": "measured",
                    "results": [
                        {
                            "question": "Q1",
                            "experiment_id": "EXP-001",
                            "metric": "roc_auc",
                            "value": 0.904,
                            "baseline_value": 0.812,
                            "verified": True,
                        },
                        {
                            "question": "Q1",
                            "experiment_id": "EXP-001",
                            "metric": "f1",
                            "value": 0.84,
                            "baseline_value": 0.72,
                            "verified": True,
                        },
                        {
                            "question": "Q2",
                            "experiment_id": "EXP-002",
                            "metric": "objective_value",
                            "value": 12450,
                            "baseline_value": 14100,
                            "verified": True,
                        },
                        {
                            "experiment_id": "EXP-003",
                            "metric": "relative_gap",
                            "value": 0.012,
                            "verified": True,
                        },
                    ],
                }),
                encoding="utf-8",
            )
            md = root / "tasks.md"
            md.write_text(
                "# Multi-Question Evaluation\n\n"
                "## Abstract\n\nEvaluation across prediction and optimization tasks.\n\n"
                "Keywords: forecasting, optimization\n\n"
                "## Experimental Setup and Results\n\n"
                "Results are verified against reproducible manifests.\n",
                encoding="utf-8",
            )
            out_dir = root / "out_tasks"
            convert_to_ieee_conference(md, out_dir, results_path=manifest_path)
            tex = (out_dir / "main.tex").read_text(encoding="utf-8")
            self.assertIn("Task 1 & ROC-AUC & 0.904 & 0.812", tex)
            self.assertIn("Task 1 & F1-Score & 0.84 & 0.72", tex)
            self.assertIn("Task 2 & Objective Value & 12450 & 14100", tex)
            self.assertNotIn("Task 3 & Objective Value", tex)
            self.assertIn("Task 4 & Optimality Gap & 0.012", tex)

    def test_synthetic_demo_data_nature_and_unverified_claim_invariant(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md = root / "paper.md"
            md.write_text(
                "# Synthetic Demo Benchmark\n\n"
                "## Abstract\n\nOur model achieves AUC 0.904 vs 0.812.\n\n"
                "Keywords: benchmark, classification\n\n"
                "## Experimental Setup and Results\n\n"
                "Cross-validated AUC reaches 0.904 compared to baseline 0.812.\n",
                encoding="utf-8",
            )

            # Case A: data_nature="synthetic_demo" is preserved + warning emitted
            m_demo = root / "manifest_demo.json"
            m_demo.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "data_nature": "synthetic_demo",
                    "results": [
                        {
                            "question": "Q1",
                            "metric": "roc_auc",
                            "value": 0.904,
                            "baseline_value": 0.812,
                            "verified": True,
                        }
                    ],
                }),
                encoding="utf-8",
            )
            out_demo = root / "out_demo"
            res_demo = convert_to_ieee_conference(md, out_demo, results_path=m_demo)
            self.assertTrue(res_demo["claim_evidence"])
            self.assertTrue(all(c["data_nature"] == "synthetic_demo" for c in res_demo["claim_evidence"]))
            self.assertTrue(any(w["code"] == "SYNTHETIC_DEMO_DATA_USED" for w in res_demo["warnings"]))
            self.assertIn("synthetic_demo_disclosure", {t["item"] for t in res_demo["submission_todos"]})
            self.assertTrue(res_demo["all_claims_verified"])
            self.assertEqual(res_demo["unverified_claims_count"], 0)
            aud_demo = audit_conference_dir(out_demo)
            self.assertTrue(aud_demo["all_claims_verified"])
            self.assertEqual(aud_demo["status"], "NEEDS_AUTHOR_ACTION")

            # Case B: unrecognized/omitted data_nature -> downgraded to "unverified" => all_claims_verified MUST be False
            m_unv = root / "manifest_unverified.json"
            m_unv.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "data_nature": "unrecognized_custom_tag",
                    "results": [
                        {
                            "question": "Q1",
                            "metric": "roc_auc",
                            "value": 0.904,
                            "baseline_value": 0.812,
                            "verified": True,
                        }
                    ],
                }),
                encoding="utf-8",
            )
            out_unv = root / "out_unv"
            res_unv = convert_to_ieee_conference(md, out_unv, results_path=m_unv)
            self.assertTrue(all(c["data_nature"] == "unverified" for c in res_unv["claim_evidence"]))
            self.assertFalse(res_unv["all_claims_verified"])
            self.assertGreater(res_unv["unverified_claims_count"], 0)
            aud_unv = audit_conference_dir(out_unv)
            self.assertFalse(aud_unv["all_claims_verified"])
            self.assertGreater(aud_unv["unverified_claims_count"], 0)

            # Case C: recognized data_nature="measured", but one claim is unverified/downgraded -> all_claims_verified False
            m_down = root / "manifest_downgraded.json"
            m_down.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "data_nature": "measured",
                    "results": [
                        {
                            "question": "Q1",
                            "metric": "roc_auc",
                            "value": 0.904,
                            "baseline_value": 0.812,
                            "verified": False,
                        }
                    ],
                }),
                encoding="utf-8",
            )
            res_down = convert_to_ieee_conference(md, root / "out_down", results_path=m_down)
            self.assertFalse(res_down["all_claims_verified"])
            self.assertGreater(res_down["unverified_claims_count"], 0)

    def test_ieee_abstract_strips_citations_and_section_iv_cross_references(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            figs_dir = root / "figs"
            figs_dir.mkdir()
            (figs_dir / "perf.png").write_bytes(_DUMMY_PNG)
            manifest_path = root / "results-manifest.json"
            manifest_path.write_text(
                json.dumps({
                    "manifest_version": 1,
                    "data_nature": "measured",
                    "results": [
                        {
                            "question": "Q1",
                            "metric": "roc_auc",
                            "value": 0.91,
                            "baseline_value": 0.82,
                            "verified": True,
                        }
                    ],
                }),
                encoding="utf-8",
            )
            md = root / "ieee_details.md"
            md.write_text(
                "# IEEE Academic Details Verification\n\n"
                "## Abstract\n\n"
                "Building upon prior frameworks [1] and recent solvers [1, 2], we evaluate calibrated models \\cite{ref1} over $[0, 1]$ with AUC = 0.91.\n\n"
                "Keywords: calibration, IEEE formatting\n\n"
                "## 1. Introduction\n\n"
                "Prior work established strong foundations [1, 2].\n\n"
                "## 2. Experimental Setup and Results\n\n"
                "The proposed classifier attains AUC = 0.91 versus baseline 0.82 across five folds.\n\n"
                "![Figure 1: ROC curve comparison](perf.png)\n\n"
                "## References\n\n"
                "[1] Pedregosa F, et al. Scikit-learn: Machine Learning in Python[J]. Journal of Machine Learning Research, 2011, 12: 2825-2830.\n"
                "[2] Huangfu Q, Hall J A J. Parallelizing the dual revised simplex method[J]. Mathematical Programming Computation, 2018, 10(1): 119-142.\n",
                encoding="utf-8",
            )
            out_dir = root / "out_details"
            convert_to_ieee_conference(md, out_dir, results_path=manifest_path, figures_dir=figs_dir)
            tex = (out_dir / "main.tex").read_text(encoding="utf-8")

            # Abstract contains NO \cite and NO leftover numeric [1], preserves math $[0, 1]$
            m_abs = tex.split(r"\begin{abstract}", 1)[1].split(r"\end{abstract}", 1)[0]
            self.assertNotIn(r"\cite", m_abs)
            self.assertNotIn("[1]", m_abs)
            self.assertIn("$[0, 1]$", m_abs)
            # Introduction retains citations
            self.assertIn(r"\cite{ref1,ref2}", tex)

            # Section IV auto-inserts explicit cross-references to Fig. and Table
            sec4 = tex.split(r"\section{Experimental Setup and Results}", 1)[1].split(r"\section{", 1)[0]
            self.assertIn(r"Fig.~\ref{fig:f1}", sec4)
            self.assertIn(r"Table~\ref{tab:t1}", sec4)

            # Existing explicit references in Section IV are NOT duplicated
            md_cited = root / "ieee_details_cited.md"
            md_cited.write_text(
                "# IEEE Explicit Reference Preservation\n\n"
                "## Abstract\n\nSummary text.\n\n"
                "Keywords: calibration\n\n"
                "## 1. Experimental Setup and Results\n\n"
                "Results are plotted in Fig.~\\ref{fig:f1} and listed in Table~\\ref{tab:t1}.\n\n"
                "![Figure 1: ROC curve comparison](perf.png)\n",
                encoding="utf-8",
            )
            out_cited = root / "out_cited"
            convert_to_ieee_conference(md_cited, out_cited, results_path=manifest_path, figures_dir=figs_dir)
            tex_cited = (out_cited / "main.tex").read_text(encoding="utf-8")
            sec4_cited = tex_cited.split(r"\section{Experimental Setup and Results}", 1)[1].split(r"\section{", 1)[0]
            self.assertNotIn("the empirical evaluation details the comparative performance", sec4_cited)

    def test_cli_positional_arguments_for_convert_and_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = _write_synthetic_qimen_project(root)
            out_dir = root / "pos_out"

            buf_conv = io.StringIO()
            with redirect_stdout(buf_conv):
                rc_conv = conference_cli_main([
                    "convert",
                    str(project),
                    "--out", str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc_conv, 0)
            conv_payload = json.loads(buf_conv.getvalue())
            self.assertEqual(conv_payload["status"], "CONVERTED")

            buf_aud = io.StringIO()
            with redirect_stdout(buf_aud):
                rc_aud = conference_cli_main([
                    "audit",
                    str(out_dir),
                    "--json",
                ])
            self.assertEqual(rc_aud, 0)
            aud_payload = json.loads(buf_aud.getvalue())
            self.assertTrue(aud_payload["tex_file_synced"])

            # Conflicting positional and flag values return exit code 2
            other_dir = root / "other_project"
            other_dir.mkdir()
            buf_err = io.StringIO()
            with redirect_stdout(buf_err):
                rc_err = conference_cli_main([
                    "convert",
                    str(project),
                    "--source", str(other_dir),
                    "--json",
                ])
            self.assertEqual(rc_err, 2)


if __name__ == "__main__":
    unittest.main()
