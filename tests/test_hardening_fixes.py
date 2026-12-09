"""Adversarial regression and performance-path tests for QIMEN hardening fixes."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
import zipfile

from cumcm_lab import delivery_pack, paper_check as pc
from cumcm_lab.core import io as core_io
from cumcm_lab.experiments import sidecar_manifest


def _write_fake_pdf(path: Path, pages: int = 2) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    body = [b"%PDF-1.4\n", b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"]
    kids = " ".join(f"{idx + 3} 0 R" for idx in range(pages)).encode("ascii")
    body.append(
        b"2 0 obj << /Type /Pages /Count "
        + str(pages).encode("ascii")
        + b" /Kids [ "
        + kids
        + b" ] >> endobj\n"
    )
    for idx in range(pages):
        body.append(f"{idx + 3} 0 obj << /Type /Page /Parent 2 0 R >> endobj\n".encode("ascii"))
    body.append(b"%%EOF\n")
    path.write_bytes(b"".join(body))


class TestPaperCheckHardening(unittest.TestCase):
    def test_clean_tex_handles_double_backslash_verb_verbatim_and_urls(self) -> None:
        raw = (
            "Row 1 \\\\% trailing comment after linebreak\n"
            "50\\% ok \\\\\\% still literal % real comment\n"
            "Code \\verb|50% raw| % comment after verb\n"
            "Star \\verb*+99% ok+ % comment after verb*\n"
            "Link \\url{https://example.com/a%20b} % comment after url\n"
            "Href \\href{https://example.com/x%2Fy}{label} % comment after href\n"
            "\\begin{verbatim}\n"
            "100% preserved inside verbatim\n"
            "\\end{verbatim}\n"
            "\\begin{lstlisting}\n"
            "% MATLAB comment & x % 2 preserved\n"
            "\\end{lstlisting}\n"
            "\\begin{minted}{python}\n"
            "rem = a % b\n"
            "\\end{minted}\n"
            "% final comment"
        )
        cleaned = pc.clean_tex(raw)
        self.assertIn("Row 1 \\\\\n", cleaned)
        self.assertNotIn("trailing comment", cleaned)
        self.assertIn("50\\% ok \\\\\\% still literal ", cleaned)
        self.assertNotIn("real comment", cleaned)
        self.assertIn(r"\verb|50% raw|", cleaned)
        self.assertNotIn("comment after verb", cleaned)
        self.assertIn(r"\verb*+99% ok+", cleaned)
        self.assertIn(r"\url{https://example.com/a%20b}", cleaned)
        self.assertNotIn("comment after url", cleaned)
        self.assertIn(r"\href{https://example.com/x%2Fy}{label}", cleaned)
        self.assertNotIn("comment after href", cleaned)
        self.assertIn("100% preserved inside verbatim", cleaned)
        self.assertIn("% MATLAB comment & x % 2 preserved", cleaned)
        self.assertIn("rem = a % b", cleaned)
        self.assertNotIn("final comment", cleaned)

    def test_read_tex_resolves_nested_inputs_relative_to_root_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sections").mkdir()
            (root / "main.tex").write_text(
                r"\begin{document}\input {sections/sec1}\end{document}",
                encoding="utf-8",
            )
            (root / "sections" / "sec1.tex").write_text(
                r"Intro \input {sections/sub}",
                encoding="utf-8",
            )
            (root / "sections" / "sub.tex").write_text(
                r"Nested leaf content",
                encoding="utf-8",
            )
            expanded = pc.read_tex(root / "main.tex")
            self.assertIn("Intro Nested leaf content", expanded)
            deps = pc.collect_tex_dependencies(root / "main.tex")
            self.assertIn((root / "sections" / "sub.tex").resolve(), deps)

            # Unreferenced sibling draft.tex must NOT pollute collected dependencies.
            draft = root / "draft.tex"
            draft.write_text("scratch notes", encoding="utf-8")
            self.assertNotIn(draft.resolve(), pc.collect_tex_dependencies(root / "main.tex"))

    def test_stale_nested_section_or_figure_fails_paper_check_and_run_paper_check(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sections").mkdir()
            (root / "figures").mkdir()
            tex = root / "main.tex"
            sub = root / "sections" / "q2.tex"
            fig = root / "figures" / "fig1.png"
            tex.write_text(
                r"\newcommand{\teamnumber}{MC1234}\begin{document}"
                r"\input{sections/q2}\cite{a}\begin{thebibliography}{9}\bibitem{a}Ref\end{thebibliography}"
                r"\end{document}",
                encoding="utf-8",
            )
            sub.write_text(
                "See Fig.~\\ref{fig:1}\\begin{figure}\\includegraphics[width=0.8\\textwidth]\n"
                "{figures/fig1}\\label{fig:1}\\end{figure}",
                encoding="utf-8",
            )
            fig.write_bytes(b"\x89PNG\r\n\x1a\nfake")
            log_path = tex.with_suffix(".log")
            pdf_path = tex.with_suffix(".pdf")
            log_path.write_text("Output written on main.pdf (1 page).", encoding="utf-8")
            _write_fake_pdf(pdf_path, pages=1)

            base = pdf_path.stat().st_mtime
            for src in (tex, sub, fig):
                os.utime(src, (base - 20, base - 20))
            os.utime(log_path, (base, base))
            os.utime(pdf_path, (base, base))

            with (
                mock.patch.object(
                    pc.subprocess,
                    "run",
                    return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
                ),
                mock.patch.object(pc, "check_pdf", return_value=([], 1)),
            ):
                clean_report = pc.check_paper(tex)
                self.assertEqual(clean_report["status"], "passed", clean_report)

                # Touch only nested sub-chapter (main.tex stays older than PDF).
                os.utime(sub, (base + 30, base + 30))
                stale_sub_report = pc.check_paper(tex)
                self.assertEqual(stale_sub_report["status"], "failed")
                stale_run_report = pc.run_paper_check(tex)
                self.assertEqual(stale_run_report["status"], "FAIL")
                self.assertTrue(any("重新编译" in e for e in stale_run_report["errors"]))

                # Restore sub-chapter, touch only referenced figure.
                os.utime(sub, (base - 20, base - 20))
                os.utime(fig, (base + 40, base + 40))
                stale_fig_report = pc.check_paper(tex)
                self.assertEqual(stale_fig_report["status"], "failed")


class TestSidecarManifestHardening(unittest.TestCase):
    def test_verify_fast_path_skips_table_parsing_and_hashes_parallel(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            (project / "outputs" / "tables").mkdir(parents=True)
            (project / "src").mkdir(parents=True)
            for idx in range(6):
                (project / "outputs" / "tables" / f"t{idx}.csv").write_text(
                    f"a,b\n{idx},{idx * 2}\n", encoding="utf-8"
                )
            (project / "outputs" / "summary.json").write_text(
                json.dumps({"ok": True}), encoding="utf-8"
            )
            (project / "src" / "run.py").write_text("print(1)\n", encoding="utf-8")

            res = sidecar_manifest.collect_sidecar_manifest(project)
            self.assertEqual(res["status"], "COLLECTED")
            self.assertEqual(res["data_quality_warnings"], [])

            with (
                mock.patch.object(
                    sidecar_manifest,
                    "_summarize_delimited_table",
                    side_effect=AssertionError("verify=True must not parse CSV tables"),
                ),
                mock.patch.object(
                    sidecar_manifest,
                    "_summarize_json_table",
                    side_effect=AssertionError("verify=True must not parse JSON tables"),
                ),
            ):
                verified = sidecar_manifest.collect_sidecar_manifest(project, verify=True)
                self.assertTrue(verified["verified"])
                self.assertEqual(verified["status"], "PASS")

    def test_detects_non_finite_ragged_rows_and_latin1_fallback_schema_valid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "dirty_proj"
            (project / "outputs" / "tables").mkdir(parents=True)
            dirty_csv = project / "outputs" / "tables" / "dirty.csv"
            dirty_csv.write_text(
                "model,rmse,mae\n"
                "base,10.0,NaN\n"
                "diverged,inf,3.2\n"
                "ragged,1,234.5,extra_col\n",
                encoding="utf-8",
            )
            latin1_csv = project / "outputs" / "tables" / "latin1.csv"
            # Bytes invalid in both UTF-8 and GB18030 -> triggers latin-1 fallback.
            latin1_csv.write_bytes(b"col,\xff\xfe\n1,2\n")

            res = sidecar_manifest.collect_sidecar_manifest(project)
            self.assertEqual(res["status"], "COLLECTED")
            self.assertGreaterEqual(len(res["data_quality_warnings"]), 3)

            manifest_path = project / "outputs" / "results-manifest.json"
            manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
            tables = {item["path"]: item for item in manifest["sidecar_artifacts"]["tables"]}

            dirty_rec = tables["outputs/tables/dirty.csv"]
            self.assertEqual(dirty_rec["non_finite_count"], 2)
            self.assertEqual(dirty_rec["non_finite_columns"], ["mae", "rmse"])
            self.assertEqual(dirty_rec["ragged_row_count"], 1)
            self.assertFalse(dirty_rec["encoding_fallback"])
            self.assertEqual(len(dirty_rec["data_quality_warnings"]), 2)

            l1_rec = tables["outputs/tables/latin1.csv"]
            self.assertEqual(l1_rec["encoding"], "latin-1")
            self.assertTrue(l1_rec["encoding_fallback"])
            self.assertTrue(any("latin-1" in w for w in l1_rec["data_quality_warnings"]))

            try:
                import jsonschema
            except ImportError:
                return
            schema_path = Path(__file__).resolve().parents[1] / "schemas" / "result-manifest.schema.json"
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
            jsonschema.validate(manifest, schema)

    def test_sidecar_verify_rejects_path_traversal_and_absolute_manifest_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "proj"
            (project / "outputs").mkdir(parents=True)
            outside = root / "secret.csv"
            outside.write_text("k,v\n1,2\n", encoding="utf-8")
            outside_sha = hashlib.sha256(outside.read_bytes()).hexdigest()

            manifest = {
                "manifest_version": 1,
                "project": {"name": "proj", "updated_at": "2026-01-01T00:00:00+00:00"},
                "questions": {},
                "change_log": [],
                "sidecar_artifacts": {
                    "mode": "custom_sidecar",
                    "collected_at": "2026-01-01T00:00:00+00:00",
                    "tables": [],
                    "figures": [],
                    "scripts": [],
                    "freeze_sha256": {
                        "../secret.csv": outside_sha,
                        str(outside.resolve()): outside_sha,
                    },
                },
            }
            (project / "outputs" / "results-manifest.json").write_text(
                json.dumps(manifest), encoding="utf-8"
            )
            res = sidecar_manifest.collect_sidecar_manifest(project, verify=True)
            self.assertFalse(res["verified"])
            self.assertEqual(res["status"], "DRIFT")
            self.assertIn("../secret.csv", res["missing"])
            self.assertIn(str(outside.resolve()), res["missing"])

    def test_sidecar_default_root_escaping_project_is_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project = root / "proj"
            project.mkdir()
            outside_dir = root / "outside_src"
            outside_dir.mkdir()
            (outside_dir / "leak.py").write_text("SECRET = 1\n", encoding="utf-8")

            link_src = project / "src"
            try:
                link_src.symlink_to(outside_dir, target_is_directory=True)
            except OSError:
                # Non-elevated Windows fallback: simulate default root resolving outside project.
                link_src.mkdir()
                (link_src / "dummy.py").write_text("x = 1\n", encoding="utf-8")
                orig_resolve = Path.resolve

                def _fake_resolve(self_p: Path, strict: bool = False) -> Path:
                    if self_p == link_src:
                        return orig_resolve(outside_dir, strict=strict)
                    return orig_resolve(self_p, strict=strict)

                with mock.patch.object(Path, "resolve", _fake_resolve):
                    found = sidecar_manifest._scan_files(
                        project,
                        [link_src],
                        sidecar_manifest.SCRIPT_EXTENSIONS,
                        allow_outside_project=False,
                    )
                self.assertEqual(found, [])
                return

            res = sidecar_manifest.collect_sidecar_manifest(project)
            self.assertEqual(res["script_count"], 0)
            self.assertEqual(res["freeze_sha256"], {})


class TestDeliveryPackAndStreamingIOHardening(unittest.TestCase):
    def _build_project(self, root: Path) -> tuple[Path, Path, Path, Path, Path, Path]:
        project = root / "proj"
        for rel in ("src", "outputs/tables", "figures", "paper/sections"):
            (project / rel).mkdir(parents=True, exist_ok=True)
        (project / "src" / "solve.py").write_text("print('ok')\n", encoding="utf-8")
        csv_path = project / "outputs" / "tables" / "metrics.csv"
        csv_path.write_text("model,rmse\nbase,5.0\nours,2.1\n", encoding="utf-8")
        fig_path = project / "figures" / "fig1.png"
        fig_path.write_bytes(b"\x89PNG\r\n\x1a\nfigbytes")
        sub_tex = project / "paper" / "sections" / "q2.tex"
        sub_tex.write_text(r"Model Q2 \includegraphics{../figures/fig1.png}", encoding="utf-8")
        main_tex = project / "paper" / "Bapmcm260000.tex"
        main_tex.write_text(
            r"\documentclass{article}\begin{document}\input{sections/q2}\end{document}",
            encoding="utf-8",
        )
        pdf_path = project / "paper" / "Bapmcm260000.pdf"
        _write_fake_pdf(pdf_path, pages=3)
        now = pdf_path.stat().st_mtime
        for p in (main_tex, sub_tex, fig_path):
            os.utime(p, (now - 30, now - 30))
        os.utime(pdf_path, (now, now))
        return project, csv_path, fig_path, main_tex, sub_tex, pdf_path

    def test_delivery_catches_stale_nested_tex_and_figure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, _, fig_path, main_tex, sub_tex, pdf_path = self._build_project(root)
            now = pdf_path.stat().st_mtime

            os.utime(sub_tex, (now + 20, now + 20))
            res_sub = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_sub", strict=True,
            )
            self.assertEqual(res_sub["status"], "FAIL")
            self.assertEqual(res_sub["findings"][0]["code"], "STALE_PDF_OLDER_THAN_TEX")
            self.assertIn("q2.tex", res_sub["findings"][0]["message"])

            os.utime(sub_tex, (now - 30, now - 30))
            os.utime(fig_path, (now + 25, now + 25))
            res_fig = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_fig", strict=True,
            )
            self.assertEqual(res_fig["status"], "FAIL")
            self.assertEqual(res_fig["findings"][0]["code"], "STALE_PDF_OLDER_THAN_TEX")
            self.assertIn("fig1.png", res_fig["findings"][0]["message"])

    def test_delivery_blocks_toctou_mid_pack_mutation_and_single_pass_hashes_match_zip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, csv_path, _, main_tex, _, pdf_path = self._build_project(root)
            sidecar_manifest.collect_sidecar_manifest(project)

            # 1. Clean strict pack: freeze_sha256 matches exact bytes stored inside ZIP.
            out_ok = root / "out_ok"
            res_ok = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=out_ok, strict=True,
            )
            self.assertEqual(res_ok["status"], "PASS")
            zip_path = out_ok / "Bapmcm260000fj.zip"
            with zipfile.ZipFile(zip_path, "r") as zf:
                for arc, recorded_hash in res_ok["freeze_sha256"].items():
                    self.assertEqual(hashlib.sha256(zf.read(arc)).hexdigest(), recorded_hash)

            # 2. Simulate TOCTOU mutation right after _verify_strict_sidecar passes.
            orig_zip_fn = delivery_pack._zip_and_hash_entries

            def _mutating_zip(dest_zip: Path, entries: list[tuple[Path, str]]) -> dict[str, str]:
                csv_path.write_text("model,rmse\nbase,5.0\nours,0.01\n", encoding="utf-8")
                return orig_zip_fn(dest_zip, entries)

            out_race = root / "out_race"
            with mock.patch.object(delivery_pack, "_zip_and_hash_entries", side_effect=_mutating_zip):
                res_race = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, output_dir=out_race, strict=True,
                )
            self.assertEqual(res_race["status"], "FAIL")
            self.assertIn("SIDECAR_TOCTOU_DRIFT", [f["code"] for f in res_race["findings"]])
            self.assertFalse(out_race.exists())

            # Restore clean csv and test TOCTOU mid-pack DELETED file & ADDED file.
            csv_path.write_text("model,rmse\nbase,5.0\nours,2.1\n", encoding="utf-8")
            orig_collect = delivery_pack._collect_support_files

            def _dropping_collect(proj: Path, nested: Path | None, ptex: Path | None):
                entries, excl = orig_collect(proj, nested, ptex)
                return [(p, arc) for p, arc in entries if arc != "outputs/tables/metrics.csv"], excl

            out_del = root / "out_toctou_del"
            with mock.patch.object(delivery_pack, "_collect_support_files", side_effect=_dropping_collect):
                res_del = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, output_dir=out_del, strict=True,
                )
            self.assertEqual(res_del["status"], "FAIL")
            self.assertIn("SIDECAR_TOCTOU_MISSING", [f["code"] for f in res_del["findings"]])
            self.assertFalse(out_del.exists())

            sneaky = project / "src" / "sneaky.py"

            def _adding_collect(proj: Path, nested: Path | None, ptex: Path | None):
                sneaky.write_text("x = 999\n", encoding="utf-8")
                return orig_collect(proj, nested, ptex)

            out_add = root / "out_toctou_add"
            with mock.patch.object(delivery_pack, "_collect_support_files", side_effect=_adding_collect):
                res_add = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, output_dir=out_add, strict=True,
                )
            self.assertEqual(res_add["status"], "FAIL")
            self.assertIn("SIDECAR_TOCTOU_ADDED", [f["code"] for f in res_add["findings"]])
            self.assertFalse(out_add.exists())
            sneaky.unlink(missing_ok=True)

    def test_delivery_allows_src_config_json_preserves_existing_zip_and_checks_empty_sidecar(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, csv_path, _, main_tex, _, pdf_path = self._build_project(root)
            # Non-script JSON inside src/ is NOT frozen by sidecar, must NOT trigger false TOCTOU_ADDED.
            (project / "src" / "config.json").write_text('{"seed": 42}\n', encoding="utf-8")
            # Unreferenced sibling AI declaration tex newer than main PDF must NOT falsely trigger STALE_PDF.
            ai_tex = project / "paper" / "Bapmcm260000ai.tex"
            ai_tex.write_text("\\documentclass{article}\\begin{document}AI\\end{document}\n", encoding="utf-8")
            os.utime(ai_tex, (pdf_path.stat().st_mtime + 60, pdf_path.stat().st_mtime + 60))

            sidecar_manifest.collect_sidecar_manifest(project)
            out_dir = root / "out_valid"
            res_ok = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=out_dir, strict=True,
            )
            self.assertEqual(res_ok["status"], "PASS", res_ok["findings"])
            zip_path = out_dir / "Bapmcm260000fj.zip"
            old_zip_bytes = zip_path.read_bytes()

            # Overwrite with TOCTOU drift must fail AND preserve the existing valid ZIP untouched.
            orig_zip_fn = delivery_pack._zip_and_hash_entries

            def _mutating_zip(dest_zip: Path, entries: list[tuple[Path, str]]) -> dict[str, str]:
                csv_path.write_text("model,rmse\nbase,5.0\nours,99.9\n", encoding="utf-8")
                return orig_zip_fn(dest_zip, entries)

            with mock.patch.object(delivery_pack, "_zip_and_hash_entries", side_effect=_mutating_zip):
                res_fail = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, output_dir=out_dir, strict=True, overwrite=True,
                )
            self.assertEqual(res_fail["status"], "FAIL")
            self.assertTrue(zip_path.is_file())
            self.assertEqual(zip_path.read_bytes(), old_zip_bytes)

            # Empty verified sidecar ({}) must still catch a mid-pack added src/new.py.
            empty_proj = root / "empty_proj"
            (empty_proj / "paper").mkdir(parents=True)
            (empty_proj / "src").mkdir(parents=True)
            e_tex = empty_proj / "paper" / "Bapmcm260000.tex"
            e_tex.write_text("\\documentclass{article}\\begin{document}x\\end{document}\n", encoding="utf-8")
            e_pdf = empty_proj / "paper" / "Bapmcm260000.pdf"
            _write_fake_pdf(e_pdf, pages=1)
            os.utime(e_tex, (e_pdf.stat().st_mtime - 20, e_pdf.stat().st_mtime - 20))
            sidecar_manifest.collect_sidecar_manifest(empty_proj)

            orig_collect = delivery_pack._collect_support_files

            def _inject_first_script(proj: Path, nested: Path | None, ptex: Path | None):
                (empty_proj / "src" / "first_added.py").write_text("x = 1\n", encoding="utf-8")
                return orig_collect(proj, nested, ptex)

            with mock.patch.object(delivery_pack, "_collect_support_files", side_effect=_inject_first_script):
                res_empty_race = delivery_pack.build_delivery_pack(
                    empty_proj, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=e_pdf, paper_tex=e_tex, output_dir=root / "out_empty_race", strict=True,
                )
            self.assertEqual(res_empty_race["status"], "FAIL")
            self.assertIn("SIDECAR_TOCTOU_ADDED", [f["code"] for f in res_empty_race["findings"]])

    def test_delivery_excludes_escaping_and_raw_data_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, _, _, main_tex, _, pdf_path = self._build_project(root)
            outside = root / "outside_secret.py"
            outside.write_text("SECRET = 1\n", encoding="utf-8")
            (project / "data" / "raw").mkdir(parents=True)
            raw_secret = project / "data" / "raw" / "private.csv"
            raw_secret.write_text("x\n999\n", encoding="utf-8")

            link_out = project / "src" / "escape.py"
            link_raw = project / "src" / "leak_raw.csv"
            try:
                link_out.symlink_to(outside)
                link_raw.symlink_to(raw_secret)
            except OSError:
                # Non-elevated Windows host: verify path-escape guard via Path.resolve monkeypatch.
                link_out.write_text("# placeholder\n", encoding="utf-8")
                link_raw.write_text("# placeholder\n", encoding="utf-8")
                orig_resolve = Path.resolve

                def _fake_resolve(self_path: Path, strict: bool = False) -> Path:
                    if self_path.name == "escape.py":
                        return orig_resolve(outside, strict=strict)
                    if self_path.name == "leak_raw.csv":
                        return orig_resolve(raw_secret, strict=strict)
                    return orig_resolve(self_path, strict=strict)

                with mock.patch.object(Path, "resolve", _fake_resolve):
                    entries, excluded = delivery_pack._collect_support_files(
                        project.resolve(), None, main_tex.resolve()
                    )
                arcs = [arc for _, arc in entries]
                self.assertNotIn("src/escape.py", arcs)
                self.assertNotIn("src/leak_raw.csv", arcs)
                self.assertTrue(any("escape.py" in item for item in excluded))
                self.assertTrue(any("leak_raw.csv" in item for item in excluded))
                return

            out_dir = root / "out_sym"
            res = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=out_dir,
            )
            self.assertEqual(res["status"], "PASS")
            self.assertNotIn("src/escape.py", res["zip_contents"])
            self.assertNotIn("src/leak_raw.csv", res["zip_contents"])

    def test_delivery_strict_surfaces_sidecar_table_quality_warning(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, csv_path, _, main_tex, _, pdf_path = self._build_project(root)
            csv_path.write_text("model,rmse\nbase,5.0\nours,NaN\n", encoding="utf-8")
            sidecar_manifest.collect_sidecar_manifest(project)

            res = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_nan", strict=True,
            )
            self.assertEqual(res["status"], "WARN")
            self.assertIn("SIDECAR_TABLE_QUALITY_WARNING", [f["code"] for f in res["findings"]])

    def test_core_io_evidence_ref_and_copy_snapshot_stream_without_read_bytes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "large.bin"
            dst = root / "copied" / "large.bin"
            payload = (b"QIMEN_STREAM_BLOCK_" * 4096)
            src.write_bytes(payload)
            expected_sha = hashlib.sha256(payload).hexdigest()

            with mock.patch.object(
                Path, "read_bytes", side_effect=AssertionError("must stream in chunks")
            ):
                ref = core_io.evidence_ref(src, root, "ev-1")
                snap = core_io.copy_snapshot(src, dst, chunk_size=4096)

            self.assertEqual(ref["sha256"], expected_sha)
            self.assertEqual(ref["size_bytes"], len(payload))
            self.assertEqual(snap["sha256"], expected_sha)
            self.assertEqual(snap["size"], len(payload))
            self.assertEqual(dst.read_bytes(), payload)

            # chunk_size <= 0 must raise ValueError without clobbering existing destination.
            with self.assertRaises(ValueError):
                core_io.copy_snapshot(src, dst, chunk_size=0)
            self.assertEqual(dst.read_bytes(), payload)

            # Missing source must raise FileNotFoundError and leave zero temp files behind.
            missing_dst = root / "copied" / "never_created.bin"
            with self.assertRaises(FileNotFoundError):
                core_io.copy_snapshot(root / "does_not_exist.bin", missing_dst)
            self.assertFalse(missing_dst.exists())
            self.assertEqual([p.name for p in missing_dst.parent.glob("*.tmp")], [])


class TestPerformanceParityHardening(unittest.TestCase):
    def test_visual_audit_border_ink_exactness_and_multi_worker_parity(self) -> None:
        try:
            import pymupdf
            from PIL import Image, ImageDraw
        except ImportError:
            self.skipTest("PyMuPDF/Pillow not installed")
        from cumcm_lab import paper_visual_audit as pva

        img = Image.new("L", (400, 560), 255)
        draw = ImageDraw.Draw(img)
        draw.rectangle([0, 0, 15, 220], fill=30)
        draw.rectangle([388, 100, 399, 559], fill=120)
        draw.rectangle([50, 548, 350, 559], fill=200)

        # Verify against reference pixel-by-pixel scan (exact disjoint border + per-side counts).
        w, h = img.size
        bx = min(max(1, int(round(4.0 * w / 210.0))), max(1, w // 2))
        by = min(max(1, int(round(4.0 * h / 297.0))), max(1, h // 2))
        px = img.load()
        ref_top = sum(1 for y in range(by) for x in range(w) if px[x, y] < pva.INK_GRAY_THRESHOLD)
        ref_bot = sum(1 for y in range(h - by, h) for x in range(w) if px[x, y] < pva.INK_GRAY_THRESHOLD)
        ref_left = sum(1 for y in range(h) for x in range(bx) if px[x, y] < pva.INK_GRAY_THRESHOLD)
        ref_right = sum(1 for y in range(h) for x in range(w - bx, w) if px[x, y] < pva.INK_GRAY_THRESHOLD)
        ref_total = sum(
            1
            for y in range(h)
            for x in range(w)
            if (y < by or y >= h - by or x < bx or x >= w - bx) and px[x, y] < pva.INK_GRAY_THRESHOLD
        )

        ratio, total_dark, sides = pva._measure_border_ink(img, width_mm=210.0, height_mm=297.0, band_mm=4.0)
        self.assertEqual(total_dark, ref_total)
        self.assertEqual(sides["top"][1], ref_top)
        self.assertEqual(sides["bottom"][1], ref_bot)
        self.assertEqual(sides["left"][1], ref_left)
        self.assertEqual(sides["right"][1], ref_right)
        self.assertGreater(ratio, 0.0)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = root / "multi.pdf"
            with pymupdf.open() as doc:
                for idx in range(1, 5):
                    page = doc.new_page(width=595, height=842)
                    page.insert_text((72, 100), f"Page {idx} parity test.", fontsize=12)
                doc.save(pdf_path)

            r1 = pva.render_pdf_pages(pdf_path, root / "out1", dpi=96, workers=1)
            r2 = pva.render_pdf_pages(pdf_path, root / "out2", dpi=96, workers=2)
            strip_path = lambda rows: [{k: v for k, v in row.items() if k != "png_path"} for row in rows]
            self.assertEqual(strip_path(r1), strip_path(r2))

    def test_optimization_sensitivity_parallel_matches_sequential(self) -> None:
        from cumcm_lab.optimization import sensitivity as opt_sens
        from cumcm_lab.optimization.constraints import LinearConstraint
        from cumcm_lab.optimization.expressions import LinearExpression
        from cumcm_lab.optimization.objectives import LinearObjective
        from cumcm_lab.optimization.problem import OptimizationProblem
        from cumcm_lab.optimization.types import ConstraintSense, ObjectiveSense
        from cumcm_lab.optimization.variables import DecisionVariable

        problem = OptimizationProblem(
            name="lp_parity",
            question_id="Q1",
            task_type="linear_programming",
            variables=[
                DecisionVariable(name="x", lower_bound=0.0, upper_bound=100.0),
                DecisionVariable(name="y", lower_bound=0.0, upper_bound=100.0),
            ],
            objectives=[
                LinearObjective(
                    name="profit",
                    sense=ObjectiveSense.MAXIMIZE,
                    expression=LinearExpression(coefficients={"x": 3.0, "y": 5.0}),
                ),
            ],
            constraints=[
                LinearConstraint(
                    name="cap",
                    expression=LinearExpression(coefficients={"x": 1.0, "y": 2.0}),
                    sense=ConstraintSense.LESS_EQUAL,
                    rhs=10.0,
                ),
            ],
        )
        cfg = {"solver": "scipy"}
        seq = opt_sens.run_sensitivity(
            problem,
            cfg,
            rhs_perturbations={"cap": [6.0, 8.0, 10.0, 12.0]},
            objective_perturbations={"profit::x": [2.0, 3.0, 4.0]},
            max_workers=1,
        )
        par = opt_sens.run_sensitivity(
            problem,
            cfg,
            rhs_perturbations={"cap": [6.0, 8.0, 10.0, 12.0]},
            objective_perturbations={"profit::x": [2.0, 3.0, 4.0]},
            max_workers=4,
        )
        clean = lambda rows: [{k: v for k, v in row.items() if k != "runtime_seconds"} for row in rows]
        self.assertEqual(clean(seq), clean(par))
        self.assertEqual(len(seq), 7)

    def test_figures_audit_streams_png_metadata_and_parallelizes_batch(self) -> None:
        import struct
        import zlib
        from cumcm_lab.figures import audit as fig_audit

        def _chunk(ctype: bytes, data: bytes) -> bytes:
            crc = zlib.crc32(ctype + data) & 0xFFFFFFFF
            return struct.pack(">I", len(data)) + ctype + data + struct.pack(">I", crc)

        def _make_png(path: Path, *, w: int = 32, h: int = 32, dpi: int = 300) -> None:
            ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
            ppu = round(dpi / 0.0254)
            phys = struct.pack(">IIB", ppu, ppu, 1)
            row_a = b"\x10\x20\x30" * (w // 2) + b"\xff\xff\xff" * (w - w // 2)
            row_b = b"\xff\xff\xff" * w
            raw = b"".join(b"\x00" + (row_a if y < h // 2 else row_b) for y in range(h))
            idat = zlib.compress(raw)
            itxt = b"Comment\x00\x00\x00\x00\x00English Caption"
            path.write_bytes(
                b"\x89PNG\r\n\x1a\n"
                + _chunk(b"IHDR", ihdr)
                + _chunk(b"pHYs", phys)
                + _chunk(b"IDAT", idat)
                + _chunk(b"iTXt", itxt)
                + _chunk(b"IEND", b"")
            )

        with tempfile.TemporaryDirectory() as tmp:
            fig_dir = Path(tmp) / "figs"
            fig_dir.mkdir()
            for idx in range(6):
                _make_png(fig_dir / f"fig_{idx}.png", w=40, h=40, dpi=300)

            with mock.patch.object(Path, "read_bytes", side_effect=AssertionError("must stream PNG chunks")):
                meta = fig_audit._parse_png_metadata(fig_dir / "fig_0.png")
            self.assertTrue(meta["valid"])
            self.assertEqual((meta["width"], meta["height"]), (40, 40))
            self.assertAlmostEqual(meta["dpi"][0], 300.0, delta=1.0)
            self.assertTrue(any("English Caption" in t for t in meta["texts"]))

            rep = fig_audit.audit_figures_dir(fig_dir, min_dpi=300, english_only=True)
            self.assertEqual(rep["status"], "PASS")
            self.assertEqual(rep["figure_count"], 6)
            self.assertEqual([f["path"] for f in rep["figures"]], [f"fig_{i}.png" for i in range(6)])

    def test_delivery_pack_skips_external_symlinks_without_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = root / "outside"
            outside.mkdir()
            ext_pdf = outside / "secret.pdf"
            ext_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
            ext_data = outside / "big_dataset.csv"
            ext_data.write_text("x\n1\n", encoding="utf-8")
            ext_tex = outside / "shared.cls"
            ext_tex.write_text("% external cls\n", encoding="utf-8")

            proj = root / "proj"
            (proj / "paper").mkdir(parents=True)
            (proj / "data").mkdir(parents=True)
            (proj / "src").mkdir(parents=True)
            (proj / "src" / "main.py").write_text("print('ok')\n", encoding="utf-8")
            local_pdf = proj / "paper" / "main.pdf"
            local_pdf.write_bytes(b"%PDF-1.4\n/Type /Page\n%%EOF\n")

            try:
                os.symlink(ext_pdf, proj / "paper" / "ext.pdf")
                os.symlink(ext_data, proj / "data" / "ext.csv")
                os.symlink(ext_tex, proj / "ext.cls")
            except (OSError, NotImplementedError):
                self.skipTest("Symlinks require elevated privilege on this host")

            found_pdf = delivery_pack._discover_paper_pdf(proj.resolve(), None)
            self.assertEqual(found_pdf, local_pdf.resolve())

            entries, excluded = delivery_pack._collect_support_files(proj.resolve(), None, None)
            arcnames = [arc for _, arc in entries]
            self.assertIn("src/main.py", arcnames)
            self.assertNotIn("ext.cls", arcnames)
            self.assertTrue(any("ext.cls" in item for item in excluded))
            self.assertTrue(any("ext.csv" in item for item in excluded))

    def test_delivery_pack_rejects_out_of_project_resolved_paths_portable(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            outside = (root / "outside").resolve()
            outside.mkdir()
            ext_pdf = outside / "secret.pdf"
            ext_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
            ext_cls = outside / "shared.cls"
            ext_cls.write_text("% external\n", encoding="utf-8")
            ext_csv = outside / "raw.csv"
            ext_csv.write_text("a\n1\n", encoding="utf-8")

            proj = (root / "proj").resolve()
            (proj / "paper").mkdir(parents=True)
            (proj / "data").mkdir(parents=True)
            (proj / "src").mkdir(parents=True)
            (proj / "src" / "ok.py").write_text("x = 1\n", encoding="utf-8")
            local_pdf = proj / "paper" / "main.pdf"
            local_pdf.write_bytes(b"%PDF-1.4\n/Type /Page\n%%EOF\n")
            fake_ext_pdf = proj / "paper" / "linked.pdf"
            fake_ext_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
            fake_ext_data = proj / "data" / "linked.csv"
            fake_ext_data.write_text("a\n1\n", encoding="utf-8")
            fake_ext_cls = proj / "linked.cls"
            fake_ext_cls.write_text("% linked\n", encoding="utf-8")

            orig_resolve = Path.resolve
            redirect = {
                str(fake_ext_pdf): ext_pdf,
                str(fake_ext_data): ext_csv,
                str(fake_ext_cls): ext_cls,
            }

            def _fake_resolve(self_path: Path, strict: bool = False) -> Path:
                key = str(self_path)
                if key in redirect:
                    return redirect[key]
                return orig_resolve(self_path, strict=strict)

            with mock.patch.object(Path, "resolve", _fake_resolve):
                found = delivery_pack._discover_paper_pdf(proj, None)
                self.assertEqual(found, local_pdf)
                entries, excluded = delivery_pack._collect_support_files(proj, None, None)

            arcnames = [arc for _, arc in entries]
            self.assertIn("src/ok.py", arcnames)
            self.assertNotIn("linked.cls", arcnames)
            self.assertIn("linked.cls", excluded)
            self.assertIn("data/linked.csv", excluded)

    def test_license_matches_canonical_apache_2_clauses(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        text = (repo_root / "LICENSE").read_text(encoding="utf-8")
        self.assertNotIn("patent, patent trademark", text)
        self.assertIn("all copyright, patent, trademark, and", text)
        self.assertIn("determining the", text)
        self.assertIn("appropriateness of using or redistributing the Work", text)
        self.assertIn("arising as a", text)
        self.assertIn("result of this License", text)
        self.assertIn("defend, and hold each Contributor harmless", text)


if __name__ == "__main__":
    unittest.main()
