"""Unit tests for QIMEN self-contained offline interactive HTML audit report."""

from __future__ import annotations

import contextlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cumcm_lab import delivery_pack, html_report, paper_visual_audit as pva, qimen_cli
from cumcm_lab.experiments import sidecar_manifest
from cumcm_lab.report_renderer import render_html_report


def _build_diagnostic_pdf(path: Path) -> Path:
    import pymupdf
    from PIL import Image

    buf = io.BytesIO()
    with Image.new("RGB", (64, 64), (30, 80, 150)) as img:
        img.save(buf, format="PNG")
    low_dpi_png = buf.getvalue()

    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        p1 = doc.new_page(width=595, height=842)
        p1.insert_text((72, 100), "Page 1: Clean Title and Verified Modeling Results", fontsize=14)
        p1.insert_text((72, 140), "RMSE drops by 18.4% compared to the zero-feature baseline.", fontsize=11)

        p2 = doc.new_page(width=595, height=842)
        p2.insert_text((16, 220), "Intruding body line past 12mm margin </script><img src=x>", fontsize=11)
        p2.draw_rect(pymupdf.Rect(584, 180, 595, 420), color=(0, 0, 0), fill=(0, 0, 0))

        p3 = doc.new_page(width=595, height=842)
        p3.insert_text((72, 100), "Page 3: Low DPI raster figure", fontsize=12)
        p3.insert_image(pymupdf.Rect(72, 140, 216, 284), stream=low_dpi_png)
        doc.save(path)
    return path


