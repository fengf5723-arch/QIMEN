"""Preserve prose while binding only adjacent, numbered table captions."""
import unittest
import unicodedata
from cumcm_lab.paper_agent.typeset_formal import markdown_to_latex

TABLE = "| 方法 | 误差 |\n| --- | --- |\n| 基线 | 2 |"

class TableProseTests(unittest.TestCase):
    def test_prose_starting_with_biao_is_preserved(self):
        for text in ("表明该结论仅适用于当前样本。", "表中的结果尚未独立验证。", "表1 汇总结果，仍需外部验证。"):
            with self.subTest(text=text):
                self.assertIn(text, markdown_to_latex(text))
        rendered_units = markdown_to_latex("本文建立模型（见图1）：面积为 50 m²，误差 ≤ 0.05；结论可靠！")
        self.assertIn("本文建立模型（见图1）：面积为 50 m$^{2}$，误差 $\\le$ 0.05；结论可靠！", rendered_units)

    def test_prose_before_table_is_not_caption(self):
        text = "表明该结论仅适用于当前样本。"
        result = markdown_to_latex(text + "\n\n" + TABLE)
        self.assertIn(r"\par " + text, result)
        self.assertNotIn(r"\caption{" + text, result)

    def test_adjacent_numbered_caption(self):
        for caption in ("表1  已登记结果", "表 2：模型比较", "表三  灵敏度"):
            with self.subTest(caption=caption):
                result = markdown_to_latex(caption + "\n\n" + TABLE)
                title = {"表1  已登记结果": "已登记结果", "表 2：模型比较": "模型比较", "表三  灵敏度": "灵敏度"}[caption]
                self.assertEqual(result.count(title), 1)
                self.assertIn(r"\caption{" + title + "}", result)

    def test_caption_does_not_jump_over_prose(self):
        caption = "表1  已登记结果"
        result = markdown_to_latex(caption + "\n\n结果尚待验证。\n\n" + TABLE)
        self.assertIn(r"\par " + caption, result)
        self.assertNotIn(r"\caption{" + caption, result)

    def test_multiline_prose_is_not_duplicated_as_caption(self):
        text = "表1  已登记结果\n该比较仅为示例。"
        result = markdown_to_latex(text + "\n\n" + TABLE)
        self.assertEqual(result.count("表1  已登记结果"), 1)
        self.assertIn("该比较仅为示例。", result)

    def test_table_without_caption(self):
        self.assertIn(r"\begin{tabular}", markdown_to_latex(TABLE))


