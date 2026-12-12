"""Unit tests for QIMEN 1.4.0 sidecar manifest, figure audit, delivery pack, and timeline expansion."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import struct
import tempfile
import unittest
from unittest import mock
import zipfile
import zlib
from pathlib import Path

from cumcm_lab import delivery_pack, qimen_timeline
from cumcm_lab.experiments import sidecar_manifest
from cumcm_lab.figures import audit as figure_audit
from cumcm_lab.schemas.versioning import DocumentKind, assert_supported_version


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _png_chunk(chunk_type: bytes, data: bytes) -> bytes:
    crc = zlib.crc32(chunk_type + data) & 0xFFFFFFFF
    return struct.pack(">I", len(data)) + chunk_type + data + struct.pack(">I", crc)


def _write_minimal_png(
    path: Path,
    *,
    width: int = 32,
    height: int = 32,
    dpi: int | None = 300,
    rgb_rows: list[bytes] | None = None,
    text_chunk: tuple[str, str] | None = None,
) -> None:
    """Write a valid RGB PNG using stdlib zlib + struct (works even without Pillow)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    chunks = [_png_chunk(b"IHDR", ihdr)]
    if dpi is not None:
        ppu = round(dpi / 0.0254)
        chunks.append(_png_chunk(b"pHYs", struct.pack(">IIB", ppu, ppu, 1)))
    if text_chunk is not None:
        key, value = text_chunk
        payload = key.encode("latin-1") + b"\x00\x00\x00\x00\x00" + value.encode("utf-8")
        chunks.append(_png_chunk(b"iTXt", payload))
    if rgb_rows is None:
        # High-contrast checkerboard-like half dark / half white image
        row_a = b"\x10\x20\x30" * (width // 2) + b"\xff\xff\xff" * (width - width // 2)
        row_b = b"\xff\xff\xff" * width
        raw = b"".join(b"\x00" + (row_a if y < height // 2 else row_b) for y in range(height))
    else:
        raw = b"".join(b"\x00" + row for row in rgb_rows)
    chunks.append(_png_chunk(b"IDAT", zlib.compress(raw)))
    chunks.append(_png_chunk(b"IEND", b""))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + b"".join(chunks))


def _write_fake_pdf(path: Path, pages: int = 3) -> None:
    """Write minimal valid-header fake PDF bytes containing N /Type /Page objects."""
    path.parent.mkdir(parents=True, exist_ok=True)
    body = [b"%PDF-1.4\n", b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"]
    kids = " ".join(f"{idx + 3} 0 R" for idx in range(pages)).encode("ascii")
    body.append(b"2 0 obj << /Type /Pages /Count " + str(pages).encode("ascii") + b" /Kids [ " + kids + b" ] >> endobj\n")
    for idx in range(pages):
        body.append(f"{idx + 3} 0 obj << /Type /Page /Parent 2 0 R >> endobj\n".encode("ascii"))
    body.append(b"%%EOF\n")
    path.write_bytes(b"".join(body))


class TestSidecarManifest(unittest.TestCase):
    def test_collect_preserves_existing_questions_and_verifies_drift(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "custom_proj"
            (project / "outputs" / "tables").mkdir(parents=True)
            (project / "outputs" / "history").mkdir(parents=True)
            (project / "figures").mkdir(parents=True)
            (project / "src").mkdir(parents=True)

            # Existing schema-valid results-manifest.json with preserved Q1 record
            existing_manifest = {
                "manifest_version": 1,
                "project": {"name": "demo", "updated_at": "2026-01-01T00:00:00+00:00"},
                "questions": {"Q1": {"status": "validated", "selected_model": "ridge"}},
                "change_log": [{"timestamp": "2026-01-01T00:00:00+00:00", "action": "init", "source_experiment": "EXP-Q1-001"}],
            }
            manifest_path = project / "outputs" / "results-manifest.json"
            manifest_path.write_text(json.dumps(existing_manifest), encoding="utf-8")
            (project / "outputs" / "history" / "old.csv").write_text("x\n1\n", encoding="utf-8")

            csv_path = project / "outputs" / "tables" / "q1_metrics.csv"
            csv_path.write_text("model,rmse,mae\nbase,10.5,8.0\nours,4.25,NaN\nours2,6.0,3.5\n", encoding="utf-8")
            tsv_path = project / "outputs" / "tables" / "q2_scores.tsv"
            tsv_path.write_text("item\tscore\nA\t0.85\nB\t0.92\n", encoding="utf-8")
            json_path = project / "outputs" / "summary.json"
            json_path.write_text(json.dumps({"best_model": "ours", "rmse": 4.25}), encoding="utf-8")
            fig_path = project / "figures" / "fig1.png"
            _write_minimal_png(fig_path, width=40, height=40, dpi=300)
            script_path = project / "src" / "solve_q1.py"
            script_path.write_text("print('solved')\n", encoding="utf-8")

            res = sidecar_manifest.collect_sidecar_manifest(project)
            self.assertEqual(res["status"], "COLLECTED")
            self.assertEqual(res["table_count"], 3)
            self.assertEqual(res["figure_count"], 1)
            self.assertEqual(res["script_count"], 1)
            self.assertNotIn("outputs/history/old.csv", res["freeze_sha256"])
            self.assertNotIn("outputs/results-manifest.json", res["freeze_sha256"])
            self.assertEqual(res["freeze_sha256"]["outputs/tables/q1_metrics.csv"], _sha256(csv_path))

            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
            self.assertEqual(assert_supported_version(saved, DocumentKind.RESULTS_MANIFEST), 1)
            self.assertEqual(saved["questions"]["Q1"]["selected_model"], "ridge")
            self.assertEqual(len(saved["change_log"]), 1)

            tables_by_path = {t["path"]: t for t in saved["sidecar_artifacts"]["tables"]}
            csv_rec = tables_by_path["outputs/tables/q1_metrics.csv"]
            self.assertEqual(csv_rec["row_count"], 3)
            self.assertEqual(csv_rec["columns"], ["model", "rmse", "mae"])
            self.assertAlmostEqual(csv_rec["numeric_summary"]["rmse"]["min"], 4.25)
            self.assertAlmostEqual(csv_rec["numeric_summary"]["rmse"]["max"], 10.5)
            self.assertEqual(csv_rec["numeric_summary"]["mae"]["count"], 2)

            json_rec = tables_by_path["outputs/summary.json"]
            self.assertEqual(json_rec["json_type"], "dict")
            self.assertEqual(json_rec["top_level_keys"], ["best_model", "rmse"])

            # Verify PASS before edits
            v_pass = sidecar_manifest.collect_sidecar_manifest(project, verify=True)
            self.assertEqual(v_pass["status"], "PASS")
            self.assertTrue(v_pass["verified"])
            self.assertEqual(v_pass["drifted"], [])
            self.assertEqual(v_pass["missing"], [])
            self.assertEqual(v_pass["added"], [])

            # Mutate, delete, and add files -> DRIFT without mutating manifest
            before_bytes = manifest_path.read_bytes()
            csv_path.write_text("model,rmse,mae\nbase,11.0,8.0\n", encoding="utf-8")
            tsv_path.unlink()
            (project / "src" / "extra.py").write_text("x = 1\n", encoding="utf-8")

            v_drift = sidecar_manifest.collect_sidecar_manifest(project, verify=True)
            self.assertEqual(v_drift["status"], "DRIFT")
            self.assertFalse(v_drift["verified"])
            self.assertIn("outputs/tables/q1_metrics.csv", v_drift["drifted"])
            self.assertIn("outputs/tables/q2_scores.tsv", v_drift["missing"])
            self.assertIn("src/extra.py", v_drift["added"])
            self.assertEqual(manifest_path.read_bytes(), before_bytes)

    def test_cli_exit_codes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            (project / "src").mkdir(parents=True)
            (project / "src" / "main.py").write_text("x = 42\n", encoding="utf-8")

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_collect = sidecar_manifest.main(["collect", "--project", str(project), "--json"])
            self.assertEqual(rc_collect, 0)
            self.assertEqual(json.loads(buf.getvalue())["status"], "COLLECTED")

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_ok = sidecar_manifest.main(["collect", "--project", str(project), "--verify", "--json"])
            self.assertEqual(rc_ok, 0)
            self.assertTrue(json.loads(buf2.getvalue())["verified"])

            (project / "src" / "main.py").write_text("x = 99\n", encoding="utf-8")
            buf3 = io.StringIO()
            with contextlib.redirect_stdout(buf3):
                rc_drift = sidecar_manifest.main(["collect", "--project", str(project), "--verify", "--json"])
            self.assertEqual(rc_drift, 1)
            self.assertEqual(json.loads(buf3.getvalue())["status"], "DRIFT")

            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                rc_bad = sidecar_manifest.main(["collect", "--project", str(Path(tmp) / "missing_dir")])
            self.assertEqual(rc_bad, 2)

    def test_verify_ignores_audit_outputs_and_validates_against_schema(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "hybrid_proj"
            (project / "outputs" / "tables").mkdir(parents=True)
            (project / "figures").mkdir(parents=True)
            (project / "src").mkdir(parents=True)

            # Valid hybrid manifest with one predictionResult + sidecar outputs
            manifest_path = project / "outputs" / "results-manifest.json"
            hybrid = {
                "manifest_version": 1,
                "project": {"name": "hybrid", "updated_at": "2026-01-01T00:00:00+00:00"},
                "questions": {
                    "Q1": {
                        "result_type": "prediction",
                        "selected_model": "ridge",
                        "source_experiment": "EXP-Q1-001",
                        "metrics": {"mae": 1.2, "rmse": 1.8, "smape": 0.05},
                        "key_results": {"horizon_mean": 10.5},
                        "forecast_horizon": 3,
                        "baseline_comparison": {"baseline_metric": 2.4, "selected_metric": 1.8, "relative_improvement": 0.25},
                        "future_predictions_file": "outputs/tables/q1_future.csv",
                        "backtest_predictions_file": "outputs/tables/q1_backtest.csv",
                        "figures": [{"path": "figures/fig1.png", "generated_by": "src/plot.py", "experiment_id": "EXP-Q1-001"}],
                        "tables": [{"path": "outputs/tables/q1_future.csv", "data_source": "data/raw.csv", "experiment_id": "EXP-Q1-001"}],
                        "conclusions": [{"text": "Ridge lowers RMSE.", "supports": ["metrics.rmse"]}],
                        "validation": ["rolling-origin CV"],
                        "limitations": ["short sample"],
                        "status": "validated",
                    }
                },
                "change_log": [{"timestamp": "2026-01-01T00:00:00+00:00", "action": "update", "source_experiment": "EXP-Q1-001"}],
            }
            manifest_path.write_text(json.dumps(hybrid), encoding="utf-8")
            (project / "outputs" / "tables" / "q1_future.csv").write_text("t,y\n1,10.5\n2,11.0\n", encoding="utf-8")
            (project / "outputs" / "summary.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
            _write_minimal_png(project / "figures" / "fig1.png", width=32, height=32, dpi=300)
            (project / "src" / "plot.py").write_text("print('fig')\n", encoding="utf-8")

            sidecar_manifest.collect_sidecar_manifest(project)

            # Simulate post-collect QA runs writing audit JSONs/dirs under outputs/
            (project / "outputs" / "Bapmcm-visual-audit").mkdir(parents=True)
            (project / "outputs" / "Bapmcm-visual-audit" / "visual-audit-report.json").write_text(
                json.dumps({"status": "PASS"}), encoding="utf-8",
            )
            (project / "outputs" / "visual-audit").mkdir(parents=True)
            (project / "outputs" / "visual-audit" / "visual-audit-report.json").write_text(
                json.dumps({"status": "PASS"}), encoding="utf-8",
            )
            (project / "outputs" / "figure-audit.json").write_text(json.dumps({"status": "PASS"}), encoding="utf-8")
            (project / "outputs" / "paper-fidelity.json").write_text(json.dumps({"passed": True}), encoding="utf-8")

            v_res = sidecar_manifest.collect_sidecar_manifest(project, verify=True)
            self.assertEqual(v_res["status"], "PASS", msg=v_res)
            self.assertTrue(v_res["verified"])
            self.assertEqual(v_res["added"], [])

            # Validate generated hybrid manifest against official JSON schema
            try:
                import jsonschema
            except ImportError:
                return
            schema_path = Path(__file__).resolve().parents[1] / "schemas" / "result-manifest.schema.json"
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator.check_schema(schema)
            saved = json.loads(manifest_path.read_text(encoding="utf-8"))
            jsonschema.Draft202012Validator(schema).validate(saved)


class TestFiguresAudit(unittest.TestCase):
    def test_audit_dpi_blank_grayscale_and_cjk(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            good_dir = root / "good"
            _write_minimal_png(good_dir / "fig_clean.png", width=64, height=64, dpi=300)
            (good_dir / "fig_vec.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><text>Model Error (RMSE)</text></svg>',
                encoding="utf-8",
            )
            out_json = root / "audit-report.json"
            rep_good = figure_audit.audit_figures_dir(
                good_dir, min_dpi=300, english_only=True, check_grayscale=True, output=out_json,
            )
            self.assertEqual(rep_good["status"], "PASS", msg=rep_good)
            self.assertEqual(rep_good["figure_count"], 2)
            self.assertEqual(rep_good["error_count"], 0)
            self.assertEqual(rep_good["warning_count"], 0)
            self.assertTrue(out_json.is_file())

            # Test low DPI, blank figure, washed-out grayscale, and CJK detection
            bad_dir = root / "bad"
            _write_minimal_png(bad_dir / "low_dpi.png", width=64, height=64, dpi=72)
            _write_minimal_png(
                bad_dir / "blank.png",
                width=32,
                height=32,
                dpi=300,
                rgb_rows=[b"\xff\xff\xff" * 32 for _ in range(32)],
            )
            # Washed-out pale gray/yellow lines on white background (bg=255, fg~230 -> bg_contrast~25 < 40)
            pale_row = b"\xe8\xe8\xd8" * 16 + b"\xff\xff\xff" * 16
            _write_minimal_png(
                bad_dir / "washed_out.png",
                width=32,
                height=32,
                dpi=300,
                rgb_rows=[pale_row for _ in range(32)],
            )
            _write_minimal_png(
                bad_dir / "meta_cjk.png",
                width=32,
                height=32,
                dpi=300,
                text_chunk=("Title", "中文标题测试"),
            )
            (bad_dir / "cjk_vec.svg").write_text(
                '<svg xmlns="http://www.w3.org/2000/svg"><text>预测误差对比</text></svg>',
                encoding="utf-8",
            )

            rep_bad = figure_audit.audit_figures_dir(
                bad_dir, min_dpi=300, english_only=True, check_grayscale=True,
            )
            self.assertEqual(rep_bad["status"], "FAIL")
            codes_by_file: dict[str, set[str]] = {}
            for finding in rep_bad["findings"]:
                codes_by_file.setdefault(finding["file"], set()).add(finding["code"])

            self.assertIn("LOW_DPI", codes_by_file.get("low_dpi.png", set()))
            self.assertIn("CJK_TEXT_DETECTED", codes_by_file.get("meta_cjk.png", set()))
            self.assertIn("CJK_TEXT_DETECTED", codes_by_file.get("cjk_vec.svg", set()))
            if figure_audit._try_load_pillow() is not None:
                self.assertIn("BLANK_OR_FLAT_FIGURE", codes_by_file.get("blank.png", set()))
                self.assertIn("LOW_GRAYSCALE_CONTRAST", codes_by_file.get("washed_out.png", set()))


class TestDeliveryPack(unittest.TestCase):
    def test_reject_unreadable_pdfs_before_commit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp)
            good, bad = project / "main.pdf", project / "bad.pdf"
            _write_fake_pdf(good)
            for role in ("paper_pdf", "ai_pdf", "control_sheet"):
                for content in (b"", b"%PDF-1.7\n/Type /Page\n", b"not a pdf"):
                    with self.subTest(role=role, content=content):
                        bad.write_bytes(content)
                        args = {"paper_pdf": good, role: bad}
                        result = delivery_pack.build_delivery_pack(project, strict=True, **args)
                        self.assertEqual(result["status"], "FAIL")
                        self.assertIn("INVALID_PDF", {f["code"] for f in result["findings"]})
                        self.assertFalse((project / "outputs/delivery").exists())

    def test_apmcm_pack_exclusions_hashes_and_stale_pdf(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "apmcm_proj"
            for rel in (
                "src", "src/__pycache__", "outputs/tables", "figures", "paper",
                "data/raw", ".venv/lib", ".git/objects", ".pytest_cache",
            ):
                (project / rel).mkdir(parents=True)

            # Legitimate files that MUST be in support ZIP
            (project / "src" / "model.py").write_text("def solve(): return 1\n", encoding="utf-8")
            (project / "outputs" / "tables" / "q1_summary.csv").write_text("k,v\na,1.5\n", encoding="utf-8")
            _write_minimal_png(project / "figures" / "fig1.png", width=32, height=32, dpi=300)
            tex_path = project / "paper" / "Bapmcm26311360.tex"
            tex_path.write_text("\\documentclass{article}\n\\begin{document}Hi\\end{document}\n", encoding="utf-8")
            (project / "paper" / "refs.bib").write_text("@article{a,title={A}}\n", encoding="utf-8")

            # Forbidden raw data, caches, and LaTeX/PDF build junk that MUST be excluded
            (project / "data" / "raw" / "big.xlsb").write_bytes(b"RAWXLSB")
            (project / "outputs" / "tables" / "raw_copy.xlsx").write_bytes(b"XLSX")
            (project / "src" / "cache.npz").write_bytes(b"NPZ")
            (project / "src" / "arr.npy").write_bytes(b"NPY")
            (project / "src" / "__pycache__" / "model.cpython-311.pyc").write_bytes(b"PYC")
            (project / ".venv" / "lib" / "pkg.py").write_text("x = 1\n", encoding="utf-8")
            (project / ".git" / "objects" / "obj").write_bytes(b"GIT")
            (project / ".pytest_cache" / "v").write_text("1", encoding="utf-8")
            for junk in (
                "Bapmcm26311360.aux", "Bapmcm26311360.log", "Bapmcm26311360.out",
                "Bapmcm26311360.toc", "Bapmcm26311360.fdb_latexmk", "Bapmcm26311360.fls",
                "Bapmcm26311360.synctex.gz", "Bapmcm26311360.bbl", "Bapmcm26311360.blg",
            ):
                (project / "paper" / junk).write_text("junk", encoding="utf-8")

            pdf_path = project / "paper" / "Bapmcm26311360.pdf"
            _write_fake_pdf(pdf_path, pages=4)
            ai_pdf = project / "paper" / "ai_decl.pdf"
            _write_fake_pdf(ai_pdf, pages=1)
            ctrl_pdf = project / "paper" / "control_sheet.pdf"
            _write_fake_pdf(ctrl_pdf, pages=1)

            # Ensure PDF is strictly newer than TeX for clean PASS
            now = pdf_path.stat().st_mtime
            os.utime(tex_path, (now - 10, now - 10))
            os.utime(pdf_path, (now, now))

            out_dir = project / "outputs" / "delivery"
            pack = delivery_pack.build_delivery_pack(
                project,
                contest="apmcm",
                problem_code="B",
                team_number="26311360",
                paper_pdf=pdf_path,
                paper_tex=tex_path,
                ai_pdf=ai_pdf,
                control_sheet=ctrl_pdf,
                output_dir=out_dir,
            )
            self.assertEqual(pack["status"], "PASS")
            self.assertEqual(pack["paper_page_count"], 4)

            deliv_by_role = {d["role"]: d for d in pack["deliverables"]}
            self.assertEqual(deliv_by_role["paper_pdf"]["filename"], "Bapmcm26311360.pdf")
            self.assertEqual(deliv_by_role["support_zip"]["filename"], "Bapmcm26311360fj.zip")
            self.assertEqual(deliv_by_role["ai_pdf"]["filename"], "Bapmcm26311360ai.pdf")
            self.assertEqual(deliv_by_role["control_sheet"]["filename"], "control_sheet.pdf")
            self.assertEqual(
                deliv_by_role["paper_pdf"]["sha256"],
                _sha256(out_dir / "Bapmcm26311360.pdf"),
            )
            self.assertEqual(
                deliv_by_role["support_zip"]["sha256"],
                _sha256(out_dir / "Bapmcm26311360fj.zip"),
            )

            with zipfile.ZipFile(out_dir / "Bapmcm26311360fj.zip", "r") as zf:
                names = set(zf.namelist())
            self.assertIn("src/model.py", names)
            self.assertIn("outputs/tables/q1_summary.csv", names)
            self.assertIn("figures/fig1.png", names)
            self.assertIn("paper/Bapmcm26311360.tex", names)
            self.assertIn("paper/refs.bib", names)
            for forbidden in names:
                low = forbidden.lower()
                self.assertFalse(low.endswith((".xlsb", ".xlsx", ".xls", ".npz", ".npy", ".aux", ".log", ".out", ".toc", ".fdb_latexmk", ".fls", ".synctex.gz", ".bbl", ".blg", ".pyc", ".pyo", ".pdf")))
                self.assertNotIn("__pycache__", low)
                self.assertNotIn(".venv", low)
                self.assertNotIn(".git", low)
                self.assertNotIn(".pytest_cache", low)
                self.assertNotIn("delivery/", low)

            self.assertIn("src/model.py", pack["freeze_sha256"])
            self.assertIn("outputs/tables/q1_summary.csv", pack["freeze_sha256"])
            self.assertTrue((out_dir / "DELIVERY_MANIFEST.md").is_file())
            self.assertTrue((out_dir / "delivery-manifest.json").is_file())
            md_text = (out_dir / "DELIVERY_MANIFEST.md").read_text(encoding="utf-8")
            self.assertIn("Bapmcm26311360.pdf", md_text)
            self.assertIn("4 pages", md_text)

            # Non-empty output_dir without overwrite=True must refuse before touching files
            with self.assertRaises(delivery_pack.OutputDirectoryNotEmptyError):
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360",
                    paper_pdf=pdf_path, paper_tex=tex_path, output_dir=out_dir,
                )

            # Now make TeX newer than PDF -> STALE_PDF_OLDER_THAN_TEX
            os.utime(tex_path, (now + 20, now + 20))
            warn_pack = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf_path, paper_tex=tex_path, output_dir=out_dir, strict=False, overwrite=True,
            )
            self.assertEqual(warn_pack["status"], "WARN")
            self.assertEqual(warn_pack["findings"][0]["code"], "STALE_PDF_OLDER_THAN_TEX")

            strict_pack = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf_path, paper_tex=tex_path, output_dir=out_dir, strict=True, overwrite=True,
            )
            self.assertEqual(strict_pack["status"], "FAIL")

    def test_render_ai_declaration_tex_and_cli_emit(self) -> None:
        tex = delivery_pack.render_ai_declaration_tex(
            contest="apmcm",
            problem_code="B",
            team_number="26311360",
            contest_year="2026",
            tools=[{"tool": "GPT_5", "version": "2026", "purpose": "100% check & lint", "verification": "Verified"}],
        )
        self.assertIn(r"\documentclass[11pt,a4paper]{article}", tex)
        self.assertIn("2026 APMCM AI Usage Declaration", tex)
        self.assertIn("26311360", tex)
        self.assertIn(r"GPT\_5", tex)
        self.assertIn(r"100\% check \& lint", tex)
        self.assertIn(r"\end{document}", tex)

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            (project / "paper").mkdir(parents=True)
            _write_fake_pdf(project / "paper" / "main.pdf", pages=2)
            ai_tex_out = project / "paper" / "Bapmcm26311360ai.tex"
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = delivery_pack.main([
                    "pack", "--project", str(project), "--contest", "apmcm",
                    "--problem-code", "B", "--team-number", "26311360",
                    "--emit-ai-tex", str(ai_tex_out), "--json",
                ])
            self.assertEqual(rc, 0)
            self.assertTrue(ai_tex_out.is_file())
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["status"], "PASS")
            self.assertEqual(payload["paper_page_count"], 2)

    def test_output_dir_ancestor_and_project_root_guards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            work_root = Path(tmp) / "work"
            project = work_root / "proj"
            for rel in ("src", "outputs/tables", "figures", "paper"):
                (project / rel).mkdir(parents=True)
            (project / "src" / "solve.py").write_text("print(1)\n", encoding="utf-8")
            (project / "outputs" / "tables" / "q1.csv").write_text("a,b\n1,2\n", encoding="utf-8")
            _write_minimal_png(project / "figures" / "f1.png", width=32, height=32, dpi=300)
            (project / "paper" / "Bapmcm26311360.tex").write_text("\\documentclass{article}\n", encoding="utf-8")
            pdf_path = project / "paper" / "Bapmcm26311360.pdf"
            _write_fake_pdf(pdf_path, pages=3)
            now = pdf_path.stat().st_mtime
            os.utime(project / "paper" / "Bapmcm26311360.tex", (now - 10, now - 10))

            # output_dir == project root MUST raise ValueError
            with self.assertRaises(ValueError):
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360", output_dir=project,
                )

            # output_dir == ancestor of project contains proj/, so overwrite=False refuses
            with self.assertRaises(delivery_pack.OutputDirectoryNotEmptyError):
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360", output_dir=work_root,
                )

            # output_dir == ancestor of project with overwrite=True MUST still discover PDF and produce non-empty ZIP
            pack = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360", output_dir=work_root, overwrite=True,
            )
            self.assertEqual(pack["status"], "PASS")
            self.assertEqual(pack["paper_page_count"], 3)
            self.assertIn("src/solve.py", pack["zip_contents"])
            self.assertIn("outputs/tables/q1.csv", pack["zip_contents"])
            self.assertIn("figures/f1.png", pack["zip_contents"])
            self.assertIn("paper/Bapmcm26311360.tex", pack["zip_contents"])
            with zipfile.ZipFile(work_root / "Bapmcm26311360fj.zip", "r") as zf:
                self.assertIn("src/solve.py", set(zf.namelist()))

    def _build_minimal_project(self, root: Path) -> tuple[Path, Path, Path, Path, Path]:
        project = root / "proj"
        for rel in ("src", "outputs/tables", "figures", "paper"):
            (project / rel).mkdir(parents=True, exist_ok=True)
        (project / "src" / "model.py").write_text("def solve(): return 1\n", encoding="utf-8")
        metrics = project / "outputs" / "tables" / "metrics.csv"
        metrics.write_text("model,mae\nbase,10.0\nours,4.5\n", encoding="utf-8")
        fig = project / "figures" / "fig1.png"
        _write_minimal_png(fig, width=32, height=32, dpi=300)
        tex = project / "paper" / "Bapmcm26311360.tex"
        tex.write_text("\\documentclass{article}\n", encoding="utf-8")
        pdf = project / "paper" / "Bapmcm26311360.pdf"
        _write_fake_pdf(pdf, pages=3)
        now = pdf.stat().st_mtime
        os.utime(tex, (now - 10, now - 10))
        os.utime(pdf, (now, now))
        return project, metrics, fig, tex, pdf

    def test_output_dir_guards_missing_empty_nonempty_hidden_subdir_nondir_and_cli_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, _, _, tex, pdf = self._build_minimal_project(root)

            # 1. Non-existent dir succeeds without overwrite
            out_new = root / "out_new"
            res_new = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=out_new,
            )
            self.assertEqual(res_new["status"], "PASS")

            # 2. Existing empty dir succeeds without overwrite
            out_empty = root / "out_empty"
            out_empty.mkdir()
            res_empty = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=out_empty,
            )
            self.assertEqual(res_empty["status"], "PASS")

            # 3. Non-empty dir refused, preserving sentinel bytes & tree
            out_nonempty = root / "out_nonempty"
            out_nonempty.mkdir()
            sentinel = out_nonempty / "keep.txt"
            sentinel.write_bytes(b"KEEP_EXACT_BYTES\n")
            with self.assertRaises(delivery_pack.OutputDirectoryNotEmptyError):
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360",
                    paper_pdf=pdf, paper_tex=tex, output_dir=out_nonempty,
                )
            self.assertEqual([p.name for p in out_nonempty.iterdir()], ["keep.txt"])
            self.assertEqual(sentinel.read_bytes(), b"KEEP_EXACT_BYTES\n")

            # 4. Hidden dotfile only -> refused & untouched
            out_dot = root / "out_dot"
            out_dot.mkdir()
            (out_dot / ".hidden").write_bytes(b"DOT")
            with self.assertRaises(FileExistsError):
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360",
                    paper_pdf=pdf, paper_tex=tex, output_dir=out_dot,
                )
            self.assertEqual([p.name for p in out_dot.iterdir()], [".hidden"])

            # 5. Empty subdir only -> refused & untouched
            out_sub = root / "out_sub"
            (out_sub / "empty_child").mkdir(parents=True)
            with self.assertRaises(delivery_pack.OutputDirectoryNotEmptyError):
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360",
                    paper_pdf=pdf, paper_tex=tex, output_dir=out_sub,
                )
            self.assertEqual([p.name for p in out_sub.iterdir()], ["empty_child"])

            # 6. Regular file at output_dir -> DeliveryPackError (not OutputDirectoryNotEmptyError)
            out_file = root / "existing_file.txt"
            out_file.write_text("file", encoding="utf-8")
            with self.assertRaises(delivery_pack.DeliveryPackError) as ctx:
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360",
                    paper_pdf=pdf, paper_tex=tex, output_dir=out_file,
                )
            self.assertNotIsInstance(ctx.exception, delivery_pack.OutputDirectoryNotEmptyError)

            # 7. CLI --json refusal emits valid JSON on stdout and nothing on stderr, leaving --emit-ai-tex unwritten
            ai_tex_guard = root / "guard_ai.tex"
            out_buf, err_buf = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_buf), contextlib.redirect_stderr(err_buf):
                rc_refuse = delivery_pack.main([
                    "pack", "--project", str(project), "--contest", "apmcm",
                    "--problem-code", "B", "--team-number", "26311360",
                    "--output-dir", str(out_nonempty), "--emit-ai-tex", str(ai_tex_guard), "--json",
                ])
            self.assertEqual(rc_refuse, 1)
            self.assertEqual(err_buf.getvalue(), "")
            refused_payload = json.loads(out_buf.getvalue())
            self.assertEqual(refused_payload["status"], "FAIL")
            self.assertEqual(refused_payload["error_code"], "OUTPUT_DIR_NOT_EMPTY")
            self.assertFalse(ai_tex_guard.exists())
            self.assertEqual([p.name for p in out_nonempty.iterdir()], ["keep.txt"])

            # 8. CLI human refusal writes stderr, and --overwrite succeeds
            out_buf2, err_buf2 = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out_buf2), contextlib.redirect_stderr(err_buf2):
                rc_human = delivery_pack.main([
                    "pack", "--project", str(project), "--output-dir", str(out_nonempty),
                ])
            self.assertEqual(rc_human, 1)
            self.assertIn("not empty", err_buf2.getvalue().lower())

            out_buf3 = io.StringIO()
            with contextlib.redirect_stdout(out_buf3):
                rc_ovr = delivery_pack.main([
                    "pack", "--project", str(project), "--contest", "apmcm",
                    "--problem-code", "B", "--team-number", "26311360",
                    "--output-dir", str(out_nonempty), "--overwrite", "--json",
                ])
            self.assertEqual(rc_ovr, 0)
            self.assertEqual(json.loads(out_buf3.getvalue())["status"], "PASS")
            self.assertEqual(sentinel.read_bytes(), b"KEEP_EXACT_BYTES\n")

    def test_strict_sidecar_verification_fail_closed_and_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, metrics, fig, tex, pdf = self._build_minimal_project(root)

            # Absent manifest & non-sidecar manifest both PASS under strict=True
            p_nom = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_noman", strict=True,
            )
            self.assertEqual(p_nom["status"], "PASS")

            manifest_path = project / "outputs" / "results-manifest.json"
            manifest_path.write_text(
                json.dumps({"manifest_version": 1, "project": {"name": "p"}, "questions": {}, "change_log": []}),
                encoding="utf-8",
            )
            p_nosc = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_nosc", strict=True,
            )
            self.assertEqual(p_nosc["status"], "PASS")

            # Freeze sidecar manifest -> clean strict PASS
            sidecar_manifest.collect_sidecar_manifest(project)
            p_clean = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_clean", strict=True,
            )
            self.assertEqual(p_clean["status"], "PASS")
            self.assertEqual(p_clean["sidecar_verification"]["status"], "PASS")

            # 1-byte tamper -> FAIL with zero writes to non-existent or empty existing out_dir, and --emit-ai-tex blocked
            orig_metrics = metrics.read_bytes()
            metrics.write_bytes(orig_metrics.replace(b"4.5", b"4.6", 1))
            out_tamp = root / "out_tamper_new"
            out_tamp_empty = root / "out_tamper_empty"
            out_tamp_empty.mkdir()
            ai_tex_blocked = root / "blocked_ai.tex"

            p_tamp = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=out_tamp, strict=True,
            )
            self.assertEqual(p_tamp["status"], "FAIL")
            self.assertFalse(out_tamp.exists())
            self.assertIn("SIDECAR_ARTIFACT_DRIFT", [f["code"] for f in p_tamp["findings"]])
            self.assertTrue(any("metrics.csv" in f["message"] for f in p_tamp["findings"]))

            buf_json, err_json = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(buf_json), contextlib.redirect_stderr(err_json):
                rc_tamp = delivery_pack.main([
                    "pack", "--project", str(project), "--contest", "apmcm",
                    "--problem-code", "B", "--team-number", "26311360",
                    "--output-dir", str(out_tamp_empty), "--strict",
                    "--emit-ai-tex", str(ai_tex_blocked), "--json",
                ])
            self.assertEqual(rc_tamp, 1)
            self.assertEqual(err_json.getvalue(), "")
            self.assertEqual(list(out_tamp_empty.iterdir()), [])
            self.assertFalse(ai_tex_blocked.exists())
            self.assertEqual(json.loads(buf_json.getvalue())["status"], "FAIL")

            # Human-mode CLI output on failure
            buf_hum, err_hum = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(buf_hum), contextlib.redirect_stderr(err_hum):
                rc_hum = delivery_pack.main([
                    "pack", "--project", str(project), "--output-dir", str(out_tamp_empty), "--strict",
                ])
            self.assertEqual(rc_hum, 1)
            self.assertIn("[FAIL]", buf_hum.getvalue())
            self.assertIn("SIDECAR_ARTIFACT_DRIFT", buf_hum.getvalue())
            self.assertEqual(err_hum.getvalue(), "")

            # Combined stale PDF + sidecar drift -> BOTH findings preserved (sidecar does not mask stale PDF)
            now_pdf = pdf.stat().st_mtime
            os.utime(tex, (now_pdf + 20, now_pdf + 20))
            p_both = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=out_tamp, strict=True,
            )
            both_codes = {f["code"] for f in p_both["findings"]}
            self.assertEqual(both_codes, {"STALE_PDF_OLDER_THAN_TEX", "SIDECAR_ARTIFACT_DRIFT"})
            os.utime(tex, (now_pdf - 10, now_pdf - 10))
            metrics.write_bytes(orig_metrics)

            # Missing frozen figure -> SIDECAR_ARTIFACT_MISSING
            orig_fig = fig.read_bytes()
            fig.unlink()
            p_miss = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_miss", strict=True,
            )
            self.assertEqual([f["code"] for f in p_miss["findings"]], ["SIDECAR_ARTIFACT_MISSING"])
            fig.write_bytes(orig_fig)

            # Added untracked table -> SIDECAR_ARTIFACT_ADDED
            extra = project / "outputs" / "tables" / "extra.csv"
            extra.write_text("x\n1\n", encoding="utf-8")
            p_add = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_add", strict=True,
            )
            self.assertEqual([f["code"] for f in p_add["findings"]], ["SIDECAR_ARTIFACT_ADDED"])
            extra.unlink()

            # Corrupt JSON, non-dict JSON, non-dict sidecar_artifacts, directory manifest, and collect exception
            saved_manifest = manifest_path.read_bytes()
            for bad_payload in (b"{broken", b"[]", b'{"sidecar_artifacts": null}'):
                manifest_path.write_bytes(bad_payload)
                p_corrupt = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360",
                    paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_corrupt", strict=True,
                )
                codes = [f["code"] for f in p_corrupt["findings"]]
                self.assertEqual(codes, ["SIDECAR_MANIFEST_UNREADABLE"])
                self.assertNotIn("SIDECAR_ARTIFACT_MISSING", codes)

            manifest_path.unlink()
            manifest_path.mkdir()
            p_dir = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="26311360",
                paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_dirman", strict=True,
            )
            self.assertEqual([f["code"] for f in p_dir["findings"]], ["SIDECAR_MANIFEST_UNREADABLE"])
            manifest_path.rmdir()
            manifest_path.write_bytes(saved_manifest)

            with mock.patch("cumcm_lab.experiments.sidecar_manifest.collect_sidecar_manifest", side_effect=RuntimeError("boom")):
                p_exc = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="26311360",
                    paper_pdf=pdf, paper_tex=tex, output_dir=root / "out_exc", strict=True,
                )
                self.assertEqual([f["code"] for f in p_exc["findings"]], ["SIDECAR_VERIFICATION_ERROR"])


