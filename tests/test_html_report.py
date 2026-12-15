"""Unit tests for QIMEN self-contained offline interactive HTML audit report."""

from __future__ import annotations

import contextlib
import io
import json
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from cumcm_lab import delivery_pack, html_report, paper_visual_audit as pva, qimen_cli
from cumcm_lab.experiments import sidecar_manifest
from cumcm_lab.report_renderer import _safe_json_for_script, render_html_report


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

    def test_ready_requires_matching_audit_and_pack(self) -> None:
        from cumcm_lab.delivery_pack import build_delivery_pack
        from cumcm_lab.core.io import file_hash
        import pymupdf

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            sidecar_manifest.collect_sidecar_manifest(project)
            self.assertFalse(sidecar_manifest.collect_sidecar_manifest(project, verify=True)["verified"])
            empty = html_report.build_audit_dashboard_data(project, strict=True)
            self.assertEqual(empty["status"], "FAIL")
            self.assertIn("EMPTY_SIDECAR_MANIFEST", {f["code"] for f in empty["findings"]})
            (project / "src").mkdir()
            (project / "src/demo.py").write_text("x = 1", encoding="utf-8")
            sidecar_manifest.collect_sidecar_manifest(project)
            self.assertEqual(html_report.build_audit_dashboard_data(project)["status"], "WARN")
            pdf = project / "main.pdf"
            tex = project / "main.tex"
            tex.write_text(r"\documentclass{article}\begin{document}Results.\end{document}", encoding="utf-8")
            with pymupdf.open() as doc:
                doc.new_page().insert_text((80, 120), "Results of the prediction experiment.")
                doc.save(pdf)
            visual = {"status": "PASS", "pdf_path": str(pdf), "pdf_sha256": file_hash(pdf), "page_count": 1}
            qa = {"workflow": "paper_qa", "status": "PASS", "pdf_sha256": file_hash(pdf),
                  "tex": str(tex.resolve()), "tex_sha256": {str(tex.resolve()): file_hash(tex)}, "contest": "apmcm",
                  "stage_summary": {"visual_audit": "PASS", "paper_check": "PASS", "language_lint": "PASS"}}
            qa_path = project / "outputs/paper-qa.json"
            qa_path.write_text(json.dumps(qa), encoding="utf-8")
            pack = build_delivery_pack(project, paper_pdf=pdf, strict=True)
            self.assertEqual(pack["status"], "PASS", pack["findings"])
            ready = html_report.build_audit_dashboard_data(project, visual_data_override=visual)
            self.assertTrue(ready["submission_ready"], ready["findings"])
            self.assertIn("可交卷 · READY", render_html_report(ready))
            for target in (pdf, *(Path(item["path"]) for item in pack["deliverables"])):
                original = target.read_bytes()
                target.write_bytes(original + b"changed")
                bad = html_report.build_audit_dashboard_data(project, visual_data_override=visual)
                self.assertEqual(bad["status"], "FAIL")
                self.assertFalse(bad["submission_ready"])
                target.write_bytes(original)
            qa_path.write_text(json.dumps({**qa, "status": "FAIL"}), encoding="utf-8")
            self.assertFalse(html_report.build_audit_dashboard_data(project, visual_data_override=visual)["submission_ready"])
            qa_path.write_text(json.dumps({**qa, "stage_summary": {"visual_audit": "PASS"}}), encoding="utf-8")
            self.assertFalse(html_report.build_audit_dashboard_data(project, visual_data_override=visual)["submission_ready"])
            qa_path.unlink()
            self.assertFalse(html_report.build_audit_dashboard_data(project, visual_data_override=visual)["submission_ready"])
            qa_path.write_text(json.dumps(qa), encoding="utf-8")
            (project / "src/demo.py").write_text("x = 9", encoding="utf-8")
            sidecar_manifest.collect_sidecar_manifest(project)
            stale = html_report.build_audit_dashboard_data(project, visual_data_override=visual)
            self.assertIn("SUPPORT_OUTDATED", {item["code"] for item in stale["findings"]})
            self.assertFalse(stale["submission_ready"])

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
            self.assertEqual(rep_payload["status"], "WARN")
            self.assertFalse(rep_payload["submission_ready"])
            self.assertNotIn("可交卷 · READY", html_auto.read_text(encoding="utf-8"))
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

    def test_paper_qa_skip_visual_ignores_stale_artifacts_and_all_skipped_status(self) -> None:
        try:
            import pymupdf  # noqa: F401
        except ImportError:
            self.skipTest("PyMuPDF not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "stale_proj"
            (project / "paper").mkdir(parents=True)
            (project / "outputs" / "va").mkdir(parents=True)
            (project / "outputs" / "delivery").mkdir(parents=True)

            tex_path = project / "paper" / "clean.tex"
            tex_path.write_text(
                "\\documentclass{article}\n\\begin{document}\nHeat H1 shows RMSE 0.42.\n\\end{document}\n",
                encoding="utf-8",
            )
            pdf_path = project / "paper" / "clean.pdf"
            with pymupdf.open() as doc:
                p = doc.new_page(width=595, height=842)
                p.insert_text((72, 100), "Clean paper PDF", fontsize=12)
                doc.save(pdf_path)

            # Seed stale FAIL artifacts on disk that must be ignored when --skip-visual / paper qa runs
            (project / "outputs" / "paper-check.json").write_text(
                json.dumps({"status": "FAIL", "errors": ["stale paper check error"], "checks": []}),
                encoding="utf-8",
            )
            (project / "outputs" / "va" / "visual-audit-report.json").write_text(
                json.dumps({"status": "FAIL", "page_count": 1, "pages": [{"page_number": 1, "status": "FAIL"}], "findings": [{"code": "STALE_VA", "severity": "error", "page": 1, "message": "stale"}]}),
                encoding="utf-8",
            )
            (project / "outputs" / "figure-audit.json").write_text(
                json.dumps({"status": "FAIL", "findings": [{"code": "STALE_FIG", "severity": "error", "message": "stale"}]}),
                encoding="utf-8",
            )
            (project / "outputs" / "delivery" / "delivery-manifest.json").write_text(
                json.dumps({"status": "FAIL", "findings": [{"code": "STALE_DELIV", "severity": "error", "message": "stale"}]}),
                encoding="utf-8",
            )
            (project / "outputs" / "results-manifest.json").write_text(
                json.dumps({"sidecar_artifacts": {"tables": [], "figures": [], "scripts": []}}),
                encoding="utf-8",
            )

            pass_check = {
                "status": "PASS",
                "errors": [],
                "warnings": [],
                "info": [],
                "tex": str(tex_path.resolve()),
                "pdf": str(pdf_path.resolve()),
                "contest": "apmcm",
            }
            out_html = project / "outputs" / "qa-skip-visual.html"
            buf = io.StringIO()
            with (
                mock.patch("cumcm_lab.paper_check.run_paper_check", return_value=pass_check),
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
                        "--skip-visual",
                        "--html",
                        str(out_html),
                    ],
                ),
                contextlib.redirect_stdout(buf),
            ):
                rc = qimen_cli.main()
            self.assertEqual(rc, 0, buf.getvalue())
            qa_payload = json.loads(buf.getvalue())
            self.assertEqual(qa_payload["status"], "PASS")
            self.assertEqual(qa_payload["stages"]["visual_audit"]["status"], "skipped")
            embedded_match = re.search(
                r'<script id="qimen-report-data" type="application/json">(.*?)</script>',
                out_html.read_text(encoding="utf-8"),
                re.S,
            )
            self.assertIsNotNone(embedded_match)
            assert embedded_match is not None
            embedded = json.loads(embedded_match.group(1))
            self.assertEqual(embedded["status"], "PASS")
            self.assertIsNone(embedded["visual_audit"])
            self.assertIsNone(embedded["figure_audit"])
            self.assertIsNone(embedded["delivery"])
            self.assertFalse(embedded["sidecar"]["present"])

            # All-skipped (--pdf only + --skip-visual) must return WARN (or FAIL under --strict) and match HTML
            out_warn_html = project / "outputs" / "qa-all-skipped-warn.html"
            buf_warn = io.StringIO()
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
                        "--pdf",
                        str(pdf_path),
                        "--skip-visual",
                        "--html",
                        str(out_warn_html),
                    ],
                ),
                contextlib.redirect_stdout(buf_warn),
            ):
                rc_warn = qimen_cli.main()
            self.assertEqual(rc_warn, 0, buf_warn.getvalue())
            warn_payload = json.loads(buf_warn.getvalue())
            self.assertEqual(warn_payload["status"], "WARN")
            self.assertEqual(warn_payload["warning"], "No QA stages executed; all stages were skipped.")
            warn_match = re.search(
                r'<script id="qimen-report-data" type="application/json">(.*?)</script>',
                out_warn_html.read_text(encoding="utf-8"),
                re.S,
            )
            self.assertIsNotNone(warn_match)
            assert warn_match is not None
            warn_embedded = json.loads(warn_match.group(1))
            self.assertEqual(warn_embedded["status"], "WARN")
            self.assertIsNone(warn_embedded["visual_audit"])
            self.assertIn("NO_AUDIT_EVIDENCE", [f["code"] for f in warn_embedded["findings"]])

            out_fail_html = project / "outputs" / "qa-all-skipped-fail.html"
            buf_fail = io.StringIO()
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
                        "--pdf",
                        str(pdf_path),
                        "--skip-visual",
                        "--strict",
                        "--html",
                        str(out_fail_html),
                    ],
                ),
                contextlib.redirect_stdout(buf_fail),
            ):
                rc_fail = qimen_cli.main()
            self.assertEqual(rc_fail, 1, buf_fail.getvalue())
            fail_payload = json.loads(buf_fail.getvalue())
            self.assertEqual(fail_payload["status"], "FAIL")
            self.assertEqual(fail_payload["warning"], "No QA stages executed; all stages were skipped.")
            fail_match = re.search(
                r'<script id="qimen-report-data" type="application/json">(.*?)</script>',
                out_fail_html.read_text(encoding="utf-8"),
                re.S,
            )
            self.assertIsNotNone(fail_match)
            assert fail_match is not None
            self.assertEqual(json.loads(fail_match.group(1))["status"], "FAIL")

    def test_safe_json_for_script_sanitizes_non_finite_floats(self) -> None:
        raw = _safe_json_for_script(
            {
                "ok": True,
                "nope": False,
                "nan": float("nan"),
                "pos_inf": float("inf"),
                "nested": [1.5, float("-inf"), (float("nan"), 2)],
            }
        )

        def _reject_constant(token: str) -> None:
            raise ValueError(f"Non-standard JSON constant: {token}")

        parsed = json.loads(raw, parse_constant=_reject_constant)
        self.assertIs(parsed["ok"], True)
        self.assertIs(parsed["nope"], False)
        self.assertIsNone(parsed["nan"])
        self.assertIsNone(parsed["pos_inf"])
        self.assertEqual(parsed["nested"], [1.5, None, [None, 2]])

        html_out = render_html_report(
            {
                "status": "PASS",
                "project_name": "nan_proj",
                "pdf_name": "a.pdf",
                "generated_at": "2026-12-09T00:00:00Z",
                "summary": {"page_count": 1, "ok_pages": 1, "warn_pages": 0, "fail_pages": 0, "error_count": 0, "warning_count": 0},
                "findings": [],
                "visual_audit": {
                    "page_count": 1,
                    "pages": [{"page_number": 1, "status": "OK", "width_mm": float("nan"), "height_mm": float("inf"), "ink_ratio": float("nan")}],
                },
                "sidecar": {"present": False, "tables": [], "figures": [], "scripts": []},
            },
            embed_images=False,
        )
        m = re.search(r'<script id="qimen-report-data" type="application/json">(.*?)</script>', html_out, re.S)
        self.assertIsNotNone(m)
        assert m is not None
        strict_parsed = json.loads(m.group(1), parse_constant=_reject_constant)
        page0 = strict_parsed["visual_audit"]["pages"][0]
        self.assertAlmostEqual(page0["width_pt"], round(210.0 * 72.0 / 25.4, 2))
        self.assertAlmostEqual(page0["height_pt"], round(297.0 * 72.0 / 25.4, 2))
        self.assertIsNone(page0["ink_ratio"])

    def test_untrusted_report_path_outside_project_root_blocked(self) -> None:
        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow not installed")

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "proj"
            proj.mkdir()
            outside = root / "outside"
            outside.mkdir()
            outside_png = outside / "secret_page.png"
            with Image.new("RGB", (16, 16), (255, 0, 0)) as img:
                img.save(outside_png, format="PNG")

            payload = {
                "status": "PASS",
                "project_name": "proj",
                "project_root": str(proj),
                "pdf_name": "a.pdf",
                "generated_at": "2026-12-09T00:00:00Z",
                "summary": {"page_count": 1, "ok_pages": 1, "warn_pages": 0, "fail_pages": 0, "error_count": 0, "warning_count": 0},
                "findings": [],
                "visual_audit": {
                    "report_path": str(outside / "visual-audit-report.json"),
                    "pages": [{"page_number": 1, "status": "OK", "png_path": str(outside_png)}],
                },
                "sidecar": {"present": False, "tables": [], "figures": [], "scripts": []},
            }
            embedded_html = render_html_report(payload, embed_images=True)
            self.assertNotIn("data:image/", embedded_html)
            linked_html = render_html_report(payload, embed_images=False)
            m = re.search(r'<script id="qimen-report-data" type="application/json">(.*?)</script>', linked_html, re.S)
            self.assertIsNotNone(m)
            assert m is not None
            self.assertNotIn("preview_uri", json.loads(m.group(1))["visual_audit"]["pages"][0])

    def test_no_embed_images_emits_percent_encoded_file_uri(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            proj = root / "proj"
            pages_dir = proj / "outputs" / "va" / "pages"
            pages_dir.mkdir(parents=True)
            png_path = pages_dir / "page #1 copy.png"
            png_path.write_bytes(b"\x89PNG\r\n\x1a\n")

            html_out = render_html_report(
                {
                    "status": "PASS",
                    "project_name": "proj",
                    "project_root": str(proj),
                    "pdf_name": "a.pdf",
                    "generated_at": "2026-12-09T00:00:00Z",
                    "summary": {"page_count": 1, "ok_pages": 1, "warn_pages": 0, "fail_pages": 0, "error_count": 0, "warning_count": 0},
                    "findings": [],
                    "visual_audit": {
                        "report_path": str(proj / "outputs" / "va" / "visual-audit-report.json"),
                        "pages": [{"page_number": 1, "status": "OK", "png_path": str(png_path)}],
                    },
                    "sidecar": {"present": False, "tables": [], "figures": [], "scripts": []},
                },
                embed_images=False,
                allowed_preview_roots=(proj,),
            )
            m = re.search(r'<script id="qimen-report-data" type="application/json">(.*?)</script>', html_out, re.S)
            self.assertIsNotNone(m)
            assert m is not None
            uri = json.loads(m.group(1))["visual_audit"]["pages"][0]["preview_uri"]
            self.assertTrue(uri.startswith("file://"))
            self.assertIn("page%20%231%20copy.png", uri)
            self.assertEqual(uri, png_path.resolve().as_uri())

    def test_js_inspector_partial_audit_and_empty_filter_via_node_vm(self) -> None:
        html_out = render_html_report(
            {
                "status": "PASS",
                "project_name": "partial_proj",
                "pdf_name": "a.pdf",
                "generated_at": "2026-12-09T00:00:00Z",
                "summary": {"page_count": 10, "ok_pages": 1, "warn_pages": 0, "fail_pages": 0, "error_count": 0, "warning_count": 0},
                "findings": [],
                "visual_audit": {
                    "page_count": 10,
                    "pages": [
                        {
                            "page_number": 7,
                            "status": "OK",
                            "width_mm": 210,
                            "height_mm": 297,
                            "text_length": 100,
                            "ink_ratio": 0.05,
                            "fonts": ["Helvetica"],
                        }
                    ],
                    "findings": [],
                },
                "sidecar": {
                    "present": True,
                    "verified": True,
                    "tables": [{"path": "outputs/tables/bad.json", "parse_error": "Expecting value: line 1 column 1"}],
                    "figures": [],
                    "scripts": [],
                },
            },
            embed_images=False,
        )
        self.assertIn("全部 (1)</button>", html_out)
        self.assertIn("当前筛选条件下无匹配页面。", html_out)
        self.assertIn("Math.max(visual.page_count, pages.length)", html_out)

        if shutil.which("node") is None:
            return

        data_match = re.search(r'<script id="qimen-report-data" type="application/json">(.*?)</script>', html_out, re.S)
        js_match = re.search(r'<script id="qimen-report-data" type="application/json">.*?</script>\s*<script>(.*?)</script>', html_out, re.S)
        self.assertIsNotNone(data_match)
        self.assertIsNotNone(js_match)
        assert data_match is not None and js_match is not None

        node_harness = r"""
const vm = require("vm");
const fs = require("fs");
const [dataFile, jsFile] = process.argv.slice(2);
const dataText = fs.readFileSync(dataFile, "utf8");
const jsCode = fs.readFileSync(jsFile, "utf8");

function makeNode(tag, attrs = {}) {
  const listeners = {};
  const node = {
    tagName: String(tag).toUpperCase(),
    attributes: { ...attrs },
    children: [],
    parentNode: null,
    className: "",
    textContent: "",
    value: "",
    classList: {
      toggle(cls, force) {
        const set = new Set((node.className || "").split(/\s+/).filter(Boolean));
        if (force === undefined ? !set.has(cls) : force) set.add(cls);
        else set.delete(cls);
        node.className = Array.from(set).join(" ");
      },
      remove(cls) {
        node.classList.toggle(cls, false);
      },
    },
    setAttribute(k, v) { node.attributes[k] = String(v); },
    getAttribute(k) { return node.attributes[k] ?? null; },
    appendChild(child) {
      child.parentNode = node;
      node.children.push(child);
      return child;
    },
    removeChild(child) {
      node.children = node.children.filter((c) => c !== child);
    },
    get firstChild() { return node.children[0] || null; },
    addEventListener(ev, fn) { (listeners[ev] = listeners[ev] || []).push(fn); },
    click() { (listeners.click || []).forEach((fn) => fn({})); },
  };
  return node;
}
function collectText(node) {
  let out = node.textContent || "";
  for (const ch of node.children || []) out += collectText(ch);
  return out;
}

const dataEl = makeNode("script", { id: "qimen-report-data" });
dataEl.textContent = dataText;
const stage = makeNode("div", { id: "page-stage" });
const strip = makeNode("div", { id: "filmstrip" });
const tabBody = makeNode("div", { id: "tab-body" });
const btnAll = makeNode("button", { "data-page-filter": "ALL" });
const btnIssues = makeNode("button", { "data-page-filter": "ISSUES" });
const tabLedger = makeNode("button", { "data-tab": "ledger" });
const byId = {
  "qimen-report-data": dataEl,
  "page-stage": stage,
  "filmstrip": strip,
  "tab-body": tabBody,
};
const ctx = {
  document: {
    documentElement: makeNode("html"),
    getElementById(id) { return byId[id] || null; },
    createElement(tag) { return makeNode(tag); },
    createElementNS(_ns, tag) { return makeNode(tag); },
    createTextNode(t) { return { textContent: String(t), children: [] }; },
    querySelectorAll(sel) {
      if (sel === "[data-page-filter]") return [btnAll, btnIssues];
      if (sel === ".tab-btn") return [tabLedger];
      return [];
    },
    querySelector() { return null; },
    addEventListener() {},
  },
  window: { print() {} },
  navigator: {},
  setTimeout() {},
  JSON,
  Math,
  Array,
  Object,
  String,
  Number,
};
vm.runInNewContext(jsCode, ctx);
const initialStageText = collectText(stage);
if (!initialStageText.includes("第 7 / 10 页")) {
  throw new Error("Expected partial audit counter '第 7 / 10 页', got: " + initialStageText);
}
btnIssues.click();
const emptyStageText = collectText(stage);
if (!emptyStageText.includes("当前筛选条件下无匹配页面。")) {
  throw new Error("Expected empty filter notice, got: " + emptyStageText);
}
if (stage.children.some((c) => (c.className || "").includes("page-canvas-box"))) {
  throw new Error("Stale page-canvas-box remained in #page-stage after empty filter");
}
tabLedger.click();
const ledgerText = collectText(tabBody);
if (!ledgerText.includes("解析失败: Expecting value")) {
  throw new Error("Expected parse_error banner in ledger tab, got: " + ledgerText);
}
"""
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            data_f = tmp_dir / "data.json"
            js_f = tmp_dir / "app.js"
            harness_f = tmp_dir / "harness.js"
            data_f.write_text(data_match.group(1), encoding="utf-8")
            js_f.write_text(js_match.group(1), encoding="utf-8")
            harness_f.write_text(node_harness, encoding="utf-8")
            proc = subprocess.run(
                ["node", str(harness_f), str(data_f), str(js_f)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(proc.returncode, 0, msg=proc.stderr or proc.stdout)

    def test_sidecar_corrupt_json_table_yields_warning_and_strict_fail(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "sidecar_bad_json"
            (project / "outputs" / "tables").mkdir(parents=True)
            (project / "outputs" / "tables" / "broken.json").write_text("{invalid json", encoding="utf-8")
            sidecar_manifest.collect_sidecar_manifest(project)

            dash_warn = html_report.build_audit_dashboard_data(project, strict=False)
            self.assertEqual(dash_warn["status"], "WARN")
            parse_findings = [
                f for f in dash_warn["findings"]
                if f["code"] == "SIDECAR_TABLE_QUALITY_WARNING" and "解析失败:" in f["message"]
            ]
            self.assertEqual(len(parse_findings), 1)
            self.assertEqual(parse_findings[0]["severity"], "warning")

            dash_strict = html_report.build_audit_dashboard_data(project, strict=True)
            self.assertEqual(dash_strict["status"], "FAIL")

            html_out = render_html_report(dash_warn, embed_images=False)
            self.assertIn("解析失败:", html_out)

    def test_shell_project_without_results_manifest_blocks_submission_ready(self) -> None:
        from cumcm_lab.core.io import file_hash
        from cumcm_lab.delivery_pack import build_delivery_pack

        try:
            import pymupdf
        except ImportError:
            self.skipTest("PyMuPDF not installed")

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "shell_proj"
            (project / "outputs").mkdir(parents=True)
            pdf = project / "main.pdf"
            tex = project / "main.tex"
            tex.write_text(
                r"\documentclass{article}\begin{document}$E=mc^2$\end{document}",
                encoding="utf-8",
            )
            with pymupdf.open() as doc:
                doc.new_page(width=595, height=842).insert_text(
                    (80, 120),
                    "Single-page formula shell without experiments.",
                )
                doc.save(pdf)

            visual = {
                "status": "PASS",
                "pdf_path": str(pdf),
                "pdf_sha256": file_hash(pdf),
                "page_count": 1,
            }
            qa = {
                "workflow": "paper_qa",
                "status": "PASS",
                "pdf_sha256": file_hash(pdf),
                "tex": str(tex.resolve()),
                "tex_sha256": {str(tex.resolve()): file_hash(tex)},
                "contest": "apmcm",
                "stage_summary": {
                    "visual_audit": "PASS",
                    "paper_check": "PASS",
                    "language_lint": "PASS",
                },
                "stages": {"visual_audit": visual},
            }
            (project / "outputs" / "paper-qa.json").write_text(
                json.dumps(qa),
                encoding="utf-8",
            )
            pack = build_delivery_pack(project, paper_pdf=pdf, strict=True)
            self.assertEqual(pack["status"], "PASS", pack["findings"])
            self.assertFalse((project / "outputs" / "results-manifest.json").exists())

            # Non-strict mode: files_verified=True, content_verified=False -> WARN & not submission_ready
            dash = html_report.build_audit_dashboard_data(project, strict=False)
            self.assertEqual(dash["status"], "WARN")
            self.assertIs(dash["submission_ready"], False)
            self.assertIs(dash["files_verified"], True)
            self.assertIs(dash["content_verified"], False)
            self.assertEqual(dash["readiness_state"], "FILES_PASSED_CONTENT_PENDING")
            codes = {f["code"] for f in dash["findings"]}
            self.assertIn("CONTENT_VERIFICATION_PENDING", codes)

            rendered = render_html_report(dash, embed_images=False)
            self.assertIn("文件检查通过，内容待核对 · VERIFY CONTENT", rendered)
            self.assertNotIn("可交卷 · READY", rendered)

            out_html = project / "outputs" / "shell-report.html"
            rep_summary = html_report.generate_html_report(
                project,
                output_path=out_html,
                strict=False,
                embed_images=False,
            )
            self.assertEqual(rep_summary["status"], "WARN")
            self.assertIs(rep_summary["submission_ready"], False)
            self.assertIs(rep_summary["files_verified"], True)
            self.assertIs(rep_summary["content_verified"], False)
            self.assertEqual(rep_summary["readiness_state"], "FILES_PASSED_CONTENT_PENDING")

            # Strict mode: escalates CONTENT_VERIFICATION_PENDING to FAIL and CLI exits 1
            dash_strict = html_report.build_audit_dashboard_data(project, strict=True)
            self.assertEqual(dash_strict["status"], "FAIL")
            self.assertIs(dash_strict["submission_ready"], False)
            self.assertIs(dash_strict["files_verified"], True)
            self.assertIs(dash_strict["content_verified"], False)
            self.assertEqual(dash_strict["readiness_state"], "BLOCKED")
            strict_rendered = render_html_report(dash_strict, embed_images=False)
            self.assertIn("已拦截 · BLOCKED", strict_rendered)
            self.assertNotIn("可交卷 · READY", strict_rendered)

            with contextlib.redirect_stdout(io.StringIO()):
                rc_strict = html_report.main(
                    ["--project", str(project), "--out", str(out_html), "--strict", "--no-embed-images"]
                )
            self.assertEqual(rc_strict, 1)

            # Empty/unverified questions in results-manifest.json must still stay content_verified=False
            manifest_file = project / "outputs" / "results-manifest.json"
            manifest_file.write_text(
                json.dumps(
                    {
                        "manifest_version": 1,
                        "questions": {
                            "Q1": {"status": "unverified", "selected_model": "arima"}
                        },
                    }
                ),
                encoding="utf-8",
            )
            build_delivery_pack(project, paper_pdf=pdf, overwrite=True, strict=True)
            dash_unverified = html_report.build_audit_dashboard_data(project, strict=False)
            self.assertEqual(dash_unverified["status"], "WARN")
            self.assertIs(dash_unverified["submission_ready"], False)
            self.assertIs(dash_unverified["files_verified"], True)
            self.assertIs(dash_unverified["content_verified"], False)
            self.assertIn("CONTENT_VERIFICATION_PENDING", {f["code"] for f in dash_unverified["findings"]})

            # Validated question record in results-manifest.json satisfies content_verified=True -> READY
            manifest_file.write_text(
                json.dumps(
                    {
                        "manifest_version": 1,
                        "questions": {
                            "Q1": {
                                "status": "validated",
                                "selected_model": "xgboost",
                                "metrics": {"rmse": 0.42},
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            build_delivery_pack(project, paper_pdf=pdf, overwrite=True, strict=True)
            dash_ready = html_report.build_audit_dashboard_data(project, strict=False)
            self.assertEqual(dash_ready["status"], "PASS", dash_ready["findings"])
            self.assertIs(dash_ready["submission_ready"], True)
            self.assertIs(dash_ready["files_verified"], True)
            self.assertIs(dash_ready["content_verified"], True)
            self.assertEqual(dash_ready["readiness_state"], "READY")
            self.assertIn("可交卷 · READY", render_html_report(dash_ready, embed_images=False))

            # Script-only sidecar (0 tables) stays READY and appends table check notice on Sidecar KPI
            manifest_file.unlink()
            (project / "src").mkdir()
            (project / "src" / "only_script.py").write_text("ans = 42\n", encoding="utf-8")
            sidecar_manifest.collect_sidecar_manifest(project)
            build_delivery_pack(project, paper_pdf=pdf, overwrite=True, strict=True)
            dash_script_only = html_report.build_audit_dashboard_data(project, strict=False)
            self.assertEqual(dash_script_only["status"], "PASS", dash_script_only["findings"])
            self.assertIs(dash_script_only["submission_ready"], True)
            script_only_html = render_html_report(dash_script_only, embed_images=False)
            self.assertIn("可交卷 · READY", script_only_html)
            self.assertIn("未登记数据表，请人工核对正文数值", script_only_html)


if __name__ == "__main__":
    unittest.main()
