from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from cumcm_lab import paper_check as pc
from cumcm_lab import qimen_timeline as qt


def _paper_fixture(tmp_path: Path) -> Path:
    tex = tmp_path / "main.tex"
    tex.write_text(r"\newcommand{\teamnumber}{MC0000}\begin{document}Text\cite{a,b,c}\bibliography{refs}", encoding="utf-8")
    tex.with_suffix(".bbl").write_text(r"\bibitem{a}A\bibitem{b}B\bibitem{c}C", encoding="utf-8")
    tex.with_suffix(".log").write_text("Output written on main.pdf (1 page).", encoding="utf-8")
    tex.with_suffix(".pdf").write_bytes(b"test fixture")
    return tex


def _require_pymupdf(case: unittest.TestCase):
    try:
        import pymupdf
        return pymupdf
    except ImportError:
        case.skipTest("pymupdf not installed")


def _numbered_pdf(case: unittest.TestCase, path: Path, pages: int, *, header: bool = False, number_from: int = 2, appendix_at: int | None = None, drop: int | None = None) -> None:
    fitz = _require_pymupdf(case)
    doc = fitz.open()
    for _ in range(pages):
        doc.new_page(width=595.28, height=841.89)
    loaded = [doc.load_page(i) for i in range(pages)]
    loaded[0].insert_text((60, 80), "论文题目", fontsize=16, fontname="china-s")
    loaded[0].insert_text((60, 120), "摘要：示范摘要。", fontsize=12, fontname="china-s")
    loaded[0].insert_text((60, 150), "关键词：格式；页码", fontsize=12, fontname="china-s")
    if pages > 1:
        loaded[1].insert_text((60, 120), "目录", fontsize=14, fontname="china-s")
        loaded[1].insert_text((60, 150), "1 问题重述", fontsize=11, fontname="china-s")
    for index in range(number_from, pages):
        if drop == index:
            continue
        loaded[index].insert_text((291, 820), str(index - number_from + 1), fontsize=10, fontname="china-s")
        loaded[index].insert_text((60, 120), "正文", fontsize=12, fontname="china-s")
    if appendix_at is not None:
        loaded[appendix_at].insert_text((60, 160), "附录", fontsize=14, fontname="china-s")
    if header:
        loaded[min(2, pages - 1)].insert_text((400, 30), "队号：MC0000", fontsize=9, fontname="china-s")
    doc.save(path)
    doc.close()


def _make_apmcm_pdf(case: unittest.TestCase, path: Path, *, body_pages: int, appendix_pages: int, include_contents: bool = True) -> Path:
    fitz = _require_pymupdf(case)
    total = 1 + (1 if include_contents else 0) + body_pages + appendix_pages
    doc = fitz.open()
    try:
        p1 = doc.new_page(width=595.28, height=841.89)
        p1.insert_text((72, 80), "Problem Chosen: B    2026 APMCM    Team Control Number: 26311360", fontsize=11)
        p1.insert_text((72, 115), "Summary Sheet", fontsize=14)
        p1.insert_text((72, 145), "Summary", fontsize=12)
        p1.insert_text((72, 175), "We model furnace thermal dynamics and validate against baseline templates.", fontsize=11)
        p1.insert_text((72, 210), "Keywords: thermal modeling; control; sensitivity analysis", fontsize=11)

        page_num = 2
        if include_contents:
            p2 = doc.new_page(width=595.28, height=841.89)
            p2.insert_text((72, 36), "Team #26311360", fontsize=10)
            p2.insert_text((420, 36), f"Page {page_num} of {total}", fontsize=10)
            p2.insert_text((72, 95), "Contents", fontsize=14)
            p2.insert_text((72, 125), "1. Introduction . . . . . . . . . . 3", fontsize=11)
            if appendix_pages > 0:
                app_start = 2 + body_pages + 1
                p2.insert_text((72, 148), f"Appendices . . . . . . . . . . {app_start}", fontsize=11)
            page_num += 1

        for idx in range(1, body_pages + 1):
            p = doc.new_page(width=595.28, height=841.89)
            p.insert_text((72, 36), "Team #26311360", fontsize=10)
            p.insert_text((420, 36), f"Page {page_num} of {total}", fontsize=10)
            if idx == 1:
                p.insert_text((72, 95), "1. Introduction", fontsize=13)
                p.insert_text((72, 125), "Problem background and main modeling formulation.", fontsize=11)
            elif idx == body_pages:
                p.insert_text((72, 95), "References", fontsize=13)
                p.insert_text((72, 125), "[1] Smith J. Thermal Modeling[M]. New York: Springer, 2020, pp. 12-45.", fontsize=11)
            else:
                p.insert_text((72, 95), f"Section {idx}: Model Analysis", fontsize=12)
                p.insert_text((72, 125), "Verified quantitative evaluation and sensitivity bounds.", fontsize=11)
            page_num += 1

        for idx in range(1, appendix_pages + 1):
            p = doc.new_page(width=595.28, height=841.89)
            p.insert_text((72, 36), "Team #26311360", fontsize=10)
            p.insert_text((420, 36), f"Page {page_num} of {total}", fontsize=10)
            if idx == 1:
                p.insert_text((72, 95), "Appendices", fontsize=14)
                p.insert_text((72, 125), "Appendix A: Core Implementation Code", fontsize=12)
                p.insert_text((72, 150), "def solve_thermal(x): return x", fontsize=10)
            else:
                p.insert_text((72, 95), f"Appendix Supplementary Material {idx}", fontsize=12)
                p.insert_text((72, 125), "Additional diagnostic tables and implementation scripts.", fontsize=11)
            page_num += 1

        doc.save(path)
    finally:
        doc.close()
    return path


class PaperCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        self._td = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._td.name)

    def tearDown(self) -> None:
        self._td.cleanup()

    def _quiet_patches(self):
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(pc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr="")))
        stack.enter_context(mock.patch.object(pc, "check_pdf", lambda *a, **k: ([], 1)))
        return stack

    def _assert_overfull(self, size: str, failed: bool) -> None:
        log = rf"Overfull \hbox ({size}pt too wide)" + "\nOutput written on main.pdf (1 page)."
        self.assertEqual(bool(pc.check_log(log)), failed)

    def test_overfull_threshold_0_9(self) -> None:
        self._assert_overfull("0.9", False)

    def test_overfull_threshold_1_0(self) -> None:
        self._assert_overfull("1.0", False)

    def test_overfull_threshold_1_01(self) -> None:
        self._assert_overfull("1.01", True)

    def test_overfull_threshold_25(self) -> None:
        self._assert_overfull("25", True)

    def test_bad_compilation_undefined_reference(self) -> None:
        self.assertTrue(pc.check_log("LaTeX Warning: Reference `fig:x' on page 2 undefined.\nOutput written on main.pdf (1 page)."))

    def test_bad_compilation_undefined_citation(self) -> None:
        self.assertTrue(pc.check_log("Package natbib Warning: Citation `x' on page 1 undefined.\nOutput written on main.pdf (1 page)."))

    def test_bad_compilation_there_were_undefined_references(self) -> None:
        self.assertTrue(pc.check_log("LaTeX Warning: There were undefined references.\nOutput written on main.pdf (1 page)."))

    def test_bad_compilation_labels_changed(self) -> None:
        self.assertTrue(pc.check_log("LaTeX Warning: Label(s) may have changed.\nOutput written on main.pdf (1 page)."))

    def test_bad_compilation_undefined_control_sequence(self) -> None:
        self.assertTrue(pc.check_log("! Undefined control sequence.\nOutput written on main.pdf (1 page)."))

    def test_bad_compilation_missing_character(self) -> None:
        self.assertTrue(pc.check_log("Missing character: There is no 字\nOutput written on main.pdf (1 page)."))

    def test_missing_compilation_marker(self) -> None:
        self.assertTrue(pc.check_log(""))

    def test_reference_count_is_not_an_invented_competition_rule(self) -> None:
        keys = [f"ref{i}" for i in range(10)]
        source = r"\begin{document}\cite{" + ",".join(keys) + "}"
        bibliography = "".join(r"\bibitem{" + key + "}Entry" for key in keys)
        self.assertFalse(pc._reference_errors(source, bibliography))

    def test_mathorcup_pdf_checker_reads_real_pages(self) -> None:
        fitz = _require_pymupdf(self)
        path = self.tmp_path / "paper.pdf"
        with fitz.open() as doc:
            for _ in range(4):
                doc.new_page(width=595.28, height=841.89)
            doc[0].insert_text((60, 120), "摘要：测试。\n关键词：测试", fontname="china-s")
            doc[1].insert_text((60, 120), "目录", fontname="china-s")
            doc[2].insert_text((60, 120), "正文", fontname="china-s")
            doc[3].insert_text((60, 120), "参考文献\nAI 工具使用声明\n（按实际记录填写）", fontname="china-s")
            doc.save(path)
        findings = {item["id"]: item for item in pc.inspect_pdf(path)["findings"]}
        self.assertEqual(findings["PAGE_A4"]["status"], "PASS")
        self.assertEqual(findings["FIRST_PAGE_CONTENT"]["status"], "PASS")
        self.assertEqual(findings["AI_DECLARATION"]["status"], "FAIL")

    def test_float_reference_must_be_outside_float_and_comments(self) -> None:
        text = r"\begin{figure}\caption{See \ref{fig:a}}\label{fig:a}\end{figure}"
        self.assertTrue(pc.check_source(text + "\n% \\ref{fig:a}"))
        self.assertFalse(pc.check_source(text + r"正文见图~\ref{fig:a}"))
        self.assertTrue(pc.check_source(r"\begin{table}no label\end{table}"))

    def test_path_allowed_in_appendix_and_graphics_only(self) -> None:
        self.assertTrue(pc.check_source(r"数据来自 work/result.json"))
        self.assertFalse(pc.check_source(r"\includegraphics{figures/result.png}\appendix work/result.json"))

    def test_included_tex_is_checked(self) -> None:
        (self.tmp_path / "main.tex").write_text(r"\input{part}", encoding="utf-8")
        (self.tmp_path / "part.tex").write_text(r"\begin{table}x\end{table}", encoding="utf-8")
        self.assertTrue(pc.check_source(pc.read_tex(self.tmp_path / "main.tex")))

    def test_hanging_punctuation_is_not_margin_overflow(self) -> None:
        limit = 524.4
        self.assertFalse(pc._overflow_word(533.2, "比较规则写在运行之前：", limit))
        self.assertTrue(pc._overflow_word(560.0, "比较规则写在运行之前：", limit))
        self.assertTrue(pc._overflow_word(530.0, "work/data_profile.json", limit))

    def test_pdf_right_margin(self) -> None:
        fitz = _require_pymupdf(self)
        path = self.tmp_path / "test.pdf"
        with fitz.open() as doc:
            doc.new_page(width=595.28, height=841.89).insert_text((73, 100), "In margin")
            doc.save(path)
        self.assertEqual(pc.check_pdf(path), ([], 1))
        with fitz.open() as doc:
            doc.new_page(width=595.28, height=841.89).insert_text((520, 100), "Overflow")
            doc.save(path)
        self.assertTrue(pc.check_pdf(path)[0])

    def test_placeholder_warns_but_does_not_fail(self) -> None:
        tex = _paper_fixture(self.tmp_path)
        with self._quiet_patches():
            report = pc.check_paper(tex)
            self.assertEqual(report["status"], "passed")
            self.assertTrue(any("MC0000" in w for w in report["warnings"]))
            self.assertTrue(any("承诺书" in w for w in report["warnings"]))
            os.utime(tex, (tex.stat().st_mtime + 10,) * 2)
            self.assertEqual(pc.check_paper(tex)["status"], "failed")

    def test_missing_checker_fails(self) -> None:
        tex = _paper_fixture(self.tmp_path)

        def _missing(*args, **kwargs):
            raise FileNotFoundError("chktex missing")

        with mock.patch.object(pc.subprocess, "run", _missing), mock.patch.object(pc, "check_pdf", lambda *a: ([], 1)):
            self.assertEqual(pc.check_paper(tex)["status"], "failed")

    def _assert_chktex(self, message: str, failed: bool) -> None:
        tex = _paper_fixture(self.tmp_path)
        with mock.patch.object(pc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=2, stdout=message, stderr="")), \
             mock.patch.object(pc, "check_pdf", lambda *a: ([], 1)):
            self.assertEqual(pc.check_paper(tex)["status"] == "failed", failed)

    def test_chktex_severity_error_warning_10(self) -> None:
        self._assert_chktex("Warning 10 in main.tex line 2: brackets mismatch.", True)

    def test_chktex_severity_soft_warning_8(self) -> None:
        self._assert_chktex("Warning 8 in main.tex line 2: Wrong length of dash.", False)

    def test_script_path_does_not_shadow_stdlib_statistics(self) -> None:
        _require_pymupdf(self)
        package_dir = Path(pc.__file__).resolve().parent
        script = (
            "import importlib.util, sys\n"
            f"sys.path.insert(0, {str(package_dir)!r})\n"
            "spec = importlib.util.spec_from_file_location('paper_check_as_script', "
            f"{str(package_dir / 'paper_check.py')!r})\n"
            "mod = importlib.util.module_from_spec(spec)\n"
            "spec.loader.exec_module(mod)\n"
            "mod._load_pymupdf()\n"
            "import statistics\n"
            "raise SystemExit(0 if hasattr(statistics, 'NormalDist') else 2)\n"
        )
        env = dict(os.environ, PYTHONDONTWRITEBYTECODE="1")
        result = subprocess.run([sys.executable, "-B", "-c", script], capture_output=True, text=True, env=env)
        self.assertEqual(result.returncode, 0, result.stderr[-500:])

    def test_citation_order_follows_first_use(self) -> None:
        tex = self.tmp_path / "main.tex"
        tex.write_text(r"\begin{document}见\cite{a}与\cite{c}及\cite{b}\bibliography{refs}", encoding="utf-8")
        tex.with_suffix(".bbl").write_text(r"\bibitem{a}A\bibitem{b}B\bibitem{c}C", encoding="utf-8")
        tex.with_suffix(".log").write_text("Output written on main.pdf (1 page).", encoding="utf-8")
        tex.with_suffix(".pdf").write_bytes(b"test fixture")
        with self._quiet_patches():
            report = pc.check_paper(tex)
        errors = [e for c in report["checks"] if c["name"] == "参考文献" for e in c["errors"]]
        self.assertTrue(any("次序" in e for e in errors))
        self.assertEqual(report["status"], "failed")

    def test_thebibliography_without_bbl_is_accepted(self) -> None:
        tex = self.tmp_path / "main.tex"
        tex.write_text(
            r"\begin{document}见\cite{a}\cite{b}\cite{c}"
            r"\begin{thebibliography}{9}\bibitem{a}A\bibitem{b}B\bibitem{c}C\end{thebibliography}"
            r"\end{document}",
            encoding="utf-8",
        )
        tex.with_suffix(".log").write_text("Output written on main.pdf (1 page).", encoding="utf-8")
        tex.with_suffix(".pdf").write_bytes(b"test fixture")
        with self._quiet_patches():
            report = pc.check_paper(tex)
        refs = next(c for c in report["checks"] if c["name"] == "参考文献")
        self.assertEqual(refs["status"], "passed", refs)

    def test_mathorcup_book_cite_needs_a_page(self) -> None:
        tex = self.tmp_path / "mathorcup.tex"
        tex.write_text(
            r"\newcommand{\papertrack}{A}\begin{document}见\cite{book}\cite{web}\cite{ai}"
            r"\begin{thebibliography}{9}"
            r"\bibitem{book}作者，书名，北京：科学出版社，2020。"
            r"\bibitem{web}作者，标题，https://example.com，2026年10月23日。"
            r"\bibitem{ai}工具，1.0，机构，2026-10-23。"
            r"\end{thebibliography}"
            r"\section*{AI 工具使用声明}本参赛队未使用任何AI工具"
            r"\end{document}",
            encoding="utf-8",
        )
        tex.with_suffix(".log").write_text("Output written on mathorcup.pdf (1 page).", encoding="utf-8")
        tex.with_suffix(".pdf").write_bytes(b"test fixture")
        with self._quiet_patches(), mock.patch.object(pc, "check_mathorcup_layout", lambda *a, **k: []):
            report = pc.check_paper(tex)
        errors = [e for c in report["checks"] if c["name"] == "参考文献" for e in c["errors"]]
        self.assertTrue(any("页码" in e for e in errors))

    def test_mathorcup_ai_declaration_must_exist(self) -> None:
        tex = self.tmp_path / "mathorcup.tex"
        tex.write_text(
            r"\newcommand{\papertrack}{A}\begin{document}见\cite{a}\cite{b}\cite{c}"
            r"\begin{thebibliography}{9}\bibitem{a}A\bibitem{b}B\bibitem{c}C\end{thebibliography}"
            r"\section*{附录}代码"
            r"\end{document}",
            encoding="utf-8",
        )
        tex.with_suffix(".log").write_text("Output written on mathorcup.pdf (1 page).", encoding="utf-8")
        tex.with_suffix(".pdf").write_bytes(b"test fixture")
        with self._quiet_patches(), mock.patch.object(pc, "check_mathorcup_layout", lambda *a, **k: []):
            report = pc.check_paper(tex)
        decl = next(c for c in report["checks"] if c["name"] == "AI使用声明")
        self.assertEqual(decl["status"], "failed")

    def test_mathorcup_layout_accepts_body_numbered_from_one(self) -> None:
        path = self.tmp_path / "paper.pdf"
        _numbered_pdf(self, path, 5, appendix_at=4)
        self.assertEqual(pc.check_mathorcup_layout(path), [])

    def test_mathorcup_layout_rejects_header_and_long_body(self) -> None:
        path = self.tmp_path / "paper.pdf"
        _numbered_pdf(self, path, 5, header=True, appendix_at=4)
        self.assertTrue(any("页眉" in item for item in pc.check_mathorcup_layout(path)))
        long_path = self.tmp_path / "long.pdf"
        _numbered_pdf(self, long_path, 36, appendix_at=34)
        self.assertTrue(any("30" in item for item in pc.check_mathorcup_layout(long_path)))

    def test_failed_check_cannot_record_completed(self) -> None:
        buf = io.StringIO()
        with mock.patch.object(pc, "check_paper", lambda *a, **k: {"status": "failed", "checks": [{"errors": ["undefined citation"]}], "warnings": []}), \
             contextlib.redirect_stdout(buf):
            rc = qt.cmd_trace([str(self.tmp_path), "--skill", "qimen-typesetter", "--status", "完成", "--outputs", "paper/main.pdf"])
        self.assertEqual(rc, 1)
        row = json.loads((self.tmp_path / "qimen-trace.jsonl").read_text(encoding="utf-8"))
        self.assertEqual(row["status"], "失败")
        self.assertIn("❌排版", buf.getvalue())

    def test_mathorcup_pdf_margin_and_glyph_integrity(self) -> None:
        fitz = _require_pymupdf(self)
        path = self.tmp_path / "paper.pdf"
        with fitz.open() as doc:
            for _ in range(4):
                doc.new_page(width=595.28, height=841.89)
            doc[0].insert_text((71, 120), "摘要：测试。\n关键词：测试", fontname="china-s")
            doc[1].insert_text((71, 120), "目录", fontname="china-s")
            doc[2].insert_text((250, 80), "1 问题重述", fontsize=12, fontname="china-s")
            doc[2].insert_textbox(fitz.Rect(70.9, 110, 524.4, 200), "测试正文" * 60, fontsize=11, fontname="china-s")
            doc[2].insert_text((295, 810), "1", fontsize=10, fontname="china-s")
            doc[3].insert_text((71, 120), "参考文献\nAI 工具使用声明\n本参赛队未使用任何AI工具\n附录\ndef solve():\n    pass", fontname="china-s")
            doc[3].insert_text((295, 810), "2", fontsize=10, fontname="china-s")
            doc.save(path)
        findings = {item["id"]: item for item in pc.inspect_pdf(path)["findings"]}
        self.assertEqual(findings["MARGIN_TEMPLATE"]["status"], "PASS", findings["MARGIN_TEMPLATE"])
        self.assertEqual(findings["GLYPH_INTEGRITY"]["status"], "PASS", findings["GLYPH_INTEGRITY"])

        qed_path = self.tmp_path / "qed.pdf"
        with fitz.open(path) as doc:
            doc[2].insert_text((71, 230), "证明：两边相等，命题得证。□", fontname="china-s")
            doc.save(qed_path)
        qed_findings = {item["id"]: item for item in pc.inspect_pdf(qed_path)["findings"]}
        self.assertEqual(qed_findings["GLYPH_INTEGRITY"]["status"], "PASS", qed_findings["GLYPH_INTEGRITY"])

        bad_path = self.tmp_path / "bad_glyph.pdf"
        with fitz.open(path) as doc:
            doc[2].insert_text((71, 250), "缺字测试 \ufffd", fontname="china-s")
            doc.save(bad_path)
        bad_path.with_suffix(".log").write_text("Missing character: There is no ① in font FandolSong-Regular!", encoding="utf-8")
        bad_findings = {item["id"]: item for item in pc.inspect_pdf(bad_path)["findings"]}
        self.assertEqual(bad_findings["GLYPH_INTEGRITY"]["status"], "FAIL")

        spoof_path = self.tmp_path / "spoof.pdf"
        with fitz.open() as doc:
            for _ in range(4):
                doc.new_page(width=595.28, height=841.89)
            doc[0].insert_text((71, 120), "摘要：测试。\n关键词：测试", fontname="china-s")
            doc[0].insert_text((295, 810), "99", fontsize=10, fontname="china-s")
            doc[1].insert_text((71, 120), "目录\n1 问题重述    1\n附录    2", fontname="china-s")
            doc[1].insert_text((295, 810), "1", fontsize=10, fontname="china-s")
            doc[2].insert_text((71, 120), "1 问题重述\n正文无代码。", fontname="china-s")
            doc[2].insert_text((295, 810), "1", fontsize=10, fontname="china-s")
            doc[3].insert_text((71, 120), "二、参考文献\n[1] 文献, 2024.\n四、附录：说明\n源程序略（使用 AI 对比）。", fontname="china-s")
            doc[3].insert_text((295, 810), "2", fontsize=10, fontname="china-s")
            doc.save(spoof_path)
        spoof_findings = {item["id"]: item for item in pc.inspect_pdf(spoof_path)["findings"]}
        self.assertEqual(spoof_findings["PAGE_NUMBERS"]["status"], "FAIL", spoof_findings["PAGE_NUMBERS"])
        self.assertEqual(spoof_findings["AI_DECLARATION"]["status"], "FAIL", spoof_findings["AI_DECLARATION"])
        self.assertEqual(spoof_findings["CODE_APPENDIX"]["status"], "FAIL", spoof_findings["CODE_APPENDIX"])

    def test_apmcm_detection_official_filename_and_apmcmthesis_macros(self) -> None:
        self.assertTrue(pc._is_apmcm("", self.tmp_path / "Bapmcm26311360.tex"))
        self.assertTrue(pc._is_apmcm("", self.tmp_path / "Aapmcm2612345.tex"))
        self.assertTrue(pc._is_apmcm("", self.tmp_path / "capmcm2600001.pdf"))
        self.assertTrue(pc._is_apmcm("", self.tmp_path / "apmcm.tex"))
        self.assertFalse(pc._is_apmcm(r"\documentclass{article}\begin{document}hello\end{document}", self.tmp_path / "main.tex"))
        self.assertTrue(pc._is_apmcm(r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}\begin{document}Hi\end{document}"))
        self.assertTrue(pc._is_apmcm(r"\documentclass{article}\baominghao{26311360}\begin{document}Hi\end{document}"))
        self.assertFalse(pc._is_apmcm(r"\documentclass{cumcmthesis}\baominghao{20260001}\begin{document}Hi\end{document}"))
        self.assertTrue(pc._has_valid_apmcm_control_number(r"\baominghao{26311360}\tihao{B}"))
        self.assertTrue(pc._has_apmcm_problem_choice(r"\tihao{B}"))
        self.assertTrue(pc._has_apmcm_problem_choice(r"\problemchoice{B}"))
        self.assertFalse(pc._has_valid_apmcm_control_number(r"\newcommand{\teamcontrolnumber}{APMCM0000}"))

    def test_continued_float_is_not_flagged_as_unreferenced(self) -> None:
        clean = (
            r"\begin{document}"
            r"As shown in Figure~\ref{fig:main} and Table~\ref{tab:main}."
            r"\begin{figure}\caption{Main}\label{fig:main}\end{figure}"
            r"\begin{figure}\ContinuedFloat\caption{Main (continued)}\end{figure}"
            r"\begin{table}\caption{Main table}\label{tab:main}\end{table}"
            r"\begin{table}\ContinuedFloat\caption{Main table (continued)}\end{table}"
            r"\end{document}"
        )
        self.assertEqual(pc.check_source(clean), [])

        missing_label = (
            r"\begin{document}"
            r"\begin{figure}\ContinuedFloat\caption{Cont}\end{figure}"
            r"\begin{figure}\caption{Unreferenced normal figure}\end{figure}"
            r"\end{document}"
        )
        self.assertEqual(len(pc.check_source(missing_label)), 1)

        commented_out = (
            r"\begin{document}" + "\n"
            r"\begin{figure}% \ContinuedFloat" + "\n"
            r"\caption{Still needs label}\end{figure}"
            r"\end{document}"
        )
        self.assertTrue(pc.check_source(commented_out))

    def test_chktex_warning_36_demoted_to_warning(self) -> None:
        tex = _paper_fixture(self.tmp_path)
        w36 = "Warning 36 in main.tex line 14: You should put a space in front of parenthesis.\n"
        with mock.patch.object(pc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=2, stdout=w36, stderr="")), \
             mock.patch.object(pc, "check_pdf", lambda *a, **k: ([], 1)):
            report = pc.check_paper(tex)
            self.assertEqual(report["status"], "passed")
            chk = next(c for c in report["checks"] if c["name"] == "chktex")
            self.assertEqual(chk["status"], "passed")
            self.assertEqual(chk["errors"], [])
            self.assertTrue(any("Warning 36" in w for w in report["warnings"]))

            res = pc.run_paper_check(tex)
            self.assertEqual(res["status"], "WARN")
            self.assertEqual(res["errors"], [])
            self.assertTrue(any("Warning 36" in w for w in res["warnings"]))

    def test_apmcm_book_reference_requires_page_numbers(self) -> None:
        source = (
            r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}"
            r"\begin{document}"
            r"We cite \cite{book_miss,book_isbn_miss,book_pp,book_tilde,book_colon,book_zh_miss,book_zh_ok,journal_ok}."
            r"\end{document}"
        )
        bib = (
            r"\begin{thebibliography}{9}"
            r"\bibitem{book_miss} Incropera F P. Fundamentals of Heat Transfer[M]. New York: Springer, 2015."
            r"\bibitem{book_isbn_miss} Nocedal J. Optimization[M]. New York: Springer, 2006. ISBN: 978-0-387-30303-1."
            r"\bibitem{book_pp} Boyd S. Convex Optimization[M]. Cambridge: Cambridge University Press, 2004, pp. 12-45."
            r"\bibitem{book_tilde} Press W H. Numerical Recipes[M]. Cambridge: CUP, 2007, pp.~100--125."
            r"\bibitem{book_colon} Nocedal J. Numerical Optimization[M]. New York: Springer, 2006: 135-162."
            r"\bibitem{book_zh_miss} 姜启源. 数学模型[M]. 北京: 高等教育出版社, 2018."
            r"\bibitem{book_zh_ok} 司守奎. 数学建模算法与应用[M]. 北京: 国防工业出版社, 2020: 45-68."
            r"\bibitem{journal_ok} Smith A. Thermal dynamics[J]. Applied Energy, 2023, 10(2): 1-12."
            r"\end{thebibliography}"
        )
        errors = pc._reference_errors(source, bib, path=self.tmp_path / "Bapmcm26311360.tex")
        self.assertTrue(any("book_miss" in e for e in errors), errors)
        self.assertTrue(any("book_isbn_miss" in e for e in errors), errors)
        self.assertTrue(any("book_zh_miss" in e for e in errors), errors)
        for ok_key in ("book_pp", "book_tilde", "book_colon", "book_zh_ok", "journal_ok"):
            self.assertFalse(any(ok_key in e for e in errors), errors)

    def test_apmcm_25_page_body_limit_with_appendices(self) -> None:
        pdf_47 = _make_apmcm_pdf(self, self.tmp_path / "ok_47.pdf", body_pages=25, appendix_pages=20, include_contents=True)
        source_with_toc = r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}\begin{document}\tableofcontents\section{Introduction}\end{document}"
        metrics_47: dict = {}
        warns_47: list[str] = []
        errs_47 = pc.check_apmcm_layout(pdf_47, source=source_with_toc, warnings=warns_47, metrics=metrics_47)
        self.assertEqual(errs_47, [], errs_47)
        self.assertEqual(metrics_47["total_pages"], 47)
        self.assertEqual(metrics_47["body_pages"], 25)
        self.assertEqual(metrics_47["appendix_start_page"], 28)
        self.assertEqual(metrics_47["contents_page"], 2)
        self.assertFalse(any("\\tableofcontents" in w for w in warns_47))

        pdf_48 = _make_apmcm_pdf(self, self.tmp_path / "too_long_48.pdf", body_pages=26, appendix_pages=20, include_contents=True)
        metrics_48: dict = {}
        errs_48 = pc.check_apmcm_layout(pdf_48, source=source_with_toc, metrics=metrics_48)
        self.assertTrue(any("26 pages" in e and "25-page" in e for e in errs_48), errs_48)
        self.assertEqual(metrics_48["total_pages"], 48)
        self.assertEqual(metrics_48["body_pages"], 26)
        self.assertEqual(metrics_48["appendix_start_page"], 29)

        source_no_toc = r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}\begin{document}\section{Introduction}\end{document}"
        warns_no_toc: list[str] = []
        errs_no_toc = pc.check_apmcm_layout(pdf_47, source=source_no_toc, warnings=warns_no_toc)
        self.assertEqual(errs_no_toc, [])
        self.assertTrue(any("\\tableofcontents" in w for w in warns_no_toc))

    def test_run_paper_check_and_cli_flags(self) -> None:
        tex = self.tmp_path / "Bapmcm26311360.tex"
        tex.write_text(
            r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}"
            r"\begin{document}\tableofcontents\section{Introduction}Analysis citing \cite{ref1}."
            r"\begin{thebibliography}{9}"
            r"\bibitem{ref1} Smith J. Thermal Modeling[M]. New York: Springer, 2020, pp. 12-45."
            r"\end{thebibliography}\section*{AI Usage Declaration}No AI tools were used.\end{document}",
            encoding="utf-8",
        )
        pdf = _make_apmcm_pdf(self, self.tmp_path / "Bapmcm26311360.pdf", body_pages=2, appendix_pages=1, include_contents=True)
        with mock.patch.object(pc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr="")):
            report = pc.run_paper_check(tex, pdf=pdf)
            self.assertEqual(report["status"], "PASS", report)
            self.assertEqual(report["errors"], [])
            self.assertEqual(report["warnings"], [])
            self.assertEqual(report["contest"], "apmcm")
            self.assertEqual(report["total_pages"], 5)
            self.assertEqual(report["body_pages"], 2)
            self.assertEqual(report["appendix_start_page"], 5)
            self.assertEqual(report["tex"], str(tex.resolve()))
            self.assertEqual(report["pdf"], str(pdf.resolve()))

            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc_flags = pc.main(["--tex", str(tex), "--pdf", str(pdf), "--contest", "apmcm", "--json"])
            self.assertEqual(rc_flags, 0)
            cli_payload = json.loads(buf.getvalue())
            self.assertEqual(cli_payload["status"], "PASS")
            self.assertEqual(cli_payload["contest"], "apmcm")
            self.assertEqual(cli_payload["total_pages"], 5)
            self.assertEqual(cli_payload["body_pages"], 2)
            self.assertEqual(cli_payload["appendix_start_page"], 5)

            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc_pos = pc.main([str(tex)])
            self.assertEqual(rc_pos, 0)
            self.assertEqual(json.loads(buf2.getvalue())["status"], "PASS")

        w36 = "Warning 36 in Bapmcm26311360.tex line 1: You should put a space in front of parenthesis.\n"
        with mock.patch.object(pc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=2, stdout=w36, stderr="")):
            b3, b4, b5 = io.StringIO(), io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(b3):
                self.assertEqual(pc.main(["--tex", str(tex), "--pdf", str(pdf), "--json"]), 0)
            self.assertEqual(json.loads(b3.getvalue())["status"], "WARN")
            with contextlib.redirect_stdout(b4):
                self.assertEqual(pc.main(["--tex", str(tex), "--pdf", str(pdf), "--strict", "--json"]), 1)
            self.assertEqual(json.loads(b4.getvalue())["status"], "FAIL")
            with contextlib.redirect_stderr(b5):
                self.assertEqual(pc.main([]), 2)

    def test_language_lint_allows_scientific_h_ids_and_catches_qimen_gates(self) -> None:
        from cumcm_lab.paper_strategy.language_lint import lint_language

        safe = (
            "Furnace Heat H1 and H5 exhibit lower variance across cooling regimes, "
            "while Hypothesis H2 and H3 are consistent with the residual diagnostics."
        )
        self.assertEqual(lint_language(safe), [])

        for leak in (
            "The team completed Human Gate H3 prior to drafting.",
            "Passed human gate: H2 verification.",
            "All H1-H6 checks are complete.",
            "已完成 H1—H6 门禁校验。",
            "已通过 H4 门禁并完成人工确认。",
            "门禁：H5 审核通过。",
        ):
            codes = {item["code"] for item in lint_language(leak)}
            self.assertIn("INTERNAL_PROCESS_LEAK", codes, f"Expected leak for: {leak}")

    def test_paper_visual_audit_max_body_pages(self) -> None:
        from cumcm_lab import paper_visual_audit as pva

        pdf_path = _make_apmcm_pdf(self, self.tmp_path / "body_limit.pdf", body_pages=2, appendix_pages=2, include_contents=True)
        pass_report = pva.run_visual_audit(pdf_path, self.tmp_path / "out_pass", dpi=72, max_body_pages=2)
        self.assertEqual(pass_report["status"], "PASS", pass_report["findings"])
        self.assertEqual(pass_report["page_count"], 6)
        self.assertEqual(pass_report["front_matter_pages"], 2)
        self.assertEqual(pass_report["appendix_start_page"], 5)
        self.assertEqual(pass_report["body_page_count"], 2)
        self.assertEqual(pass_report["max_body_pages"], 2)
        persisted = json.loads((self.tmp_path / "out_pass" / "visual-audit-report.json").read_text(encoding="utf-8"))
        self.assertEqual(persisted["body_page_count"], 2)
        self.assertEqual(persisted["appendix_start_page"], 5)
        self.assertEqual(persisted["front_matter_pages"], 2)
        self.assertEqual(persisted["max_body_pages"], 2)

        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc_fail = pva.main(["--pdf", str(pdf_path), "--out", str(self.tmp_path / "out_fail"), "--dpi", "72", "--max-body-pages", "1", "--json"])
        self.assertEqual(rc_fail, 1)
        fail_payload = json.loads(buf.getvalue())
        self.assertEqual(fail_payload["status"], "FAIL")
        self.assertTrue(any(f["code"] == "BODY_PAGE_LIMIT_EXCEEDED" and f["severity"] == "error" for f in fail_payload["findings"]), fail_payload["findings"])

    def test_apmcm_templates_include_page2_contents(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        tex_tpl = (repo_root / ".agents" / "skills" / "qimen-typesetter" / "assets" / "templates" / "apmcm.tex").read_text(encoding="utf-8")
        self.assertIn(r"\tableofcontents", tex_tpl)
        self.assertLess(tex_tpl.index(r"\label{abstract:end}"), tex_tpl.index(r"\tableofcontents"))
        self.assertLess(tex_tpl.index(r"\tableofcontents"), tex_tpl.index(r"\label{body:start}"))

        typ_tpl = (repo_root / ".agents" / "skills" / "qimen-typesetter" / "assets" / "templates" / "typst" / "apmcm" / "template.typ").read_text(encoding="utf-8")
        self.assertIn("outline(", typ_tpl)
        self.assertLess(typ_tpl.index("Keywords:"), typ_tpl.index("outline("))
        self.assertLess(typ_tpl.index("outline("), typ_tpl.rindex("body"))

    def test_apmcm_book_reference_accepts_latex_escaped_spaces(self) -> None:
        source = r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}\begin{document}See \cite{esc_sp,thin_sp,single_p}.\end{document}"
        bib = (
            r"\begin{thebibliography}{9}"
            r"\bibitem{esc_sp} Author A. Book One[M]. New York: Springer, 2020, pp.\ 12--45."
            r"\bibitem{thin_sp} Author B. Book Two[M]. London: Academic Press, 2021, pp.\,30--60."
            r"\bibitem{single_p} Author C. Book Three[M]. Berlin: Wiley, 2022, p.\,42."
            r"\end{thebibliography}"
        )
        self.assertEqual(pc._reference_errors(source, bib, path=self.tmp_path / "Bapmcm26311360.tex"), [])

    def test_sidecar_manifest_does_not_break_policy_memo_grounding(self) -> None:
        outputs_dir = self.tmp_path / "outputs"
        outputs_dir.mkdir()
        sidecar_manifest = {
            "manifest_version": 1,
            "project": str(self.tmp_path),
            "questions": {},
            "change_log": [{"step": 1}],
            "sidecar_artifacts": {
                "mode": "custom_sidecar",
                "tables": [{"path": "outputs/tables/q1.csv", "size_bytes": 4096, "row_count": 120, "min": 1.0, "max": 99.0}],
                "figures": [{"path": "figures/f1.png", "size_bytes": 81920}],
                "scripts": [{"path": "src/solve.py", "size_bytes": 2048}],
            },
        }
        (outputs_dir / "results-manifest.json").write_text(json.dumps(sidecar_manifest), encoding="utf-8")

        nums: list[float] = []
        pc._collect_manifest_numbers(sidecar_manifest, nums)
        self.assertEqual(nums, [])

        tex = self.tmp_path / "Bapmcm26311360.tex"
        tex.write_text(
            r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}"
            r"\begin{document}\tableofcontents"
            r"\section{Introduction}Analysis."
            r"\section{Policy Memorandum}"
            r"Set thermal threshold to 78.4 C, reducing peak drift by 14.2\% while monitoring sensor saturation."
            r"\section*{AI Usage Declaration}No AI tools were used."
            r"\end{document}",
            encoding="utf-8",
        )
        self.assertIsNone(pc._discover_results_manifest(tex))
        with mock.patch.object(pc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr="")):
            res = pc.run_paper_check(tex)
        self.assertEqual(res["status"], "PASS", res)

        hybrid = dict(sidecar_manifest, questions={"Q1": {"rmse": 0.42}})
        hybrid_nums: list[float] = []
        pc._collect_manifest_numbers(hybrid, hybrid_nums)
        self.assertEqual(hybrid_nums, [0.42])

    def test_multipage_toc_body_count_and_no_false_appendix(self) -> None:
        fitz = _require_pymupdf(self)
        from cumcm_lab import paper_visual_audit as pva

        def _build_two_page_toc_pdf(path: Path, *, body_pages: int, appendix_pages: int, split_lines: bool = False) -> Path:
            total = 1 + 2 + body_pages + appendix_pages
            app_start = 3 + body_pages + 1
            doc = fitz.open()
            try:
                p1 = doc.new_page(width=595.28, height=841.89)
                p1.insert_text((72, 80), "Problem Chosen: B    2026 APMCM    Team Control Number: 26311360", fontsize=11)
                p1.insert_text((72, 115), "Summary Sheet", fontsize=14)
                p1.insert_text((72, 145), "Summary", fontsize=12)
                p1.insert_text((72, 175), "Coupled thermal model validated on industrial runs.", fontsize=11)
                p1.insert_text((72, 210), "Keywords: thermal modeling; validation", fontsize=11)

                p2 = doc.new_page(width=595.28, height=841.89)
                p2.insert_text((72, 36), "Team #26311360", fontsize=10)
                p2.insert_text((420, 36), f"Page 2 of {total}", fontsize=10)
                p2.insert_text((72, 95), "Contents", fontsize=14)
                p2.insert_text((72, 125), "1. Introduction . . . . . . . . . . 4", fontsize=11)
                p2.insert_text((72, 148), "2. Modeling . . . . . . . . . . 6", fontsize=11)

                p3 = doc.new_page(width=595.28, height=841.89)
                p3.insert_text((72, 36), "Team #26311360", fontsize=10)
                p3.insert_text((420, 36), f"Page 3 of {total}", fontsize=10)
                lines = (["5 Conclusion", str(app_start - 2), "References", str(app_start - 1), "Appendices", str(app_start)] if split_lines else [f"5 Conclusion {app_start - 2}", f"References {app_start - 1}", f"Appendices {app_start}"])
                y = 95
                for ln in lines:
                    p3.insert_text((72, y), ln, fontsize=11)
                    y += 22

                page_num = 4
                for idx in range(1, body_pages + 1):
                    p = doc.new_page(width=595.28, height=841.89)
                    p.insert_text((72, 36), "Team #26311360", fontsize=10)
                    p.insert_text((420, 36), f"Page {page_num} of {total}", fontsize=10)
                    if idx == 1:
                        p.insert_text((72, 95), "1. Introduction", fontsize=13)
                        p.insert_text((72, 125), "Main body starts on Page 4 after the two-page table of contents.", fontsize=11)
                    elif idx == body_pages:
                        p.insert_text((72, 95), "References", fontsize=13)
                        p.insert_text((72, 125), "[1] Smith J. Heat Transfer[M]. NY: Springer, 2020, pp. 10-25.", fontsize=11)
                    else:
                        p.insert_text((72, 95), f"Section {idx}: Analysis", fontsize=12)
                        p.insert_text((72, 125), "Detailed model derivation and quantitative validation.", fontsize=11)
                    page_num += 1

                for idx in range(1, appendix_pages + 1):
                    p = doc.new_page(width=595.28, height=841.89)
                    p.insert_text((72, 36), "Team #26311360", fontsize=10)
                    p.insert_text((420, 36), f"Page {page_num} of {total}", fontsize=10)
                    if idx == 1:
                        p.insert_text((72, 95), "Appendices", fontsize=14)
                        p.insert_text((72, 125), "Appendix A: Solver Source Code", fontsize=12)
                    else:
                        p.insert_text((72, 95), f"Appendix Material {idx}", fontsize=12)
                    page_num += 1
                doc.save(path)
            finally:
                doc.close()
            return path

        for split_lines in (False, True):
            pdf_48 = _build_two_page_toc_pdf(self.tmp_path / f"toc2_48_{split_lines}.pdf", body_pages=25, appendix_pages=20, split_lines=split_lines)
            metrics: dict = {}
            errs = pc.check_apmcm_layout(pdf_48, metrics=metrics)
            self.assertEqual(errs, [], errs)
            self.assertEqual(metrics["front_matter_pages"], 3)
            self.assertEqual(metrics["appendix_start_page"], 29)
            self.assertEqual(metrics["body_pages"], 25)
            self.assertEqual(metrics["toc_pages"], [2, 3])

        pdf_short = _build_two_page_toc_pdf(self.tmp_path / "toc2_short.pdf", body_pages=2, appendix_pages=2, split_lines=False)
        va_pass = pva.run_visual_audit(pdf_short, self.tmp_path / "va_toc2_pass", dpi=72, max_body_pages=2)
        self.assertEqual(va_pass["status"], "PASS", va_pass["findings"])
        self.assertEqual(va_pass["front_matter_pages"], 3)
        self.assertEqual(va_pass["appendix_start_page"], 6)
        self.assertEqual(va_pass["body_page_count"], 2)

        va_fail = pva.run_visual_audit(pdf_short, self.tmp_path / "va_toc2_fail", dpi=72, max_body_pages=1)
        self.assertEqual(va_fail["status"], "FAIL")
        self.assertTrue(any(f["code"] == "BODY_PAGE_LIMIT_EXCEEDED" for f in va_fail["findings"]))

    def test_run_paper_check_max_body_pages_override_and_gbk_stdout(self) -> None:
        from cumcm_lab import paper_visual_audit as pva

        tex = self.tmp_path / "Bapmcm26311360.tex"
        tex.write_text(
            r"\documentclass{apmcmthesis}\baominghao{26311360}\tihao{B}"
            r"\begin{document}\section{Introduction}Body without TOC triggers warning.\end{document}",
            encoding="utf-8",
        )
        pdf = _make_apmcm_pdf(self, self.tmp_path / "Bapmcm26311360.pdf", body_pages=2, appendix_pages=1, include_contents=True)
        with mock.patch.object(pc.subprocess, "run", lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr="")):
            tight = pc.run_paper_check(tex, pdf=pdf, max_body_pages=1)
            self.assertEqual(tight["status"], "FAIL")
            self.assertTrue(any("1-page" in e for e in tight["errors"]), tight["errors"])

            class _GbkOnlyStream:
                encoding = "gbk"

                def __init__(self) -> None:
                    self.chunks: list[str] = []

                def write(self, s: str) -> int:
                    s.encode("gbk")
                    self.chunks.append(s)
                    return len(s)

                def flush(self) -> None:
                    pass

                def getvalue(self) -> str:
                    return "".join(self.chunks)

            gbk_out = _GbkOnlyStream()
            with mock.patch.object(pc.sys, "stdout", gbk_out):
                rc = pc.main(["--tex", str(tex), "--pdf", str(pdf), "--json"])
            self.assertEqual(rc, 0)
            parsed = json.loads(gbk_out.getvalue())
            self.assertEqual(parsed["status"], "WARN")
            self.assertTrue(any("⚠" in w for w in parsed["warnings"]))

            gbk_va = _GbkOnlyStream()
            with mock.patch.object(pva.sys, "stdout", gbk_va):
                rc_va = pva.main(["--pdf", str(pdf), "--out", str(self.tmp_path / "gbk_va"), "--dpi", "72", "--json"])
            self.assertEqual(rc_va, 0)
            self.assertEqual(json.loads(gbk_va.getvalue())["status"], "PASS")


if __name__ == "__main__":
    unittest.main()