class PreviewFormulaTests(unittest.TestCase):
    """Render complete source math; parsing failure must not become a PDF PASS."""

    def _root(self, document):
        import os
        import tempfile
        import shutil
        from pathlib import Path
        directory = os.environ.get("QIMEN_PREVIEW_ARTIFACT_ROOT")
        if directory:
            Path(directory).mkdir(parents=True, exist_ok=True)
        root = Path(tempfile.mkdtemp(prefix="preview-formula-", dir=directory))
        if not directory:
            self.addCleanup(shutil.rmtree, root)
        (root / "paper").mkdir()
        (root / "paper/candidate.md").write_text(document, encoding="utf-8")
        return root

    def _render(self, document):
        import fitz
        from cumcm_lab.paper_agent.package import write_pdf_matplotlib
        root = self._root(document)
        original = (root / "paper/candidate.md").read_bytes()
        result = write_pdf_matplotlib(root, {"_section_contract": "{}"}, title="Preview regression")
        self.assertEqual(result["status"], "SUCCESS", result)
        self.assertEqual((root / "paper/candidate.md").read_bytes(), original)
        with fitz.open(result["path"]) as pdf:
            self.assertGreater(len(pdf), 0)
            text = "\n".join(page.get_text() for page in pdf)
        return root, text

    def test_complete_display_formula_renders(self):
        root, text = self._render("## Model\n\n$$x^{2} + y^{2}$$\n")
        compact = "".join(text.split())
        self.assertIn("x2+y2", compact)

    def test_multiline_long_formula_retains_all_terms(self):
        document = "## Model\n\n$$\n\\frac{123}{456} + x^{2}\n+ y^{2} + \\frac{789}{321}\n$$\n"
        root, text = self._render(document)
        compact = "".join(text.split())
        for token in ("123", "456", "x2", "y2", "789", "321"):
            self.assertIn(token, compact)
        self.assertEqual(compact.count("+"), 3)

    def test_inline_math_and_table_cells_remain_visible(self):
        root, text = self._render("## Results\n\nNorm is $x^{2}+y^{2}$.\n\n"
                                  "| Case | Value |\n| --- | --- |\n| A | 25 |\n| B | 100 |\n")
        compact = "".join(text.split())
        for token in ("Normisx2+y2.", "Case", "Value", "A", "25", "B", "100"):
            self.assertIn(token, compact)

    def test_invalid_math_fails_before_creating_preview(self):
        from cumcm_lab.paper_agent.package import write_pdf_matplotlib
        for formula in ("$$x+y", r"$$\frac{x}{ $$", r"$$x+\not_a_command{z}$$"):
            with self.subTest(formula=formula):
                root = self._root("## Model\n\n" + formula + "\n")
                with self.assertRaisesRegex(ValueError, "PREVIEW_MATH_(DELIMITER|PARSE)_ERROR"):
                    write_pdf_matplotlib(root, {"_section_contract": "{}"})
                self.assertFalse((root / "paper/final.pdf").exists())

    def test_legacy_empty_sections_keep_existing_page_slots(self):
        import fitz
        from cumcm_lab.paper_agent.package import write_pdf_matplotlib
        root = self._root("")
        result = write_pdf_matplotlib(root, {}, title="Legacy preview regression")
        self.assertEqual(result["status"], "SUCCESS", result)
        with fitz.open(result["path"]) as pdf:
            self.assertEqual(len(pdf), 6)

    def test_generic_cumcm_tex_numbers_sections_emits_keywords_and_equations(self):
        import tempfile
        from pathlib import Path
        from cumcm_lab.paper_agent.typeset_formal import write_cumcm_tex

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "paper").mkdir()
            (root / "paper/candidate.md").write_text(
                "## 摘要\n本文构建预测模型。\n"
                "## 问题重述\n问题描述。\n"
                "## 模型建立\n满足如下关系：\n\n$$y = ax + b$$\n\n（E1）\n"
                "## 图表解释\n![fig_1](figures/f1.png)\n\n图1：趋势对比\n"
                "## 参考文献\n[1] 文献A\n",
                encoding="utf-8",
            )
            tex_path = write_cumcm_tex(
                root,
                {"_section_contract": "{}"},
                {"equations": [{"id": "E1", "latex": "y = ax + b"}]},
                title="通用预测建模论文",
                competition_pack={"problem_type": "prediction", "problem_facts": {"objects": ["销量"]}},
            )
            tex = tex_path.read_text(encoding="utf-8")
            self.assertIn(r"\section*{摘要}", tex)
            self.assertIn(r"\par {\keywordfont 关键词：} 预测建模；销量；数学建模；模型求解", tex)
            self.assertIn(r"\section{问题重述}", tex)
            self.assertIn(r"\section{模型建立}", tex)
            self.assertIn(r"\section{图表解释}", tex)
            self.assertIn(r"\section*{参考文献}", tex)
            self.assertIn("\\begin{equation}\\label{E1}\\tag{E1}\ny = ax + b\n\\end{equation}", tex)
            self.assertNotIn("![fig", tex)

    def test_markdown_to_latex_handles_level4_heading_inline_formatting_and_adjacent_table(self):
        md = (
            "### 残差归因与尾部误差诊断\n"
            "- **评估序列总数**：`2`\n\n"
            "> **口径警告**：局部高相对误差不代表整体失效。\n\n"
            "#### 按真实量级分层的误差分解表\n"
            "| 量级分箱 | 样本数 |\n"
            "| --- | --- |\n"
            "| `tail_50pct` | 5 |\n"
        )
        latex = markdown_to_latex(md)
        self.assertIn(r"\subsection*{残差归因与尾部误差诊断}", latex)
        self.assertIn(r"\textbf{评估序列总数}：\texttt{2}", latex)
        self.assertIn(r"\par \textbf{口径警告}：局部高相对误差不代表整体失效。", latex)
        self.assertIn(r"\paragraph{按真实量级分层的误差分解表}", latex)
        self.assertIn(r"\begin{table}[htbp]", latex)
        self.assertIn(r"\texttt{tail\_50pct} & 5 \\", latex)

    def test_write_docx_handles_level4_heading_inline_formatting_adjacent_table_and_skips_raw_image_syntax(self):
        import tempfile
        from pathlib import Path
        from docx import Document
        from cumcm_lab.paper_agent.package import write_docx

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "paper").mkdir()
            md_path = root / "paper/candidate.md"
            md_path.write_text(
                "# 测试标题\n\n"
                "## 结果\n\n"
                "#### 按真实量级分层的误差分解表\n"
                "| 量级分箱 | 样本数 |\n"
                "| --- | --- |\n"
                "| `tail_50pct` | **5** |\n\n"
                "> **口径警告**：局部高相对误差不代表整体失效。\n\n"
                "## 图表解释\n\n"
                "![fig_1](figures/f1.png)\n\n"
                "图1：趋势对比\n",
                encoding="utf-8",
            )
            res = write_docx(root, {"_section_contract": "{}"}, md_path, figures=[], title="测试标题")
            self.assertEqual(res["status"], "SUCCESS")
            doc = Document(res["path"])
            para_texts = [p.text for p in doc.paragraphs]
            self.assertIn("按真实量级分层的误差分解表", para_texts)
            self.assertIn("口径警告：局部高相对误差不代表整体失效。", para_texts)
            self.assertNotIn("![fig_1](figures/f1.png)", para_texts)
            self.assertFalse(any("**" in t or "`" in t for t in para_texts))
            self.assertEqual(len(doc.tables), 1)
            self.assertEqual(doc.tables[0].cell(1, 0).text, "tail_50pct")
            self.assertEqual(doc.tables[0].cell(1, 1).text, "5")

            code_md = root / "paper/code_only.md"
            code_md.write_text(
                "## 摘要\n正文。\n\n"
                "## 附录：核心代码\n\n"
                "```python\n"
                "# 数据加载脚本\n"
                "def solve():\n"
                "    return 42\n\n"
                "### 阶段二：启发式局部搜索\n"
                "x = [1, 2, 3]\n"
                "```\n",
                encoding="utf-8",
            )
            code_res = write_docx(root, {"_section_contract": "{}"}, code_md, output_path=root / "paper/code.docx")
            self.assertEqual(code_res["status"], "SUCCESS")
            code_doc = Document(code_res["path"])
            self.assertEqual(code_doc.paragraphs[0].text, "code_only")
            self.assertFalse(any("```" in p.text for p in code_doc.paragraphs))
            self.assertFalse(
                any(p.style.name.startswith("Heading") and "阶段二" in p.text for p in code_doc.paragraphs)
            )

    def test_latex_special_escaping_and_undefined_ref_fatal_warnings(self):
        from cumcm_lab.paper_agent.evidence_freshness import _escape_latex
        from cumcm_lab.paper_agent.typeset_formal import markdown_to_latex, parse_typesetting_log

        md = (
            r"脚本路径为 `C:\work\solve_v1.py`，集合记作 {a, b}，单符号测试：价格 100$，波浪号 a~b，比例 50% & #1 _x ^2。"
            "\n\n"
            r"内联公式 $x_1 + y^2 \le 1$，"
            "\n\n"
            "$$a^2 + b^2 = c^2$$\n"
        )
        latex = markdown_to_latex(md)
        self.assertIn(r"\texttt{C:\textbackslash{}work\textbackslash{}solve\_v1.py}", latex)
        self.assertNotIn(r"\textbackslash\{\}", latex)
        self.assertIn(r"\{a, b\}", latex)
        self.assertIn(r"100\$", latex)
        self.assertIn(r"a\textasciitilde{}b", latex)
        self.assertIn("$x_1 + y^2 \\le 1$", latex)
        self.assertIn("\\[a^2 + b^2 = c^2\\]", latex)

        escaped_ev = _escape_latex(r"C:\work\{a,b} $1 ~ 50% & #1 _x ^2")
        self.assertIn(r"\textbackslash{}", escaped_ev)
        self.assertNotIn(r"\textbackslash\{\}", escaped_ev)
        self.assertIn(r"\{a,b\}", escaped_ev)
        self.assertIn(r"\$1", escaped_ev)
        self.assertIn(r"\textasciitilde{}", escaped_ev)

        parsed = parse_typesetting_log(
            "LaTeX Warning: Reference `fig:missing' on page 3 undefined on input line 42.\n"
            "LaTeX Warning: There were undefined references.\n"
        )
        self.assertGreaterEqual(parsed["fatal_count"], 1)
        self.assertEqual(parsed["nonfatal_count"], 0)


if __name__ == '__main__':
    unittest.main()
