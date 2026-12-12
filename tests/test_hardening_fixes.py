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

    def test_read_tex_and_collect_deps_ignore_verb_and_verbatim_environments(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "sections").mkdir()
            (root / "sections" / "real.tex").write_text("Real section body", encoding="utf-8")
            main_tex = root / "main.tex"
            main_tex.write_text(
                "\\begin{document}\n"
                "Inline \\verb|\\input{missing_verb}| and \\verb*+\\include{missing_star}+.\n"
                "\\begin{verbatim}\n"
                "\\input{missing_verbatim}\n"
                "\\includegraphics{missing_fig}\n"
                "\\end{verbatim}\n"
                "\\begin{lstlisting}\n"
                "\\input{missing_lst}\n"
                "\\end{lstlisting}\n"
                "\\begin{minted}{tex}\n"
                "\\input{missing_minted}\n"
                "\\end{minted}\n"
                "\\input{sections/real}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            expanded = pc.read_tex(main_tex)
            self.assertIn(r"\verb|\input{missing_verb}|", expanded)
            self.assertIn(r"\verb*+\include{missing_star}+", expanded)
            self.assertIn(r"\input{missing_verbatim}", expanded)
            self.assertIn(r"\input{missing_lst}", expanded)
            self.assertIn(r"\input{missing_minted}", expanded)
            self.assertIn("Real section body", expanded)

            deps = pc.collect_tex_dependencies(main_tex)
            self.assertIn(main_tex.resolve(), deps)
            self.assertIn((root / "sections" / "real.tex").resolve(), deps)

    def test_unbraced_input_resolved_by_read_tex_and_collect_dependencies(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "model.tex").write_text("Unbraced model content", encoding="utf-8")
            main_tex = root / "main.tex"
            main_tex.write_text(
                "\\begin{document}\n\\input model\n\\end{document}\n",
                encoding="utf-8",
            )
            expanded = pc.read_tex(main_tex)
            self.assertIn("Unbraced model content", expanded)
            deps = pc.collect_tex_dependencies(main_tex)
            self.assertIn((root / "model.tex").resolve(), deps)

    def test_collect_tex_deps_fls_pwd_relative_and_local_cls_require_package_recursion(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            paper_dir = root / "paper"
            aux_dir = root / "build_aux"
            (paper_dir).mkdir(parents=True)
            (aux_dir / "generated").mkdir(parents=True)

            fls_frag = aux_dir / "generated" / "table_frag.tex"
            fls_frag.write_text("x & y \\\\\n", encoding="utf-8")

            (paper_dir / "subhelpers.sty").write_text("\\ProvidesPackage{subhelpers}\n", encoding="utf-8")
            (paper_dir / "localmodel.sty").write_text(
                "\\ProvidesPackage{localmodel}\n\\RequirePackage{subhelpers}\n",
                encoding="utf-8",
            )
            (paper_dir / "basecls.cls").write_text("\\ProvidesClass{basecls}\n", encoding="utf-8")
            (paper_dir / "contest.cls").write_text(
                "\\ProvidesClass{contest}\n\\LoadClass{basecls}\n\\RequirePackage[utf8]{localmodel}\n",
                encoding="utf-8",
            )
            main_tex = paper_dir / "main.tex"
            main_tex.write_text(
                "\\documentclass{contest}\n\\begin{document}\nHi\n\\end{document}\n",
                encoding="utf-8",
            )
            (paper_dir / "main.fls").write_text(
                f"PWD {aux_dir.resolve()}\nINPUT generated/table_frag.tex\n",
                encoding="utf-8",
            )

            deps = pc.collect_tex_dependencies(main_tex)
            self.assertIn(fls_frag.resolve(), deps)
            self.assertIn((paper_dir / "contest.cls").resolve(), deps)
            self.assertIn((paper_dir / "basecls.cls").resolve(), deps)
            self.assertIn((paper_dir / "localmodel.sty").resolve(), deps)
            self.assertIn((paper_dir / "subhelpers.sty").resolve(), deps)

    def test_run_paper_check_flags_stale_pdf_when_log_is_absent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            tex = root / "main.tex"
            tex.write_text(
                "\\newcommand{\\teamnumber}{MC1234}\n"
                "\\begin{document}\n"
                "Body\\cite{a}\n"
                "\\begin{thebibliography}{9}\\bibitem{a}Ref\\end{thebibliography}\n"
                "\\end{document}\n",
                encoding="utf-8",
            )
            pdf_path = tex.with_suffix(".pdf")
            _write_fake_pdf(pdf_path, pages=1)
            base = pdf_path.stat().st_mtime
            os.utime(pdf_path, (base - 60, base - 60))
            os.utime(tex, (base, base))
            self.assertFalse(tex.with_suffix(".log").exists())

            with (
                mock.patch.object(
                    pc.subprocess,
                    "run",
                    return_value=SimpleNamespace(returncode=0, stdout="", stderr=""),
                ),
                mock.patch.object(pc, "check_pdf", return_value=([], 1)),
            ):
                report = pc.run_paper_check(tex)
            self.assertEqual(report["status"], "FAIL")
            self.assertTrue(any("重新编译" in err for err in report["errors"]), report)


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

    def test_summarize_json_table_detects_non_finite_literals(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            (project / "outputs" / "tables").mkdir(parents=True)
            json_path = project / "outputs" / "tables" / "metrics.json"
            json_path.write_text('{"loss": [1.0, NaN, Infinity, -Infinity]}', encoding="utf-8")

            summary = sidecar_manifest._summarize_json_table(json_path)
            self.assertEqual(summary["json_type"], "dict")
            self.assertEqual(summary["non_finite_count"], 3)
            self.assertTrue(
                any("non-finite" in w.lower() for w in summary.get("data_quality_warnings", []))
            )

            collected = sidecar_manifest.collect_sidecar_manifest(project)
            self.assertTrue(
                any(
                    "metrics.json" in w.get("path", "")
                    and "non-finite" in w.get("message", "").lower()
                    for w in collected["data_quality_warnings"]
                )
            )

    def test_describe_table_computes_hash_size_and_summary_from_single_read(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "proj"
            (project / "outputs" / "tables").mkdir(parents=True)
            csv_path = project / "outputs" / "tables" / "snap.csv"
            csv_bytes = b"a,b\n1,2\n3,4\n"
            csv_path.write_bytes(csv_bytes)
            json_path = project / "outputs" / "tables" / "snap.json"
            json_bytes = b'{"x": [1, 2]}'
            json_path.write_bytes(json_bytes)

            orig_open = Path.open
            open_counts = {csv_path: 0, json_path: 0}

            def _counting_open(self_p: Path, mode: str = "r", *args, **kwargs):
                if self_p in open_counts:
                    open_counts[self_p] += 1
                    if open_counts[self_p] > 1:
                        raise AssertionError(f"Expected single read snapshot for {self_p}")
                return orig_open(self_p, mode, *args, **kwargs)

            with mock.patch.object(Path, "open", _counting_open):
                csv_rec = sidecar_manifest._describe_table(project, csv_path)
                json_rec = sidecar_manifest._describe_table(project, json_path)

            self.assertEqual(open_counts[csv_path], 1)
            self.assertEqual(csv_rec["size_bytes"], len(csv_bytes))
            self.assertEqual(csv_rec["sha256"], hashlib.sha256(csv_bytes).hexdigest())
            self.assertEqual(csv_rec["row_count"], 2)

            self.assertEqual(open_counts[json_path], 1)
            self.assertEqual(json_rec["size_bytes"], len(json_bytes))
            self.assertEqual(json_rec["sha256"], hashlib.sha256(json_bytes).hexdigest())
            self.assertEqual(json_rec["json_type"], "dict")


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

            # Reject an empty sidecar before collecting any files for the ZIP.
            empty_proj = root / "empty_proj"
            (empty_proj / "paper").mkdir(parents=True)
            (empty_proj / "src").mkdir(parents=True)
            e_tex = empty_proj / "paper" / "Bapmcm260000.tex"
            e_tex.write_text("\\documentclass{article}\\begin{document}x\\end{document}\n", encoding="utf-8")
            e_pdf = empty_proj / "paper" / "Bapmcm260000.pdf"
            _write_fake_pdf(e_pdf, pages=1)
            os.utime(e_tex, (e_pdf.stat().st_mtime - 20, e_pdf.stat().st_mtime - 20))
            sidecar_manifest.collect_sidecar_manifest(empty_proj)
            empty = delivery_pack.build_delivery_pack(empty_proj, paper_pdf=e_pdf, strict=True)
            self.assertEqual(empty["status"], "FAIL")
            self.assertIn("EMPTY_SIDECAR_MANIFEST", [f["code"] for f in empty["findings"]])
            self.assertFalse((empty_proj / "outputs/delivery").exists())

            # A valid table-only freeze must still catch the first script added mid-pack.
            tables = empty_proj / "outputs/tables"
            tables.mkdir()
            (tables / "scores.csv").write_text("score\n1\n", encoding="utf-8")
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

    def test_delivery_strict_catches_outputs_figures_csv_toctou_and_allows_summary_json(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, _, _, main_tex, _, pdf_path = self._build_project(root)
            (project / "outputs" / "summary.json").write_text('{"ok": true}\n', encoding="utf-8")
            (project / "outputs" / "figures").mkdir(parents=True, exist_ok=True)
            points_csv = project / "outputs" / "figures" / "points.csv"
            points_csv.write_text("x,y\n1,2\n", encoding="utf-8")

            sidecar_manifest.collect_sidecar_manifest(project)

            # Clean pack: non-ZIP outputs/summary.json present on disk must NOT trigger false TOCTOU missing.
            res_ok = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_clean", strict=True,
            )
            self.assertEqual(res_ok["status"], "PASS", res_ok["findings"])
            self.assertIn("outputs/figures/points.csv", res_ok["zip_contents"])
            self.assertNotIn("outputs/summary.json", res_ok["zip_contents"])

            # Delete outputs/figures/points.csv after freeze -> strict verification fails.
            points_csv.unlink()
            res_missing = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_missing", strict=True,
            )
            self.assertEqual(res_missing["status"], "FAIL")
            self.assertIn("SIDECAR_ARTIFACT_MISSING", [f["code"] for f in res_missing["findings"]])

            # Re-freeze without points.csv, then add outputs/figures/points.csv after freeze -> fails.
            sidecar_manifest.collect_sidecar_manifest(project)
            points_csv.write_text("x,y\n3,4\n", encoding="utf-8")
            res_added = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_added", strict=True,
            )
            self.assertEqual(res_added["status"], "FAIL")
            self.assertIn("SIDECAR_ARTIFACT_ADDED", [f["code"] for f in res_added["findings"]])

    def test_delivery_strict_legacy_manifest_without_freeze_sha256_enforces_toctou(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, csv_path, _, main_tex, _, pdf_path = self._build_project(root)
            sidecar_manifest.collect_sidecar_manifest(project)

            manifest_path = project / "outputs" / "results-manifest.json"
            manifest_obj = json.loads(manifest_path.read_text(encoding="utf-8"))
            manifest_obj["sidecar_artifacts"].pop("freeze_sha256", None)
            manifest_path.write_text(json.dumps(manifest_obj, indent=2), encoding="utf-8")

            ver, v_findings = delivery_pack._verify_strict_sidecar(project.resolve())
            self.assertEqual(v_findings, [])
            self.assertIsNotNone(ver)
            self.assertIn("outputs/tables/metrics.csv", ver["_verified_freeze_sha256"])
            self.assertIn("figures/fig1.png", ver["_verified_freeze_sha256"])
            self.assertIn("src/solve.py", ver["_verified_freeze_sha256"])

            # Mid-pack drift
            orig_zip_fn = delivery_pack._zip_and_hash_entries

            def _mutating_zip(dest_zip: Path, entries: list[tuple[Path, str]]) -> dict[str, str]:
                csv_path.write_text("model,rmse\nbase,5.0\nours,0.01\n", encoding="utf-8")
                return orig_zip_fn(dest_zip, entries)

            with mock.patch.object(delivery_pack, "_zip_and_hash_entries", side_effect=_mutating_zip):
                res_drift = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_leg_drift", strict=True,
                )
            self.assertEqual(res_drift["status"], "FAIL")
            self.assertIn("SIDECAR_TOCTOU_DRIFT", [f["code"] for f in res_drift["findings"]])

            # Restore CSV and test mid-pack deletion and addition
            csv_path.write_text("model,rmse\nbase,5.0\nours,2.1\n", encoding="utf-8")
            orig_collect = delivery_pack._collect_support_files

            def _drop_csv(proj: Path, nested: Path | None, ptex: Path | None):
                entries, excl = orig_collect(proj, nested, ptex)
                return [(p, arc) for p, arc in entries if arc != "outputs/tables/metrics.csv"], excl

            with mock.patch.object(delivery_pack, "_collect_support_files", side_effect=_drop_csv):
                res_del = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_leg_del", strict=True,
                )
            self.assertEqual(res_del["status"], "FAIL")
            self.assertIn("SIDECAR_TOCTOU_MISSING", [f["code"] for f in res_del["findings"]])

            extra_script = project / "src" / "extra_added.py"

            def _add_script(proj: Path, nested: Path | None, ptex: Path | None):
                extra_script.write_text("y = 2\n", encoding="utf-8")
                return orig_collect(proj, nested, ptex)

            with mock.patch.object(delivery_pack, "_collect_support_files", side_effect=_add_script):
                res_add = delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, output_dir=root / "out_leg_add", strict=True,
                )
            self.assertEqual(res_add["status"], "FAIL")
            self.assertIn("SIDECAR_TOCTOU_ADDED", [f["code"] for f in res_add["findings"]])

    def test_delivery_overwrite_interrupted_copy_rolls_back_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            project, _, _, main_tex, _, pdf_path = self._build_project(root)
            ai_pdf = project / "paper" / "ai_decl.pdf"
            _write_fake_pdf(ai_pdf, pages=1)
            ctrl_pdf = project / "paper" / "ctrl.pdf"
            _write_fake_pdf(ctrl_pdf, pages=1)
            now = pdf_path.stat().st_mtime
            os.utime(main_tex, (now - 30, now - 30))

            out_dir = root / "out_atomic"
            res_init = delivery_pack.build_delivery_pack(
                project, contest="apmcm", problem_code="B", team_number="260000",
                paper_pdf=pdf_path, paper_tex=main_tex, ai_pdf=ai_pdf, control_sheet=ctrl_pdf,
                output_dir=out_dir, strict=False,
            )
            self.assertEqual(res_init["status"], "PASS")
            before_snapshot = {
                p.name: p.read_bytes() for p in sorted(out_dir.iterdir()) if p.is_file()
            }
            self.assertIn("Bapmcm260000fj.zip", before_snapshot)

            # Mutate input scripts/PDFs so new build would alter deliverables if not rolled back.
            (project / "src" / "solve.py").write_text("print('updated')\n", encoding="utf-8")
            _write_fake_pdf(pdf_path, pages=4)
            os.utime(main_tex, (pdf_path.stat().st_mtime - 30, pdf_path.stat().st_mtime - 30))

            orig_copy = delivery_pack._copy_if_needed
            call_count = 0

            def _failing_second_copy(source: Path, destination: Path) -> None:
                nonlocal call_count
                call_count += 1
                if call_count >= 2:
                    raise OSError("Simulated interrupted copy")
                orig_copy(source, destination)

            with (
                mock.patch.object(delivery_pack, "_copy_if_needed", side_effect=_failing_second_copy),
                self.assertRaises(OSError),
            ):
                delivery_pack.build_delivery_pack(
                    project, contest="apmcm", problem_code="B", team_number="260000",
                    paper_pdf=pdf_path, paper_tex=main_tex, ai_pdf=ai_pdf, control_sheet=ctrl_pdf,
                    output_dir=out_dir, strict=False, overwrite=True,
                )

            after_snapshot = {
                p.name: p.read_bytes() for p in sorted(out_dir.iterdir()) if p.is_file()
            }
            self.assertEqual(after_snapshot, before_snapshot)
            self.assertEqual([p.name for p in out_dir.glob("*.tmp")], [])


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


