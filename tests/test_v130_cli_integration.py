"""Integration tests for QIMEN 1.3.0 wired CLI and dual-engine hooks."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pymupdf

from cumcm_lab import __version__
from cumcm_lab.paper_agent._typeset_docx import export_markdown_bundle
from cumcm_lab.qimen_cli import main as qimen_main


def _run_qimen(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with mock.patch.object(sys, "argv", ["qimen", *argv]):
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = qimen_main()
    return rc, stdout.getvalue(), stderr.getvalue()


class TestV130CliIntegration(unittest.TestCase):
    def test_version_matches_project(self) -> None:
        manifest = Path(__file__).resolve().parents[1] / "CANONICAL_MANIFEST.json"
        self.assertEqual(__version__, json.loads(manifest.read_text(encoding="utf-8"))["version"])
        rc, out, _ = _run_qimen(["--version"])
        self.assertEqual(rc, 0)
        self.assertEqual(out.strip(), f"QIMEN {__version__}")

    def test_export_markdown_bundle_typst_engine_switch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "paper.md"
            md_path.write_text(
                "# Robust Supply Dispatch Optimization\n\n"
                "## Abstract\n\nCost fell by 12.4% ($\\alpha = 0.05$).\n\n"
                "Keywords: optimization; dispatch\n\n"
                "## Model Formulation\n\nWe minimize $\\sum_{i=1}^{n} c_i x_i$.\n",
                encoding="utf-8",
            )
            out_dir = root / "typst_out"
            res = export_markdown_bundle(
                md_path,
                out_dir,
                contest="APMCM",
                language="en",
                compile_pdf=False,
                engine="typst",
            )
            self.assertEqual(res["engine"], "typst")
            self.assertEqual(res["template_id"], "apmcm")
            self.assertTrue(Path(res["main_typ"]).is_file())
            with self.assertRaises(ValueError):
                export_markdown_bundle(md_path, out_dir, compile_pdf=False, engine="invalid")

    def test_qimen_paper_visual_audit_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = root / "sample.pdf"
            doc = pymupdf.open()
            for idx in range(1, 3):
                page = doc.new_page(width=595, height=842)
                page.insert_text((72, 100), f"QIMEN Visual Audit Test Page {idx}", fontsize=14)
            doc.save(pdf_path)
            doc.close()

            out_dir = root / "audit_out"
            rc, out, err = _run_qimen(
                ["paper", "visual-audit", "--pdf", str(pdf_path), "--output-dir", str(out_dir), "--dpi", "96"]
            )
            self.assertEqual(rc, 0, msg=err or out)
            payload = json.loads(out)
            self.assertEqual(payload["workflow"], "paper_visual_audit")
            self.assertEqual(payload["page_count"], 2)
            self.assertEqual(payload["status"], "PASS")
            self.assertTrue((out_dir / "visual-audit-report.json").is_file())

    def test_qimen_paper_export_typst_and_conference_cli(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "contest.md"
            md_path.write_text(
                "# Urban Cold-Chain Routing\n\n"
                "## Abstract\n\nTotal travel cost drops by 9.8% over greedy baseline.\n\n"
                "Keywords: routing; MILP\n\n"
                "## Problem 1 Model\n\nMinimize total routing cost with capacity constraints.\n\n"
                "## Results\n\nOptimal cost reaches 142.5 USD with 0.0% constraint violation.\n",
                encoding="utf-8",
            )
            typst_dir = root / "typst_pkg"
            rc_t, out_t, err_t = _run_qimen(
                [
                    "paper",
                    "export-typst",
                    "--markdown",
                    str(md_path),
                    "--output-dir",
                    str(typst_dir),
                    "--contest",
                    "cumcm",
                    "--no-compile",
                ]
            )
            self.assertEqual(rc_t, 0, msg=err_t or out_t)
            payload_t = json.loads(out_t)
            self.assertEqual(payload_t["template_id"], "cumcm")
            self.assertTrue(Path(payload_t["main_typ"]).is_file())

            conf_dir = root / "ieee_pkg"
            rc_c, out_c, err_c = _run_qimen(
                [
                    "paper",
                    "to-conference",
                    str(md_path),
                    "--out",
                    str(conf_dir),
                ]
            )
            self.assertEqual(rc_c, 0, msg=err_c or out_c)
            payload_c = json.loads(out_c)
            self.assertEqual(payload_c["workflow"], "paper_to_conference")
            self.assertTrue((conf_dir / "main.tex").is_file())
            self.assertTrue((conf_dir / "references.bib").is_file())
            self.assertTrue((conf_dir / "conversion-audit.json").is_file())

            rc_a, out_a, err_a = _run_qimen(["conference", "audit", "--dir", str(conf_dir), "--json"])
            self.assertEqual(rc_a, 0, msg=err_a or out_a)
            payload_a = json.loads(out_a)
            self.assertTrue(payload_a["tex_file_synced"])
            self.assertTrue(payload_a["manifest_in_sync"])

    def test_positional_and_strict_cli_aliases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = root / "warn.pdf"
            doc = pymupdf.open()
            page = doc.new_page(width=595, height=842)
            page.insert_text((72, 100), "Body with leaked **bold** marker and (eq:demo).", fontsize=12)
            doc.save(pdf_path)
            doc.close()

            out_dir = root / "strict_audit"
            rc, out, _ = _run_qimen(
                ["paper", "visual-audit", str(pdf_path), "--out", str(out_dir), "--dpi", "96", "--strict"]
            )
            self.assertEqual(rc, 1)
            payload = json.loads(out)
            self.assertEqual(payload["status"], "FAIL")

            md_path = root / "pos.md"
            md_path.write_text("# Test\n\n## 摘要\n\n内容。\n\n**关键词**：建模；优化\n\n## 一、模型\n\n正文。\n", encoding="utf-8")
            typst_out = root / "typst_pos"
            rc_t, out_t, err_t = _run_qimen(
                ["paper", "export-typst", str(md_path), "--out", str(typst_out), "--contest", "cumcm", "--no-compile"]
            )
            self.assertEqual(rc_t, 0, msg=err_t or out_t)
            self.assertTrue((typst_out / "main.typ").is_file())

            # Test --require-embedded-fonts on Standard-14 Helvetica PDF + cumcm_lab.cli conference dispatch
            std14_pdf = root / "std14.pdf"
            doc2 = pymupdf.open()
            p2 = doc2.new_page(width=595, height=842)
            p2.insert_text((72, 100), "Standard-14 Helvetica font test page.", fontsize=12)
            doc2.save(std14_pdf)
            doc2.close()
            rc_f, out_f, _ = _run_qimen(
                ["paper", "visual-audit", str(std14_pdf), "--out", str(root / "std14_audit"), "--dpi", "96", "--require-embedded-fonts", "--strict"]
            )
            self.assertEqual(rc_f, 1)
            self.assertEqual(json.loads(out_f)["status"], "FAIL")

            from cumcm_lab.cli import main as cli_main
            conf_out = root / "cli_conf"
            buf = io.StringIO()
            with mock.patch.object(sys, "argv", ["cumcm-lab", "conference", "convert", str(md_path), "--out", str(conf_out), "--json"]):
                with contextlib.redirect_stdout(buf):
                    rc_cc = cli_main()
            self.assertEqual(rc_cc, 0, msg=buf.getvalue())
            self.assertTrue((conf_out / "references.bib").is_file())

    def test_doctor_reports_optional_typst_and_drawio(self) -> None:
        from scripts.doctor import run_doctor

        report = run_doctor()
        self.assertIn("typst", report["optional_tools"])
        self.assertIn("drawio", report["optional_tools"])
        self.assertIn("optional_install_hints", report)
        self.assertIn("default_python_shadow", report["runtime_origin"])
        self.assertEqual(report["CORE_READY"], "PASS")


if __name__ == "__main__":
    unittest.main()
