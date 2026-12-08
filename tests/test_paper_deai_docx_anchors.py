"""Unit tests for DOCX/MD/TeX surface extraction, author-year locks, and paragraph segmentation."""

from __future__ import annotations

import io
import tempfile
import unittest
import zipfile
from pathlib import Path

from cumcm_lab.paper_strategy._deai_docx_and_anchors import (
    extract_author_year_citations,
    load_manuscript_surface,
    segment_paragraphs_with_locks,
)

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def _build_synthetic_docx(body_xml: str) -> bytes:
    doc_xml = (
        f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        f'<w:document xmlns:w="{W_NS}">'
        f"<w:body>{body_xml}</w:body>"
        f"</w:document>"
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("word/document.xml", doc_xml.encode("utf-8"))
    return buf.getvalue()


class DocxSurfaceAndTableTests(unittest.TestCase):
    def test_docx_filters_hidden_deleted_runs_and_extracts_table_prose_and_anchors(self) -> None:
        long_zh_cell = "本研究通过构建面板回归模型验证社会支持对心理韧性的跨期调节效应"
        long_en_cell = (
            "The rolling horizon dispatch schedule reduces peak allocation cost across "
            "twenty urban regional depots"
        )
        formula_cell = "$a + b + c + d + e + f + g + h + i + j + k + m = 0$"
        body_xml = f"""
        <w:p>
          <w:r><w:t xml:space="preserve">第一段正文引用了</w:t></w:r>
          <w:r><w:rPr><w:vanish/></w:rPr><w:t>隐藏批注内容</w:t></w:r>
          <w:r><w:rPr><w:vanish w:val="0"/></w:rPr><w:t>谭小宏（2012）</w:t></w:r>
          <w:r><w:rPr><w:vanish w:val="false"/></w:rPr><w:t>与</w:t></w:r>
          <w:r><w:rPr><w:vanish w:val="off"/></w:rPr><w:t>王芳（2020）</w:t></w:r>
          <w:r><w:rPr><w:strike/></w:rPr><w:t>已删除线旧字</w:t></w:r>
          <w:r><w:rPr><w:dstrike w:val="true"/></w:rPr><w:t>双删除线旧字</w:t></w:r>
          <w:r><w:rPr><w:webHidden/></w:rPr><w:t>网页隐藏</w:t></w:r>
          <w:r><w:instrText>TOC \\o "1-3"</w:instrText></w:r>
          <w:del><w:r><w:delText>修订删除文本</w:delText></w:r></w:del>
          <w:r><w:t>的结论。</w:t></w:r>
        </w:p>
        <w:p>
          <w:pPr><w:rPr><w:vanish/></w:rPr></w:pPr>
          <w:r><w:t>整段被隐藏的段落不应出现。</w:t></w:r>
        </w:p>
        <w:p>
          <w:r><w:t>第二段可见正文记录了 48 个样本。</w:t></w:r>
        </w:p>
        <w:tbl>
          <w:tr>
            <w:trPr><w:hidden/></w:trPr>
            <w:tc><w:p><w:r><w:t>隐藏表格行里的十八字长文本也不应当被审计扫描到</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:tcPr><w:vMerge w:val="restart"/></w:tcPr><w:p><w:r><w:t>14.6%</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>{long_zh_cell}</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:tcPr><w:vMerge/></w:tcPr><w:p/></w:tc>
            <w:tc><w:p><w:r><w:t>{long_en_cell}</w:t></w:r></w:p></w:tc>
          </w:tr>
          <w:tr>
            <w:tc><w:p><w:r><w:t>0.0412</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>{formula_cell}</w:t></w:r></w:p></w:tc>
          </w:tr>
        </w:tbl>
        """
        with tempfile.TemporaryDirectory() as tmp:
            docx_path = Path(tmp) / "Sample.DOCX"
            docx_path.write_bytes(_build_synthetic_docx(body_xml))
            surface = load_manuscript_surface(docx_path)

        self.assertEqual(surface["format"], "docx")
        self.assertEqual(
            surface["text"],
            "第一段正文引用了谭小宏（2012）与王芳（2020）的结论。\n\n第二段可见正文记录了 48 个样本。",
        )
        for hidden_marker in ("隐藏批注", "已删除线", "双删除线", "网页隐藏", "TOC", "修订删除", "整段被隐藏", "隐藏表格行"):
            self.assertNotIn(hidden_marker, surface["text"])
            self.assertNotIn(hidden_marker, surface["anchor_text"])

        # Short numbers inside visible table cells remain in anchor_text for lock checks
        self.assertIn("14.6%", surface["anchor_text"])
        self.assertIn("0.0412", surface["anchor_text"])

        # Only prose table cells (>= 18 CJK or >= 12 Latin words, non-formula) appear in table_cells
        cell_texts = [c["text"] for c in surface["table_cells"]]
        self.assertEqual(cell_texts, [long_zh_cell, long_en_cell])
        self.assertTrue(all(c["source"] == "docx_table" for c in surface["table_cells"]))
        self.assertTrue(all(isinstance(c["line"], int) and c["line"] >= 1 for c in surface["table_cells"]))

    def test_markdown_and_tex_table_cells_and_fallback_suffix(self) -> None:
        md_content = "\n".join(
            [
                "# 实验对比",
                "| 方案 | 误差 | 结论摘要 |",
                "| :--- | :---: | :--- |",
                "| A1 | 3.25% | 该策略通过多期动态约束显著降低了极端高峰期的系统缺口成本 |",
                "| B2 | 12.4 | 短句说明 |",
                "```markdown",
                "| 代码块内假表格 | 99.9% | 这段位于代码块内的超长模拟句子不应被当作表格单元提取 |",
                "```",
            ]
        )
        tex_content = "\n".join(
            [
                r"\begin{table}[htbp]",
                r"\begin{tabularx}{\textwidth}{l p{8cm}}",
                r"\toprule",
                r"方法 & \textbf{主要发现} \\",
                r"Baseline & 0.0412 \\",
                r"Ours & \emph{实验表明分层调度机制能够在高峰负荷情景下稳定压缩整体运行偏差} \\",
                r"\bottomrule",
                r"\end{tabularx}",
                r"\end{table}",
                r"\begin{longtable}{ll}",
                r"Col1 & 长期跟踪实验验证了跨区调度策略在极端寒潮情景下仍能维持供给稳定 \\",
                r"\end{longtable}",
            ]
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            md_path = root / "notes.MD"
            tex_path = root / "paper.tex"
            txt_path = root / "readme.txt"
            md_path.write_text(md_content, encoding="utf-8")
            tex_path.write_text(tex_content, encoding="utf-8")
            txt_path.write_bytes(b"Plain UTF-8 fallback \xff text.")

            md_surface = load_manuscript_surface(md_path)
            tex_surface = load_manuscript_surface(tex_path)
            txt_surface = load_manuscript_surface(txt_path)

        self.assertEqual(md_surface["format"], "md")
        self.assertEqual(md_surface["text"], md_content)
        self.assertEqual(md_surface["anchor_text"], md_content)
        self.assertEqual(len(md_surface["table_cells"]), 1)
        self.assertEqual(md_surface["table_cells"][0]["line"], 4)
        self.assertEqual(md_surface["table_cells"][0]["source"], "md_table")

        self.assertEqual(tex_surface["format"], "tex")
        self.assertEqual(tex_surface["text"], tex_content)
        self.assertEqual(tex_surface["anchor_text"], tex_content)
        self.assertEqual(len(tex_surface["table_cells"]), 2)
        self.assertEqual(tex_surface["table_cells"][0]["line"], 6)
        self.assertEqual(tex_surface["table_cells"][0]["source"], "tex_table")
        self.assertIn("实验表明分层调度机制", tex_surface["table_cells"][0]["text"])
        self.assertEqual(tex_surface["table_cells"][1]["line"], 11)
        self.assertEqual(tex_surface["table_cells"][1]["source"], "tex_table")

        self.assertEqual(txt_surface["format"], "md")
        self.assertIn("\ufffd", txt_surface["text"])


class AuthorYearCitationTests(unittest.TestCase):
    def test_chinese_and_english_author_year_normalization_and_exclusions(self) -> None:
        prose = (
            "据谭小宏（2012），如王芳(2020a)指出，单人作者不同于见谭小宏等（2012），"
            "按张伟与李敏（2019）的结果亦如此。"
            "在样本（2020）、截至（2021）、统计数据（2022）、基线模型（2023）、国家标准（2019）"
            "以及第一阶段（2020）等非作者词中不应提取引用。"
            "Meanwhile, Rhoades and Eisenberger (2002) matches Rhoades & Eisenberger (2002), "
            "while Smith   et   al. (2024b) differs from Smith (2024). "
            "Do not extract Table (2020), Figure (2021), Section (2022), Model (2023), "
            "May (2020), China (2021), ISO (2022), IEEE (2023), or Dataset (2024)."
        )
        extracted = extract_author_year_citations(prose)
        self.assertEqual(
            extracted,
            [
                "author_year:谭小宏(2012)",
                "author_year:王芳(2020a)",
                "author_year:谭小宏等(2012)",
                "author_year:张伟与李敏(2019)",
                "author_year:Rhoades & Eisenberger(2002)",
                "author_year:Rhoades & Eisenberger(2002)",
                "author_year:Smith et al.(2024b)",
                "author_year:Smith(2024)",
            ],
        )
        self.assertNotEqual("author_year:谭小宏(2012)", "author_year:谭小宏等(2012)")


class ParagraphSegmentationTests(unittest.TestCase):
    def test_segments_locked_vs_rewrite_target_with_line_offset(self) -> None:
        prose = "\n".join(
            [
                "# 一级标题",
                "第一段首行直接陈述实验观测到的样本均值与置信区间。",
                "第一段次行补充说明约束边界。",
                "",
                "| 列A | 列B |",
                "| --- | --- |",
                r"\section{方法}",
                r"\begin{table}",
                r"\caption{参数汇总}",
                r"\label{tab:params}",
                "第二段出现了AI套话，因此应当被标记为待改写目标段落。",
                r"\end{table}",
            ]
        )
        findings = [
            {"line": 21, "code": "ZH_BUZZWORD_CLICHE", "weight": 2.2, "category": "cliche_lexicon"},
            {"line": 21, "code": "ZH_FILLER_OPENER", "weight": 2.0, "category": "filler_opener"},
            # Table prose finding on line 12 must not contaminate body paragraph 1
            {"line": 12, "code": "ZH_ACADEMIC_CLICHE", "weight": 2.0, "category": "table_prose"},
        ]
        plan = segment_paragraphs_with_locks(prose, findings, line_offset=10)
        self.assertEqual(len(plan), 2)

        p1, p2 = plan
        self.assertEqual(p1["paragraph_index"], 1)
        self.assertEqual(p1["start_line"], 12)
        self.assertEqual(p1["end_line"], 13)
        self.assertEqual(p1["finding_codes"], [])
        self.assertEqual(p1["weight_sum"], 0.0)
        self.assertEqual(p1["action"], "LOCKED")
        self.assertLessEqual(len(p1["preview"]), 60)
        self.assertGreater(p1["unit_count"], 20)

        self.assertEqual(p2["paragraph_index"], 2)
        self.assertEqual(p2["start_line"], 21)
        self.assertEqual(p2["end_line"], 21)
        self.assertEqual(p2["finding_codes"], ["ZH_BUZZWORD_CLICHE", "ZH_FILLER_OPENER"])
        self.assertEqual(p2["weight_sum"], 4.2)
        self.assertEqual(p2["action"], "REWRITE_TARGET")


if __name__ == "__main__":
    unittest.main()