class TestVisualAuditAndWheelHardening(unittest.TestCase):
    def test_visual_audit_rejects_non_finite_min_margin_mm(self) -> None:
        try:
            import pymupdf
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        from cumcm_lab import paper_visual_audit as pva

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pdf_path = root / "sample.pdf"
            with pymupdf.open() as doc:
                page = doc.new_page(width=595, height=842)
                page.insert_text((72, 100), "Finite margin validation.", fontsize=12)
                doc.save(pdf_path)

            for bad_margin in (float("nan"), float("inf"), float("-inf"), -0.5):
                with self.assertRaises(ValueError):
                    pva.render_pdf_pages(pdf_path, root / "r_out", min_margin_mm=bad_margin)
                with self.assertRaises(ValueError):
                    pva.audit_pdf_visual(pdf_path, root / "a_out", min_margin_mm=bad_margin)

            with pymupdf.open(pdf_path) as doc:
                self.assertEqual(
                    pva._inspect_margin_intrusions(
                        doc[0], width_mm=209.9, height_mm=297.0, min_margin_mm=float("nan")
                    ),
                    [],
                )

    def test_figures_audit_reports_invalid_pdf_on_truncated_or_zero_page_pdf(self) -> None:
        try:
            import pymupdf
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        from cumcm_lab.figures import audit as fig_audit

        with tempfile.TemporaryDirectory() as tmp:
            fig_dir = Path(tmp) / "figs"
            fig_dir.mkdir()
            (fig_dir / "truncated.pdf").write_bytes(b"%PDF-1.7\n")

            rep = fig_audit.audit_figures_dir(fig_dir)
            self.assertEqual(rep["status"], "FAIL")
            self.assertIn("INVALID_PDF", [f["code"] for f in rep["findings"]])
            self.assertTrue(any(f["severity"] == "error" for f in rep["findings"]))

            # Also verify explicit 0-page PDF handling branch.
            zero_dir = Path(tmp) / "zero_figs"
            zero_dir.mkdir()
            zero_pdf = zero_dir / "empty_pages.pdf"
            zero_pdf.write_bytes(
                b"%PDF-1.4\n"
                b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
                b"2 0 obj << /Type /Pages /Count 0 /Kids [] >> endobj\n"
                b"%%EOF\n"
            )
            fake_doc = SimpleNamespace(page_count=0, close=lambda: None)
            with mock.patch.object(pymupdf, "open", return_value=fake_doc):
                rep_zero = fig_audit.audit_figures_dir(zero_dir)
            self.assertEqual(rep_zero["status"], "FAIL")
            self.assertIn("INVALID_PDF", [f["code"] for f in rep_zero["findings"]])
            self.assertTrue(any("0 pages" in f["message"] for f in rep_zero["findings"]))

    def test_rotated_90_page_margin_intrusion_and_low_dpi_unrotated_check(self) -> None:
        try:
            import io
            import pymupdf
            from PIL import Image
        except ImportError:
            self.skipTest("PyMuPDF/Pillow not installed")
        from cumcm_lab import paper_visual_audit as pva

        def _png(w: int, h: int) -> bytes:
            buf = io.BytesIO()
            Image.new("RGB", (w, h), (30, 60, 120)).save(buf, format="PNG")
            return buf.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            pdf_path = Path(tmp) / "rot90.pdf"
            with pymupdf.open() as doc:
                p = doc.new_page(width=595, height=842)
                # Unrotated top (y~7..23) -> rotates 90 deg clockwise to right display margin (x1~835/842).
                p.insert_text((100, 20), "Rotated text hitting right margin", fontsize=12)
                # Unrotated bottom (y=815..835) -> rotates 90 deg clockwise to left display margin (x0~7/842).
                p.insert_image(pymupdf.Rect(100, 815, 300, 835), stream=_png(600, 60))
                # Safe middle high-DPI non-square image: 600x300 px in 200x100 pt box = 216x216 DPI (>= 150).
                p.insert_image(pymupdf.Rect(100, 100, 300, 200), stream=_png(600, 300))
                # Safe middle low-DPI non-square image: 200x100 px in 200x100 pt box = 72x72 DPI (< 150).
                p.insert_image(pymupdf.Rect(100, 320, 300, 420), stream=_png(200, 100))
                p.set_rotation(90)
                doc.save(pdf_path)

            with pymupdf.open(pdf_path) as doc:
                page = doc[0]
                width_mm = round(float(page.rect.width) * pva.MM_PER_INCH / pva.PT_PER_INCH, 2)
                height_mm = round(float(page.rect.height) * pva.MM_PER_INCH / pva.PT_PER_INCH, 2)
                intrusions = pva._inspect_margin_intrusions(
                    page, width_mm=width_mm, height_mm=height_mm, min_margin_mm=12.0
                )
                text_hits = [item for item in intrusions if item["kind"] == "text"]
                img_hits = [item for item in intrusions if item["kind"] == "image"]
                self.assertEqual(len(text_hits), 1)
                self.assertIn("right", text_hits[0]["sides"])
                self.assertGreater(text_hits[0]["bbox_pt"][2], 800.0)
                self.assertEqual(len(img_hits), 1)
                self.assertIn("left", img_hits[0]["sides"])
                self.assertLess(img_hits[0]["bbox_pt"][0], 20.0)

                low_dpi = pva._inspect_low_dpi_images(page)
                self.assertEqual(len(low_dpi), 1, low_dpi)
                self.assertEqual((low_dpi[0]["width_px"], low_dpi[0]["height_px"]), (200, 100))
                self.assertAlmostEqual(low_dpi[0]["dpi_x"], 72.0, delta=0.5)
                self.assertAlmostEqual(low_dpi[0]["dpi_y"], 72.0, delta=0.5)
                self.assertAlmostEqual(low_dpi[0]["effective_dpi"], 72.0, delta=0.5)

    def test_load_pymupdf_thread_safe_preserves_caller_sys_path(self) -> None:
        import sys
        from concurrent.futures import ThreadPoolExecutor
        from cumcm_lab.core import optional_deps

        sentinel = "__QIMEN_CONCURRENT_SENTINEL_PATH__"
        cumcm_dir = str(Path(optional_deps.__file__).resolve().parents[1])
        sys.path.insert(0, sentinel)
        sys.path.insert(1, cumcm_dir)
        try:
            before_snapshot = list(sys.path)
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(lambda _: optional_deps.load_pymupdf(required=False), range(16)))
            self.assertEqual(len(results), 16)
            self.assertEqual(sys.path, before_snapshot)
            self.assertIn(sentinel, sys.path)
        finally:
            while sentinel in sys.path:
                sys.path.remove(sentinel)
            while cumcm_dir in sys.path:
                sys.path.remove(cumcm_dir)

    def test_render_pdf_pages_windows_worker_clamp_and_bounded_save_futures(self) -> None:
        try:
            import threading
            import time
            import pymupdf
        except ImportError:
            self.skipTest("PyMuPDF not installed")
        from cumcm_lab import paper_visual_audit as pva

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 10a: workers=62 clamped at 61 on Windows without ValueError fallback.
            pdf62 = root / "p62.pdf"
            with pymupdf.open() as doc:
                for idx in range(1, 63):
                    page = doc.new_page(width=200, height=200)
                    page.insert_text((20, 40), f"P{idx}", fontsize=10)
                doc.save(pdf62)

            recorded_max_workers: list[int] = []

            class _RecordingPool:
                def __init__(self, max_workers: int):
                    recorded_max_workers.append(max_workers)

                def __enter__(self):
                    return self

                def __exit__(self, exc_type, exc, tb):
                    return False

                def submit(self, fn, *args, **kwargs):
                    res = fn(*args, **kwargs)
                    return SimpleNamespace(result=lambda r=res: r)

            with (
                mock.patch.object(pva, "_is_windows_platform", return_value=True),
                mock.patch.object(pva, "ProcessPoolExecutor", _RecordingPool),
            ):
                recs62 = pva.render_pdf_pages(pdf62, root / "out62", dpi=36, workers=62)
            self.assertEqual(len(recs62), 62)
            self.assertEqual(recorded_max_workers, [61])

            # Live workers=62 call on small PDF runs without silent fallback.
            pdf4 = root / "p4.pdf"
            with pymupdf.open() as doc:
                for idx in range(1, 5):
                    page = doc.new_page(width=200, height=200)
                    page.insert_text((20, 40), f"L{idx}", fontsize=10)
                doc.save(pdf4)
            recs4 = pva.render_pdf_pages(pdf4, root / "out4", dpi=72, workers=62)
            self.assertEqual([r["page_number"] for r in recs4], [1, 2, 3, 4])

            # 10b: _render_page_chunk bounds in-flight save_futures at <= io_workers * 2.
            pdf16 = root / "p16.pdf"
            with pymupdf.open() as doc:
                for idx in range(1, 17):
                    page = doc.new_page(width=200, height=200)
                    page.insert_text((20, 40), f"S{idx}", fontsize=10)
                doc.save(pdf16)

            lock = threading.Lock()
            in_flight = 0
            peak_in_flight = 0
            orig_save = pva._save_and_close_png

            def _slow_save(img, png_path: Path) -> None:
                nonlocal in_flight, peak_in_flight
                with lock:
                    in_flight += 1
                    peak_in_flight = max(peak_in_flight, in_flight)
                try:
                    time.sleep(0.02)
                    orig_save(img, png_path)
                finally:
                    with lock:
                        in_flight -= 1

            pages_dir16 = root / "out16_pages"
            pages_dir16.mkdir()
            with mock.patch.object(pva, "_save_and_close_png", side_effect=_slow_save):
                recs16 = pva._render_page_chunk(
                    str(pdf16),
                    str(pages_dir16),
                    list(range(1, 17)),
                    72,
                    12.0,
                    False,
                    False,
                )
            self.assertEqual(len(recs16), 16)
            self.assertLessEqual(peak_in_flight, 8)
            self.assertEqual(in_flight, 0)
            self.assertTrue(all((pages_dir16 / f"page_{i:03d}.png").is_file() for i in range(1, 17)))

    def test_qimen_project_init_and_conference_converter_work_without_bundle_root(self) -> None:
        import io
        import shutil
        from contextlib import redirect_stdout
        from cumcm_lab import qimen_project
        from cumcm_lab.conference import converter
        from cumcm_lab.runtime import resources

        repo_root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bundled = root / "_bundled_data"
            (bundled / "templates" / "qimen").mkdir(parents=True)
            (bundled / "templates" / "conference").mkdir(parents=True)
            shutil.copy2(
                repo_root / "templates" / "qimen" / "project.json",
                bundled / "templates" / "qimen" / "project.json",
            )
            shutil.copy2(
                repo_root / "templates" / "conference" / "ieee_conference.tex",
                bundled / "templates" / "conference" / "ieee_conference.tex",
            )

            proj_dir = root / "wheel_proj"
            md_path = root / "paper.md"
            md_path.write_text(
                "# Wheel Template Test\n\n"
                "**Keywords:** optimization; wheel\n\n"
                "## Abstract\nShort abstract.\n\n"
                "## 1. Introduction\nWe test wheel template loading.\n",
                encoding="utf-8",
            )
            conf_out = root / "conf_out"

            def _fail_bundle_root(*args, **kwargs):
                raise resources.ResourceLocationError("BUNDLE_ROOT_NOT_FOUND")

            buf = io.StringIO()
            with (
                mock.patch.object(resources, "locate_bundle_root", side_effect=_fail_bundle_root),
                mock.patch.object(resources, "packaged_data_root", return_value=bundled),
                mock.patch.object(qimen_project, "locate_bundle_root", side_effect=_fail_bundle_root),
                mock.patch.object(converter, "locate_bundle_root", side_effect=_fail_bundle_root),
                redirect_stdout(buf),
            ):
                rc = qimen_project.main(["init", "--project", str(proj_dir)])
                conf_res = converter.convert_to_ieee_conference(md_path, conf_out)

            self.assertEqual(rc, 0)
            self.assertTrue((proj_dir / "qimen-project.json").is_file())
            self.assertTrue((proj_dir / "materials.json").is_file())
            self.assertEqual(conf_res["status"], "CONVERTED")
            self.assertTrue((conf_out / "main.tex").is_file())


if __name__ == "__main__":
    unittest.main()