class TestHtmlReport(unittest.TestCase):
    def test_end_to_end_html_report_generation_offline_and_xss_safe(self) -> None:
        try:
            import pymupdf  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError:
            self.skipTest("PyMuPDF/Pillow not installed")

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "demo_proj"
            for rel in ("paper", "outputs/tables", "figures", "src"):
                (project / rel).mkdir(parents=True)

            pdf_path = _build_diagnostic_pdf(project / "paper" / "main.pdf")
            (project / "paper" / "main.tex").write_text(
                r"\documentclass{article}\begin{document}Hello\end{document}",
                encoding="utf-8",
            )
            (project / "outputs" / "tables" / "metrics.csv").write_text(
                "model,rmse,mae\nbaseline,10.0,8.2\nproposed,8.16,NaN\n",
                encoding="utf-8",
            )
            (project / "src" / "solve.py").write_text("print('ok')\n", encoding="utf-8")
            sidecar_manifest.collect_sidecar_manifest(project)
            delivery_pack.build_delivery_pack(
                project,
                contest="apmcm",
                problem_code="B",
                team_number="260001",
                paper_pdf=pdf_path,
                paper_tex=project / "paper" / "main.tex",
            )

            out_html = project / "outputs" / "qimen-report.html"
            summary = html_report.generate_html_report(
                project,
                output_path=out_html,
                pdf=pdf_path,
                run_checks=True,
                dpi=96,
            )
            self.assertTrue(out_html.is_file())
            self.assertEqual(summary["status"], "FAIL")
            self.assertEqual(summary["page_count"], 3)
            self.assertGreaterEqual(summary["error_count"], 1)
            self.assertGreaterEqual(summary["warning_count"], 1)

            content = out_html.read_text(encoding="utf-8")
            self.assertIn("<!DOCTYPE html>", content)
            self.assertIn("data:image/jpeg;base64,", content)
            # Zero external CDN stylesheets or scripts
            self.assertNotRegex(content, r'<script[^>]+src="https?://')
            self.assertNotRegex(content, r'<link[^>]+href="https?://')

            # Embedded JSON parses cleanly and neutralizes </script> breakout attempts
            match = re.search(
                r'<script id="qimen-report-data" type="application/json">(.*?)</script>',
                content,
                re.S,
            )
            self.assertIsNotNone(match)
            assert match is not None
            embedded_raw = match.group(1)
            self.assertNotIn("</script>", embedded_raw)
            embedded = json.loads(embedded_raw)
            self.assertEqual(embedded["summary"]["page_count"], 3)
            self.assertTrue(embedded["sidecar"]["present"])
            self.assertTrue(embedded["sidecar"]["verified"])
            self.assertEqual(len(embedded["sidecar"]["tables"]), 1)
            self.assertIsNotNone(embedded["delivery"])
            self.assertTrue(any(f["code"] == "SIDECAR_TABLE_QUALITY_WARNING" for f in embedded["findings"]))

    def test_render_html_escapes_malicious_project_name_and_payload(self) -> None:
        html_out = render_html_report(
            {
                "status": "PASS",
                "project_name": "</title><script>alert(1)</script>",
                "pdf_name": "a<b>.pdf",
                "generated_at": "2026-12-09T00:00:00Z",
                "summary": {"page_count": 0, "ok_pages": 0, "warn_pages": 0, "fail_pages": 0, "error_count": 0, "warning_count": 0},
                "findings": [
                    {"code": "TEST", "severity": "warning", "page": None, "message": "</script><!-- html comment --><svg onload=alert(1)>"}
                ],
                "visual_audit": None,
                "sidecar": {"present": False, "tables": [], "figures": [], "scripts": []},
            },
            embed_images=False,
        )
        self.assertNotIn("<script>alert(1)</script>", html_out)
        self.assertIn("&lt;/title&gt;&lt;script&gt;alert(1)&lt;/script&gt;", html_out)
        m = re.search(r'<script id="qimen-report-data" type="application/json">(.*?)</script>', html_out, re.S)
        self.assertIsNotNone(m)
        assert m is not None
        self.assertNotIn("<!--", m.group(1))
        self.assertNotIn("\\!", m.group(1))
        parsed = json.loads(m.group(1))
        self.assertEqual(parsed["findings"][0]["message"], "</script><!-- html comment --><svg onload=alert(1)>")

    def test_empty_project_explicit_errors_paper_check_fail_path_safety_and_fresh_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty_proj = root / "empty_proj"
            empty_proj.mkdir()

            # 1. Unaudited empty directory must NEVER return PASS.
            d_non_strict = html_report.build_audit_dashboard_data(empty_proj, strict=False)
            self.assertEqual(d_non_strict["status"], "WARN")
            self.assertIn("NO_AUDIT_EVIDENCE", [f["code"] for f in d_non_strict["findings"]])

            d_strict = html_report.build_audit_dashboard_data(empty_proj, strict=True)
            self.assertEqual(d_strict["status"], "FAIL")

            # 2. Explicit missing or corrupt report path must raise, not silently pass.
            with self.assertRaises(FileNotFoundError):
                html_report.build_audit_dashboard_data(empty_proj, visual_report_path=root / "nope.json")
            bad_json = root / "bad.json"
            bad_json.write_text("{broken", encoding="utf-8")
            with self.assertRaises(ValueError):
                html_report.build_audit_dashboard_data(empty_proj, paper_check_path=bad_json)

            # 3. paper_check with warnings & status=FAIL must NOT be downgraded to PASS.
            pc_fail = root / "paper-check.json"
            pc_fail.write_text(
                json.dumps({"status": "FAIL", "warnings": ["MC0000 placeholder team number"], "checks": []}),
                encoding="utf-8",
            )
            d_pc = html_report.build_audit_dashboard_data(empty_proj, paper_check_path=pc_fail)
            self.assertEqual(d_pc["status"], "FAIL")
            self.assertTrue(any(f["code"] == "PAPER_CHECK_WARNING" for f in d_pc["findings"]))

            # 4. External secret text file referenced as png_path must NOT be embedded in HTML.
            secret_file = root / "outside_secret.txt"
            secret_file.write_text("TOP_SECRET_CONTENT_DO_NOT_EXFILTRATE", encoding="utf-8")
            fake_report_dir = empty_proj / "outputs" / "visual-audit"
            fake_report_dir.mkdir(parents=True)
            evil_html = render_html_report(
                {
                    "status": "PASS",
                    "project_name": "proj",
                    "project_root": str(empty_proj),
                    "pdf_name": "a.pdf",
                    "generated_at": "2026-12-09T00:00:00Z",
                    "summary": {"page_count": 1, "ok_pages": 1, "warn_pages": 0, "fail_pages": 0, "error_count": 0, "warning_count": 0},
                    "findings": [],
                    "visual_audit": {
                        "report_path": str(fake_report_dir / "visual-audit-report.json"),
                        "pages": [{"page_number": 1, "status": "OK", "png_path": str(secret_file)}],
                    },
                    "sidecar": {"present": False, "tables": [], "figures": [], "scripts": []},
                },
                embed_images=True,
            )
            self.assertNotIn("data:image/", evil_html)
            self.assertNotIn("VE9QX1NFQ1JFVF9DT05URU5U", evil_html)

            # 5. run_checks=True must re-audit figures instead of serving stale cached figure-audit.json.
            fig_proj = root / "fig_proj"
            (fig_proj / "figures").mkdir(parents=True)
            (fig_proj / "outputs").mkdir(parents=True)
            (fig_proj / "outputs" / "figure-audit.json").write_text(
                json.dumps({"status": "PASS", "figure_count": 1, "figures": [], "findings": []}),
                encoding="utf-8",
            )
            # Corrupt/empty PNG on disk -> fresh audit must catch FAIL instead of reusing stale PASS.
            (fig_proj / "figures" / "broken.png").write_bytes(b"")
            d_fresh = html_report.build_audit_dashboard_data(fig_proj, run_checks=True)
            self.assertEqual(d_fresh["status"], "FAIL")

    def test_visual_audit_cli_html_flag_and_qimen_report_cli_routing(self) -> None:
        try:
            import pymupdf  # noqa: F401
            from PIL import Image  # noqa: F401
        except ImportError:
            self.skipTest("PyMuPDF/Pillow not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "cli_proj"
            (project / "paper").mkdir(parents=True)
            pdf_path = project / "paper" / "clean.pdf"
            with pymupdf.open() as doc:
                p = doc.new_page(width=595, height=842)
                p.insert_text((72, 100), "Clean single-page report.", fontsize=13)
                doc.save(pdf_path)

            # 1. paper_visual_audit --html auto output
            out_va = project / "outputs" / "va"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = pva.main([str(pdf_path), "--out", str(out_va), "--dpi", "96", "--html", "--json"])
            self.assertEqual(rc, 0)
            va_payload = json.loads(buf.getvalue())
            html_auto = Path(va_payload["html_report_path"])
            self.assertTrue(html_auto.is_file())
            self.assertEqual(html_auto.name, "qimen-report.html")

            # 2. qimen report CLI via qimen_cli dispatcher
            out_cli_html = project / "outputs" / "dashboard.html"
            buf2 = io.StringIO()
            with (
                mock.patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
                mock.patch.object(
                    qimen_cli.sys,
                    "argv",
                    ["qimen", "report", "--project", str(project), "--out", str(out_cli_html), "--json"],
                ),
                contextlib.redirect_stdout(buf2),
            ):
                rc2 = qimen_cli.main()
            self.assertEqual(rc2, 0)
            rep_payload = json.loads(buf2.getvalue())
            self.assertEqual(rep_payload["status"], "PASS")
            self.assertTrue(out_cli_html.is_file())

            # 3. qimen paper visual-audit --html via main qimen_cli -> cli.py route
            out_va_cli = project / "outputs" / "va_cli"
            buf3 = io.StringIO()
            with (
                mock.patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
                mock.patch.object(
                    qimen_cli.sys,
                    "argv",
                    [
                        "qimen",
                        "paper",
                        "visual-audit",
                        str(pdf_path),
                        "--out",
                        str(out_va_cli),
                        "--dpi",
                        "96",
                        "--workers",
                        "1",
                        "--html",
                    ],
                ),
                contextlib.redirect_stdout(buf3),
            ):
                rc3 = qimen_cli.main()
            self.assertEqual(rc3, 0, buf3.getvalue())
            va_cli_payload = json.loads(buf3.getvalue())
            self.assertEqual(va_cli_payload["workflow"], "paper_visual_audit")
            self.assertTrue(Path(va_cli_payload["html_report_path"]).is_file())

            # 4. qimen paper qa --html via main qimen_cli -> cli.py route
            tex_path = project / "paper" / "clean.tex"
            tex_path.write_text(
                "\\documentclass{article}\n\\begin{document}\nClean body.\n\\end{document}\n",
                encoding="utf-8",
            )
            out_qa_html = project / "outputs" / "qa-dashboard.html"
            buf4 = io.StringIO()
            with (
                mock.patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
                mock.patch.object(
                    qimen_cli.sys,
                    "argv",
                    [
                        "qimen",
                        "paper",
                        "qa",
                        "--project",
                        str(project),
                        "--tex",
                        str(tex_path),
                        "--pdf",
                        str(pdf_path),
                        "--out",
                        str(project / "outputs" / "qa_va"),
                        "--dpi",
                        "96",
                        "--html",
                        str(out_qa_html),
                    ],
                ),
                contextlib.redirect_stdout(buf4),
            ):
                rc4 = qimen_cli.main()
            self.assertIn(rc4, (0, 1), buf4.getvalue())
            qa_payload = json.loads(buf4.getvalue())
            self.assertEqual(qa_payload["workflow"], "paper_qa")
            self.assertEqual(Path(qa_payload["html_report_path"]).resolve(), out_qa_html.resolve())
            self.assertTrue(out_qa_html.is_file())
            self.assertIn("QIMEN", out_qa_html.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
