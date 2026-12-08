"""The standalone MathorCup template must define the font macros it uses."""

from __future__ import annotations

import unittest
import tempfile
from pathlib import Path


TEMPLATE = (
    Path(__file__).resolve().parents[1]
    / ".agents" / "skills" / "qimen-typesetter" / "assets" / "templates" / "mathorcup.tex"
)


class MathorCupTemplateTests(unittest.TestCase):
    def test_generated_paper_selects_mathorcup_template(self) -> None:
        from cumcm_lab.paper_agent.typeset_formal import write_cumcm_tex

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'paper').mkdir()
            (root / 'paper/candidate.md').write_text(
                '## 摘要\n实际摘要内容。\n## 问题重述\n实际问题内容。\n', encoding='utf-8')
            path = write_cumcm_tex(
                root, {'_section_contract': True, 'keywords': '测试；验证'}, {},
                title='测试论文', competition_pack={'contest': 'MathorCup', 'problem_code': 'B'},
            )
            text = path.read_text(encoding='utf-8')
            self.assertIn(r'\usepackage{qimen-paper}', text)
            self.assertIn(r'\newcommand{\papertrack}{B}', text)
            self.assertIn('实际摘要内容', text)
            self.assertIn('实际问题内容', text)
            self.assertNotIn('摘要正文占位', text)
            self.assertTrue((path.parent / 'qimen-paper.sty').is_file())

    def test_font_macros_are_defined_without_the_cumcm_class(self) -> None:
        text = TEMPLATE.read_text(encoding="utf-8")
        for macro in ("titlefont", "sectiontitlefont", "bodyfont", "keywordfont"):
            self.assertIn(f"\\providecommand{{\\{macro}}}", text)
        self.assertNotIn("\\documentclass{qimen-cumcm}", text)

    def test_team_number_and_track_placeholders_remain_visible(self) -> None:
        text = TEMPLATE.read_text(encoding="utf-8")
        # qimen-paper.sty already \providecommand's \teamnumber, so the template
        # must \renewcommand it. \newcommand would fail at compile time.
        self.assertIn("\\renewcommand{\\teamnumber}{MC0000}", text)
        self.assertIn("\\newcommand{\\papertrack}{A}", text)

    def test_header_is_gone_and_official_bibliography_is_in_the_template(self) -> None:
        sty = TEMPLATE.with_name("qimen-paper.sty").read_text(encoding="utf-8")
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertNotIn("\\fancyhead", sty)
        self.assertIn("\\renewcommand{\\headrulewidth}{0pt}", sty)
        self.assertIn("\\fancyfoot[C]{\\thepage}", sty)
        self.assertNotIn("\\bibliography{references}", text)
        self.assertIn("\\begin{thebibliography}", text)
        self.assertIn("出版地：出版社，出版年", text)
        self.assertIn("卷期号：起止页码，出版年", text)
        self.assertIn("访问时间（年月日）", text)
        self.assertIn("工具名称，版本/型号，开发机构/公司，使用日期", text)
        self.assertIn("\\section*{AI 工具使用声明}", text)
        self.assertLess(text.index("\\end{thebibliography}"), text.index("AI 工具使用声明"))
        self.assertLess(text.index("AI 工具使用声明"), text.index("\\section*{附录}"))

    def test_template_packages_and_markdown_to_latex_conversions(self) -> None:
        from cumcm_lab.paper_agent.typeset_formal import export_markdown_bundle, markdown_to_latex

        sty = TEMPLATE.with_name("qimen-paper.sty").read_text(encoding="utf-8")
        text = TEMPLATE.read_text(encoding="utf-8")
        self.assertIn("\\RequirePackage{enumitem}", sty)
        self.assertIn("\\RequirePackage{multirow}", sty)
        self.assertIn("enumitem", text)
        self.assertIn("multirow", text)

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            fig = root / "fig1.pdf"
            fig.write_bytes(b"%PDF-1.4\n")
            md = (
                "### 3.1 子节标题\n\n"
                "#### 3.1.1 三级标题\n\n"
                "带圈数字 ①100 与 ②200。\n\n"
                "1. 第一步\n2. 第二步\n\n"
                "![图 1：测试图](fig1.png)\n\n"
                "```python\ndef f(x):\n    return x + 1\n```\n"
            )
            latex = markdown_to_latex(md, base_dir=root)
            self.assertIn(r"\subsection{子节标题}", latex)
            self.assertIn(r"\subsubsection{三级标题}", latex)
            self.assertIn("(1)100", latex)
            self.assertIn("(2)200", latex)
            self.assertIn(r"\begin{enumerate}", latex)
            self.assertIn(r"\includegraphics[width=0.88\textwidth,keepaspectratio]{fig1.pdf}", latex)
            self.assertIn(r"\begin{lstlisting}", latex)

            from zipfile import ZipFile
            from PIL import Image

            src_dir = root / "source" / "paper"
            src_dir.mkdir(parents=True, exist_ok=True)
            parent_fig = root / "source" / "figures" / "result.png"
            parent_fig.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (60, 40), (20, 120, 200)).save(parent_fig)
            outside_target = root / "other" / "figures" / "result.png"
            outside_target.parent.mkdir(parents=True, exist_ok=True)
            outside_target.write_bytes(b"EXISTING_UNRELATED_FIGURE")
            out_dir = root / "other" / "export"

            paper_md = src_dir / "论文.md"
            paper_md.write_text(
                "# 测试标题\n\n## 摘要\n摘要正文。\n\n**关键词**：优化；指派\n\n"
                "## 一、问题重述\n" + md.replace("fig1.png", "../figures/result.png")
                + "\n## 参考文献\n[1] First author. First title.\n    Journal, 2025, 12: 34-56.\n\n"
                "[2] Second author. Second title. Journal, 2026.\n"
                "## 附录\n```python\n## 数据处理\nx = 1\n```\n",
                encoding="utf-8",
            )
            bundle = export_markdown_bundle(paper_md, out_dir, compile_pdf=False)
            self.assertTrue(Path(bundle["tex"]).is_file())
            self.assertTrue(Path(bundle["docx"]).is_file())
            self.assertEqual(outside_target.read_bytes(), b"EXISTING_UNRELATED_FIGURE")
            self.assertTrue((out_dir / "figures" / "result.png").is_file())
            self.assertTrue(bundle["docx_report"]["embedded_figures"])
            with ZipFile(bundle["docx"]) as zf:
                self.assertTrue(any(n.startswith("word/media/") for n in zf.namelist()))
                doc_xml = zf.read("word/document.xml").decode("utf-8")
                self.assertGreater(doc_xml.count("<w:drawing>"), 0)
                self.assertIn("测试图", doc_xml)
            tex_out = Path(bundle["tex"]).read_text(encoding="utf-8")
            self.assertIn(r"\section{问题重述}", tex_out)
            self.assertIn(r"\includegraphics[width=0.88\textwidth,keepaspectratio]{figures/result.png}", tex_out)
            bib_lines = [ln for ln in tex_out.splitlines() if ln.startswith(r"\bibitem")]
            self.assertEqual(len(bib_lines), 2, bib_lines)
            self.assertIn("Journal, 2025", bib_lines[0])
            self.assertNotIn(r"\section{数据处理}", tex_out)
            self.assertIn(r"\begin{lstlisting}", tex_out)
            self.assertIn("## 数据处理", tex_out)
            self.assertIn(src_dir.resolve().as_posix(), tex_out)

            from cumcm_lab import paper_check

            q1_fig = root / "source" / "q1" / "result.png"
            q2_fig = root / "source" / "q2" / "result.png"
            q1_fig.parent.mkdir(parents=True, exist_ok=True)
            q2_fig.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (20, 20), (255, 0, 0)).save(q1_fig)
            Image.new("RGB", (20, 20), (0, 0, 255)).save(q2_fig)
            check_md = src_dir / "合规导出测试.md"
            check_md.write_text(
                "## 摘要\n本文建立了优化模型。\n\n**关键词**：混合整数规划；生产调度\n\n"
                "## 一、模型建立与求解\n如表 1、图 1 与图 2 所示，结合文献 [1] 求解。\n\n"
                "| 指标 | 数值 |\n| --- | --- |\n| 完工时间 | 120 |\n\n"
                "![图 1：问题一结果](../q1/result.png)\n\n"
                "![图 2：问题二结果](../q2/result.png)\n\n"
                "## 二、参考文献\n[1] 张三. 调度算法研究[J]. 自动化学报, 2024, 50(2): 100-110.\n\n"
                "## 三、AI工具使用声明\n本参赛队未使用任何AI工具。\n\n"
                "## 四、附录：求解代码\n```python\n# 附录内部脚本标题\nx = 1\n```\n",
                encoding="utf-8",
            )
            out_check = root / "other" / "check_export"
            check_bundle = export_markdown_bundle(
                check_md, out_check, team_number="MC123456", compile_pdf=False
            )
            check_tex_path = Path(check_bundle["tex"])
            check_tex = check_tex_path.read_text(encoding="utf-8")
            self.assertIn(r"\newcommand{\papertitle}{合规导出测试}", check_tex)
            self.assertNotIn("附录内部脚本标题}", check_tex)
            self.assertEqual(len(list((out_check / "figures").glob("*.png"))), 2)
            self.assertEqual(paper_check.check_source(check_tex), [])
            self.assertEqual(
                paper_check._reference_errors(
                    check_tex, paper_check._bibliography_text(check_tex_path, check_tex)
                ),
                [],
            )
            ai_errs, _ = paper_check.check_ai_declaration(check_tex)
            self.assertEqual(ai_errs, [])


if __name__ == "__main__":
    unittest.main()