class TestTimelineOutputsExpansion(unittest.TestCase):
    def test_timeline_recognizes_outputs_tables_csv(self) -> None:
        self.assertTrue(qimen_timeline.is_result_file("outputs/tables/q1_summary.csv"))
        self.assertTrue(qimen_timeline.is_result_file("outputs/q1_summary.csv"))
        self.assertTrue(qimen_timeline.is_result_file("tables/q1_summary.csv"))
        self.assertFalse(qimen_timeline.is_result_file("data/raw/outputs/secret.csv"))
        self.assertFalse(qimen_timeline.is_result_file("outputs/paper-fidelity.json"))
        self.assertFalse(qimen_timeline.is_result_file("outputs/delivery/delivery-manifest.json"))
        self.assertFalse(qimen_timeline.is_result_file("outputs/visual-audit-report.json"))
        self.assertFalse(qimen_timeline.is_result_file("outputs/Bapmcm-visual-audit/visual-audit-report.json"))
        self.assertFalse(qimen_timeline.is_result_file("outputs/figure-audit.json"))

        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            (project / "outputs" / "tables").mkdir(parents=True)
            (project / "paper").mkdir(parents=True)
            (project / "outputs" / "tables" / "q1_summary.csv").write_text("m,v\nours,1.2\n", encoding="utf-8")
            (project / "paper" / "main.tex").write_text("Model RMSE 1.2\n", encoding="utf-8")
            _write_fake_pdf(project / "paper" / "main.pdf", pages=2)

            files = qimen_timeline.walk_files(project)
            self.assertEqual(qimen_timeline.deliverable_gaps(project, files), [])


if __name__ == "__main__":
    unittest.main()
