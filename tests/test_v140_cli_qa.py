"""Integration and CLI parser tests for QIMEN 1.4.0 QA, figure audit, manifest, and delivery wiring."""

from __future__ import annotations

import contextlib
import io
import json
import os
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import pymupdf
from PIL import Image, ImageDraw

from cumcm_lab import cli
from cumcm_lab import qimen_cli
from cumcm_lab.qimen_cli import main as qimen_main


def _run_qimen(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with mock.patch.object(sys, "argv", ["qimen", *argv]):
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = qimen_main()
    return rc, stdout.getvalue(), stderr.getvalue()


def _make_high_contrast_png(path: Path, *, size: tuple[int, int] = (1200, 800), dpi: int = 300) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", size, (255, 255, 255))
    try:
        draw = ImageDraw.Draw(img)
        w, h = size
        draw.rectangle((int(w * 0.1), int(h * 0.15), int(w * 0.35), int(h * 0.85)), fill=(20, 40, 80))
        draw.rectangle((int(w * 0.45), int(h * 0.25), int(w * 0.70), int(h * 0.85)), fill=(160, 35, 35))
        draw.line((int(w * 0.08), int(h * 0.86), int(w * 0.92), int(h * 0.86)), fill=(0, 0, 0), width=4)
        img.save(path, format="PNG", dpi=(dpi, dpi))
    finally:
        img.close()
    return path


def _make_sample_pdf(path: Path, *, pages: list[str] | None = None) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    page_texts = pages or [
        "Problem Chosen: B   2026 APMCM Summary Sheet   Team Control Number: 26311360\n\nSummary\nThis paper models heat transfer.\n\nKeywords: modeling; validation",
        "Team #26311360   Page 2 of 3\n\n1. Introduction\nWe evaluate Heat H1 and H5 on the held-out split.\n\nReferences\n[1] Author. Book [M]. New York: Springer, 2020: pp. 10-25.",
        "Team #26311360   Page 3 of 3\n\nAppendix A: Code Listing\nprint('ok')",
    ]
    doc = pymupdf.open()
    try:
        for text in page_texts:
            page = doc.new_page(width=595, height=842)
            y = 90
            for line in text.splitlines():
                if line.strip():
                    page.insert_text((72, y), line, fontsize=11)
                y += 18
        doc.save(path)
    finally:
        doc.close()
    return path


class TestV140CliQa(unittest.TestCase):
    def test_parser_accepts_v140_paper_subcommands(self) -> None:
        parser = cli._parser()

        va_pos = parser.parse_args(["paper", "visual-audit", "paper.pdf", "--max-body-pages", "25"])
        self.assertEqual(va_pos.domain, "paper")
        self.assertEqual(va_pos.action, "visual-audit")
        self.assertEqual(va_pos.pdf_pos, Path("paper.pdf"))
        self.assertIsNone(va_pos.pdf)
        self.assertEqual(va_pos.max_body_pages, 25)

        va_flag = parser.parse_args(
            [
                "paper",
                "visual-audit",
                "--pdf",
                "paper.pdf",
                "--max-pages",
                "47",
                "--max-body-pages",
                "25",
                "--strict",
            ]
        )
        self.assertEqual(va_flag.pdf, Path("paper.pdf"))
        self.assertEqual(va_flag.max_pages, 47)
        self.assertEqual(va_flag.max_body_pages, 25)
        self.assertTrue(va_flag.strict)

        chk_pos = parser.parse_args(["paper", "check", "Bapmcm26311360.tex"])
        self.assertEqual(chk_pos.action, "check")
        self.assertEqual(chk_pos.tex_pos, Path("Bapmcm26311360.tex"))
        self.assertIsNone(chk_pos.tex)
        self.assertFalse(chk_pos.strict)

        chk_flag = parser.parse_args(
            [
                "paper",
                "check",
                "--tex",
                "main.tex",
                "--pdf",
                "main.pdf",
                "--contest",
                "apmcm",
                "--project",
                "proj",
                "--strict",
            ]
        )
        self.assertEqual(chk_flag.tex, Path("main.tex"))
        self.assertEqual(chk_flag.pdf, Path("main.pdf"))
        self.assertEqual(chk_flag.contest, "apmcm")
        self.assertEqual(chk_flag.project, Path("proj"))
        self.assertTrue(chk_flag.strict)

        lint_pos = parser.parse_args(["paper", "lint", "draft.md"])
        self.assertEqual(lint_pos.action, "lint")
        self.assertEqual(lint_pos.source_pos, Path("draft.md"))
        self.assertIsNone(lint_pos.file)

        lint_tex = parser.parse_args(["paper", "lint", "--tex", "main.tex", "--strict"])
        self.assertEqual(lint_tex.file, Path("main.tex"))
        self.assertTrue(lint_tex.strict)

        lint_file = parser.parse_args(["paper", "lint", "--file", "draft.md"])
        self.assertEqual(lint_file.file, Path("draft.md"))

        qa_pos = parser.parse_args(["paper", "qa", "main.tex", "--skip-visual"])
        self.assertEqual(qa_pos.action, "qa")
        self.assertEqual(qa_pos.tex_pos, Path("main.tex"))
        self.assertTrue(qa_pos.skip_visual)

        qa_full = parser.parse_args(
            [
                "paper",
                "qa",
                "--tex",
                "main.tex",
                "--pdf",
                "main.pdf",
                "--project",
                "proj",
                "--contest",
                "apmcm",
                "--max-pages",
                "50",
                "--max-body-pages",
                "25",
                "--min-margin-mm",
                "10.5",
                "--dpi",
                "96",
                "--out",
                "qa_out",
                "--strict",
                "--require-embedded-fonts",
            ]
        )
        self.assertEqual(qa_full.tex, Path("main.tex"))
        self.assertEqual(qa_full.pdf, Path("main.pdf"))
        self.assertEqual(qa_full.project, Path("proj"))
        self.assertEqual(qa_full.contest, "apmcm")
        self.assertEqual(qa_full.max_pages, 50)
        self.assertEqual(qa_full.max_body_pages, 25)
        self.assertAlmostEqual(qa_full.min_margin_mm, 10.5)
        self.assertEqual(qa_full.dpi, 96)
        self.assertEqual(qa_full.output_dir, Path("qa_out"))
        self.assertTrue(qa_full.strict)
        self.assertTrue(qa_full.require_embedded_fonts)
        self.assertFalse(qa_full.skip_visual)

    def test_qimen_help_and_trace_map(self) -> None:
        rc, out, err = _run_qimen(["--help"])
        self.assertEqual(rc, 0, msg=err)
        self.assertIn("manifest", out)
        self.assertIn("delivery", out)
        self.assertEqual(qimen_cli._CLI_TRACE_MAP[("paper", "check")], ("qimen-review", "end"))
        self.assertEqual(qimen_cli._CLI_TRACE_MAP[("paper", "lint")], ("qimen-review", "end"))
        self.assertEqual(qimen_cli._CLI_TRACE_MAP[("paper", "qa")], ("qimen-review", "end"))

    def test_paper_lint_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            clean_md = root / "clean.md"
            clean_md.write_text(
                "# Modeling Results\n\nHeat H1 and H5 achieve RMSE 0.42 on the held-out split.\n",
                encoding="utf-8",
            )
            rc_clean, out_clean, err_clean = _run_qimen(["paper", "lint", str(clean_md)])
            self.assertEqual(rc_clean, 0, msg=err_clean or out_clean)
            payload_clean = json.loads(out_clean)
            self.assertEqual(payload_clean["workflow"], "paper_lint")
            self.assertEqual(payload_clean["status"], "PASS")
            self.assertEqual(payload_clean["finding_count"], 0)

            cliche_tex = root / "cliche.tex"
            cliche_tex.write_text(
                "% Comment about globally optimal should be ignored.\n"
                "Our novel approach achieves significant improvement on the benchmark.\n",
                encoding="utf-8",
            )
            rc_warn, out_warn, err_warn = _run_qimen(["paper", "lint", "--file", str(cliche_tex)])
            self.assertEqual(rc_warn, 0, msg=err_warn or out_warn)
            payload_warn = json.loads(out_warn)
            self.assertEqual(payload_warn["status"], "WARN")
            self.assertGreaterEqual(payload_warn["warning_count"], 1)
            self.assertEqual(payload_warn["error_count"], 0)

            rc_strict, out_strict, _ = _run_qimen(["paper", "lint", "--tex", str(cliche_tex), "--strict"])
            self.assertEqual(rc_strict, 1)
            payload_strict = json.loads(out_strict)
            self.assertEqual(payload_strict["status"], "FAIL")

            hard_md = root / "hard.md"
            hard_md.write_text(
                "The heuristic solution is globally optimal and 100% accurate across all cases.\n",
                encoding="utf-8",
            )
            rc_fail, out_fail, _ = _run_qimen(["paper", "lint", str(hard_md)])
            self.assertEqual(rc_fail, 1)
            payload_fail = json.loads(out_fail)
            self.assertEqual(payload_fail["status"], "FAIL")
            self.assertGreaterEqual(payload_fail["error_count"], 1)

            rc_missing, _, _ = _run_qimen(["paper", "lint"])
            self.assertEqual(rc_missing, 2)

    def test_paper_check_end_to_end_and_strict(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex_path = root / "Bapmcm26311360.tex"
            tex_path.write_text(
                "\\documentclass{article}\n"
                "\\newcommand{\\teamcontrolnumber}{26311360}\n"
                "\\newcommand{\\problemchosen}{B}\n"
                "\\begin{document}\n"
                "\\tableofcontents\n"
                "\\section{Introduction}\n"
                "We study heat transfer~\\cite{ref1}.\n"
                "\\begin{thebibliography}{9}\n"
                "\\bibitem{ref1} Author. Book [M]. New York: Springer, 2020: pp. 10-25.\n"
                "\\end{thebibliography}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            pdf_path = _make_sample_pdf(root / "Bapmcm26311360.pdf")

            rc_real, out_real, err_real = _run_qimen(
                ["paper", "check", "--tex", str(tex_path), "--pdf", str(pdf_path), "--contest", "apmcm"]
            )
            payload_real = json.loads(out_real)
            self.assertEqual(payload_real["workflow"], "paper_check", msg=err_real)
            self.assertIn(payload_real["status"], {"PASS", "WARN", "FAIL"})
            self.assertIsInstance(payload_real["errors"], list)
            self.assertIsInstance(payload_real["warnings"], list)
            self.assertEqual(rc_real, 1 if payload_real["status"] == "FAIL" else 0)

            warn_report = {
                "status": "WARN",
                "errors": [],
                "warnings": ["Missing table of contents"],
                "info": [],
                "tex": str(tex_path.resolve()),
                "pdf": str(pdf_path.resolve()),
                "contest": "apmcm",
                "total_pages": 3,
                "body_pages": 1,
                "appendix_start_page": 3,
            }
            with mock.patch("cumcm_lab.paper_check.run_paper_check", return_value=warn_report):
                rc_w, out_w, _ = _run_qimen(["paper", "check", str(tex_path)])
                self.assertEqual(rc_w, 0)
                self.assertEqual(json.loads(out_w)["status"], "WARN")

                rc_s, out_s, _ = _run_qimen(["paper", "check", str(tex_path), "--strict"])
                self.assertEqual(rc_s, 1)
                self.assertEqual(json.loads(out_s)["status"], "FAIL")

            rc_missing, _, _ = _run_qimen(["paper", "check"])
            self.assertEqual(rc_missing, 2)

    def test_paper_qa_skip_visual_and_full_pipeline(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex_path = root / "manuscript.tex"
            tex_path.write_text(
                "\\documentclass{article}\n"
                "\\begin{document}\n"
                "Heat H1 and H5 show RMSE 0.42 on the held-out split.\n"
                "\\end{document}\n",
                encoding="utf-8",
            )

            # 1) Real end-to-end invocation with --skip-visual
            rc_skip, out_skip, err_skip = _run_qimen(
                ["paper", "qa", str(tex_path), "--contest", "apmcm", "--skip-visual"]
            )
            payload_skip = json.loads(out_skip)
            self.assertEqual(payload_skip["workflow"], "paper_qa", msg=err_skip)
            self.assertEqual(payload_skip["stages"]["visual_audit"]["status"], "skipped")
            self.assertEqual(payload_skip["stages"]["language_lint"]["status"], "PASS")
            self.assertIn(payload_skip["stages"]["paper_check"]["status"], {"PASS", "WARN", "FAIL"})
            self.assertEqual(rc_skip, 1 if payload_skip["status"] == "FAIL" else 0)

            # 2) Gracefully skips visual audit when no PDF exists and --pdf is not explicitly passed
            pass_check = {
                "status": "PASS",
                "errors": [],
                "warnings": [],
                "info": [],
                "tex": str(tex_path.resolve()),
                "pdf": None,
                "contest": "apmcm",
                "total_pages": None,
                "body_pages": None,
                "appendix_start_page": None,
            }
            with mock.patch("cumcm_lab.paper_check.run_paper_check", return_value=pass_check):
                rc_nopdf, out_nopdf, err_nopdf = _run_qimen(["paper", "qa", "--tex", str(tex_path)])
                self.assertEqual(rc_nopdf, 0, msg=err_nopdf or out_nopdf)
                payload_nopdf = json.loads(out_nopdf)
                self.assertEqual(payload_nopdf["status"], "PASS")
                self.assertEqual(payload_nopdf["contest"], "apmcm")
                self.assertEqual(payload_nopdf["stages"]["visual_audit"]["status"], "skipped")

            # 3) Full 3-stage QA with real PDF and --max-body-pages forwarded
            pdf_path = _make_sample_pdf(root / "manuscript.pdf")
            out_dir = root / "qa_visual_out"
            with mock.patch("cumcm_lab.paper_check.run_paper_check", return_value=pass_check) as mock_check:
                rc_full, out_full, err_full = _run_qimen(
                    [
                        "paper",
                        "qa",
                        "--tex",
                        str(tex_path),
                        "--pdf",
                        str(pdf_path),
                        "--contest",
                        "apmcm",
                        "--max-body-pages",
                        "25",
                        "--dpi",
                        "96",
                        "--out",
                        str(out_dir),
                    ]
                )
                self.assertEqual(rc_full, 0, msg=err_full or out_full)
                self.assertEqual(mock_check.call_args.kwargs.get("max_body_pages"), 25)
                payload_full = json.loads(out_full)
                self.assertEqual(payload_full["status"], "PASS")
                self.assertEqual(payload_full["stages"]["visual_audit"]["status"], "PASS")
                self.assertEqual(payload_full["stages"]["visual_audit"]["max_body_pages"], 25)
                self.assertTrue((out_dir / "visual-audit-report.json").is_file())

            # 4) paper visual-audit forwards --max-body-pages
            va_out = root / "va_body_out"
            rc_va, out_va, err_va = _run_qimen(
                [
                    "paper",
                    "visual-audit",
                    str(pdf_path),
                    "--out",
                    str(va_out),
                    "--dpi",
                    "96",
                    "--max-body-pages",
                    "25",
                ]
            )
            self.assertEqual(rc_va, 0, msg=err_va or out_va)
            payload_va = json.loads(out_va)
            self.assertEqual(payload_va["workflow"], "paper_visual_audit")
            self.assertEqual(payload_va["max_body_pages"], 25)
            self.assertEqual(payload_va["status"], "PASS")

    def test_qimen_figure_audit_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ok_dir = root / "figs_ok"
            _make_high_contrast_png(ok_dir / "fig1_results.png", size=(1200, 800), dpi=300)
            report_path = root / "figure-audit.json"

            rc_ok, out_ok, err_ok = _run_qimen(
                [
                    "figure",
                    "audit",
                    str(ok_dir),
                    "--min-dpi",
                    "300",
                    "--english-only",
                    "--output",
                    str(report_path),
                ]
            )
            self.assertEqual(rc_ok, 0, msg=err_ok or out_ok)
            payload_ok = json.loads(out_ok)
            self.assertEqual(payload_ok["status"], "PASS")
            self.assertEqual(payload_ok["figure_count"], 1)
            self.assertTrue(report_path.is_file())

            cjk_dir = root / "figs_cjk"
            _make_high_contrast_png(cjk_dir / "图1_测试.png", size=(1200, 800), dpi=300)
            rc_cjk, out_cjk, _ = _run_qimen(
                ["figure", "audit", str(cjk_dir), "--english-only", "--no-grayscale"]
            )
            self.assertEqual(rc_cjk, 1)
            payload_cjk = json.loads(out_cjk)
            self.assertEqual(payload_cjk["status"], "FAIL")
            self.assertGreaterEqual(payload_cjk["error_count"], 1)

    def test_qimen_manifest_collect_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "custom_proj"
            (proj / "src").mkdir(parents=True)
            (proj / "outputs" / "tables").mkdir(parents=True)
            (proj / "figures").mkdir(parents=True)

            (proj / "src" / "solve_q1.py").write_text("print('rmse=0.42')\n", encoding="utf-8")
            table_path = proj / "outputs" / "tables" / "q1_metrics.csv"
            table_path.write_text(
                "model,rmse,mae\nbaseline,0.85,0.61\nproposed,0.42,0.30\n",
                encoding="utf-8",
            )
            _make_high_contrast_png(proj / "figures" / "fig1_fit.png", size=(1200, 800), dpi=300)

            rc_col, out_col, err_col = _run_qimen(
                ["manifest", "collect", "--project", str(proj), "--json"]
            )
            self.assertEqual(rc_col, 0, msg=err_col or out_col)
            payload_col = json.loads(out_col)
            self.assertEqual(payload_col["status"], "COLLECTED")
            self.assertGreaterEqual(payload_col["table_count"], 1)
            self.assertGreaterEqual(payload_col["figure_count"], 1)
            self.assertGreaterEqual(payload_col["script_count"], 1)
            self.assertTrue((proj / "outputs" / "results-manifest.json").is_file())

            rc_ver, out_ver, err_ver = _run_qimen(
                ["manifest", "collect", "--project", str(proj), "--verify", "--json"]
            )
            self.assertEqual(rc_ver, 0, msg=err_ver or out_ver)
            payload_ver = json.loads(out_ver)
            self.assertEqual(payload_ver["status"], "PASS")
            self.assertTrue(payload_ver["verified"])

            table_path.write_text(
                "model,rmse,mae\nbaseline,0.85,0.61\nproposed,0.99,0.70\n",
                encoding="utf-8",
            )
            rc_drift, out_drift, _ = _run_qimen(
                ["manifest", "collect", "--project", str(proj), "--verify", "--json"]
            )
            self.assertEqual(rc_drift, 1)
            payload_drift = json.loads(out_drift)
            self.assertEqual(payload_drift["status"], "DRIFT")
            self.assertFalse(payload_drift["verified"])

    def test_qimen_delivery_pack_end_to_end(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "apmcm_proj"
            for sub in ("src", "outputs/tables", "figures", "paper", "data/raw"):
                (proj / sub).mkdir(parents=True)

            (proj / "src" / "solver.py").write_text("def solve():\n    return 42\n", encoding="utf-8")
            (proj / "outputs" / "tables" / "summary.csv").write_text("k,v\na,1.25\n", encoding="utf-8")
            _make_high_contrast_png(proj / "figures" / "fig1.png", size=(1200, 800), dpi=300)
            (proj / "data" / "raw" / "input.xlsb").write_bytes(b"RAWXLSB")
            (proj / "outputs" / "cache.npz").write_bytes(b"NPZDATA")
            (proj / "paper" / "Bapmcm26311360.aux").write_text("% aux build junk\n", encoding="utf-8")

            tex_path = proj / "paper" / "Bapmcm26311360.tex"
            tex_path.write_text("\\documentclass{article}\\begin{document}Body\\end{document}\n", encoding="utf-8")
            old_ts = time.time() - 10.0
            os.utime(tex_path, (old_ts, old_ts))
            pdf_path = _make_sample_pdf(proj / "paper" / "Bapmcm26311360.pdf")

            out_dir = root / "delivery_out"
            rc, out, err = _run_qimen(
                [
                    "delivery",
                    "pack",
                    "--project",
                    str(proj),
                    "--contest",
                    "apmcm",
                    "--problem-code",
                    "B",
                    "--team-number",
                    "26311360",
                    "--paper-pdf",
                    str(pdf_path),
                    "--paper-tex",
                    str(tex_path),
                    "--output-dir",
                    str(out_dir),
                    "--json",
                ]
            )
            self.assertEqual(rc, 0, msg=err or out)
            payload = json.loads(out)
            self.assertIsInstance(payload, dict)

            final_pdf = out_dir / "Bapmcm26311360.pdf"
            final_zip = out_dir / "Bapmcm26311360fj.zip"
            self.assertTrue(final_pdf.is_file())
            self.assertTrue(final_zip.is_file())
            self.assertTrue((out_dir / "DELIVERY_MANIFEST.md").is_file())
            self.assertTrue((out_dir / "delivery-manifest.json").is_file())

            with zipfile.ZipFile(final_zip, "r") as zf:
                names = zf.namelist()
            self.assertTrue(any(name.endswith("solver.py") for name in names), msg=names)
            self.assertFalse(any(name.lower().endswith((".xlsb", ".npz", ".aux", ".pdf")) for name in names), msg=names)


if __name__ == "__main__":
    unittest.main()
