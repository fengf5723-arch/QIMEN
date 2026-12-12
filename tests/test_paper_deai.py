"""Tests for QIMEN deterministic anti-AI-ese style audit and zero-drift rewrite verification."""

from __future__ import annotations

import contextlib
import io
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock
from xml.sax.saxutils import escape

from cumcm_lab import cli
from cumcm_lab.paper_strategy.deai_audit import (
    DISCLAIMER,
    _sentence_metrics,
    audit_deai_text,
    render_deai_brief_markdown,
    run_paper_deai,
    verify_deai_rewrite,
)
from cumcm_lab.qimen_cli import main as qimen_main


AI_HEAVY_EN = r"""\documentclass{article}
\begin{document}
\section{Discussion}
In today's rapidly evolving landscape of mathematical modeling, it is worth noting that our comprehensive framework delves into the intricate interplay of scheduling constraints.
Notably, the proposed optimization method plays a pivotal role in seamlessly improving fleet allocation by 14.6\% with RMSE = 0.0412 in Table 2 \cite{smith2024}.
Furthermore, this multifaceted approach utilizes $J(\theta) = \sum_{i=1}^{N} (y_i - \hat{y}_i)^2$ to underscore the importance of robust dispatch.
Moreover, the proposed optimization method serves as a cornerstone that meticulously facilitates lower latency across all 24 depots.
Additionally, the proposed optimization method leverages synergy to pave the way for future studies as shown in \ref{fig:pareto}.
In conclusion, it is important to note that this framework demonstrates a remarkable potential.
\end{document}
"""

CLEAN_HUMAN_EN = r"""\documentclass{article}
\begin{document}
\section{Discussion}
Across the 24 depots in Table 2 \cite{smith2024}, the rolling-horizon schedule cuts allocation cost by 14.6\% and holds out-of-sample RMSE at 0.0412.
We minimize the squared-error objective $J(\theta) = \sum_{i=1}^{N} (y_i - \hat{y}_i)^2$ under hard capacity caps, because naive greedy dispatch violates late-evening shift windows.
Figure \ref{fig:pareto} contrasts the feasible trade-off curve against the fixed-target baseline.
When demand spikes above the 95th percentile, however, slack drops near zero; therefore our recommendation remains scoped to regimes matching historical variance.
\end{document}
"""

AI_HEAVY_ZH = """## 讨论与分析
在当今能源转型的大背景下，值得注意的是，本文作为一个综合性框架，扮演着至关重要的角色，全面助力区域微电网调度并为其提供了坚实的基础。
不难发现，该模型不仅显著提升了预测精度，而且同时实现了经济与低碳的生态闭环，展现出巨大的潜力。
首先，模型通过 $E_{total} = 128.4$ 兆瓦时约束运行；其次，求解误差控制在 3.25% 以内；再次，验证集涵盖 48 个样本（见表 1 与文献 [1]）；最后，结果具有深远的理论与现实意义。
综上所述，由此可见，该方案不可或缺且具有广阔的应用前景。
"""

CLEAN_HUMAN_ZH = """## 讨论与分析
在 48 个验证样本上，调度模型将总能耗约束在 $E_{total} = 128.4$ 兆瓦时，预测相对误差为 3.25%（见表 1 与文献 [1]）。
与固定阈值基线相比，分时电价约束解释了主要成本降幅。
当极端高温时段负荷超出历史分位时，备用机组仍会触发裕度告警，因此当前结论仅适用于常规气象区间。
"""


def _run_qimen(argv: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with mock.patch.object(sys, "argv", ["qimen", *argv]):
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            rc = qimen_main()
    return rc, stdout.getvalue(), stderr.getvalue()


def _write_minimal_docx(path: Path, paragraphs: list[str], table_rows: list[list[str]] | None = None) -> None:
    p_xml = "".join(f"<w:p><w:r><w:t>{escape(p)}</w:t></w:r></w:p>" for p in paragraphs)
    tbl_xml = ""
    if table_rows:
        rows_xml = "".join(
            "<w:tr>"
            + "".join(f"<w:tc><w:p><w:r><w:t>{escape(cell)}</w:t></w:r></w:p></w:tc>" for cell in row)
            + "</w:tr>"
            for row in table_rows
        )
        tbl_xml = f"<w:tbl>{rows_xml}</w:tbl>"
    doc_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{p_xml}{tbl_xml}</w:body></w:document>"
    )
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("word/document.xml", doc_xml)


class PaperDeaiAuditTests(unittest.TestCase):
    def test_numbers_stay_with_named_models(self) -> None:
        first = "基线模型的准确率为 82%"
        second = "改进模型的准确率为 96%"
        original = first + "，" + second + "。"
        reordered = second + "，" + first + "。"
        self.assertEqual(verify_deai_rewrite(original, reordered)["status"], "PASS")
        self.assertEqual(verify_deai_rewrite(original, original + "复测准确率为 99%。")["status"], "FAIL")
        for text in (original, "|模型|准确率|\n|---|---|\n|甲|82%|\n|乙|96%|",
                     "模型 & 准确率 \\\\\n甲 & 82\\% \\\\\n乙 & 96\\% \\\\"):
            with self.subTest(text=text):
                swapped = text.replace("82", "XX").replace("96", "82").replace("XX", "96")
                report = verify_deai_rewrite(text, swapped)
                self.assertEqual(report["status"], "FAIL")
                self.assertEqual(len(report["locks"]["numbers"]["binding_changes"]), 2)

    def test_flags_high_risk_english_and_passes_clean_rewrite_with_locks(self) -> None:
        before = audit_deai_text(AI_HEAVY_EN)
        self.assertEqual(before["language"], "en")
        self.assertGreaterEqual(before["style_risk_score"], 55.0)
        self.assertEqual(before["risk_band"], "HIGH")
        self.assertEqual(before["disclaimer"], DISCLAIMER)

        verified = verify_deai_rewrite(AI_HEAVY_EN, CLEAN_HUMAN_EN, max_risk_score=25.0)
        self.assertEqual(verified["status"], "PASS", verified)
        self.assertTrue(verified["all_scientific_locks_passed"])
        self.assertLess(verified["risk_after"], 20.0)
        self.assertLess(verified["delta_risk"], -35.0)
        for lock_name in ("numbers", "formulas", "citations", "crossrefs", "claims"):
            self.assertTrue(verified["locks"][lock_name]["locked"], lock_name)

    def test_flags_high_risk_chinese_and_passes_clean_rewrite(self) -> None:
        before = audit_deai_text(AI_HEAVY_ZH)
        self.assertEqual(before["language"], "zh")
        self.assertGreaterEqual(before["style_risk_score"], 55.0)
        self.assertEqual(before["risk_band"], "HIGH")

        verified = verify_deai_rewrite(AI_HEAVY_ZH, CLEAN_HUMAN_ZH, max_risk_score=25.0)
        self.assertEqual(verified["status"], "PASS", verified)
        self.assertTrue(verified["all_scientific_locks_passed"])
        self.assertGreaterEqual(verified["locks"]["numbers"]["before_count"], 2)
        self.assertGreaterEqual(verified["locks"]["citations"]["before_count"], 1)
        self.assertGreaterEqual(verified["locks"]["crossrefs"]["before_count"], 1)
        self.assertLess(verified["risk_after"], 20.0)

    def test_blocks_dropped_number_formula_citation_or_new_overclaim(self) -> None:
        # 1. Dropped/altered number (0.0412 -> 0.0399)
        bad_num = CLEAN_HUMAN_EN.replace("0.0412", "0.0399")
        res_num = verify_deai_rewrite(AI_HEAVY_EN, bad_num)
        self.assertEqual(res_num["status"], "FAIL")
        self.assertIn("LOCKED_NUMBER_DRIFT", [e["code"] for e in res_num["blocking_errors"]])

        # 2. Altered math formula
        bad_formula = CLEAN_HUMAN_EN.replace("(y_i - \\hat{y}_i)^2", "|y_i - \\hat{y}_i|")
        res_formula = verify_deai_rewrite(AI_HEAVY_EN, bad_formula)
        self.assertEqual(res_formula["status"], "FAIL")
        self.assertIn("LOCKED_FORMULA_DRIFT", [e["code"] for e in res_formula["blocking_errors"]])

        # 3. Dropped citation
        bad_cite = CLEAN_HUMAN_EN.replace(r"\cite{smith2024}", "")
        res_cite = verify_deai_rewrite(AI_HEAVY_EN, bad_cite)
        self.assertEqual(res_cite["status"], "FAIL")
        self.assertIn("LOCKED_CITATION_DRIFT", [e["code"] for e in res_cite["blocking_errors"]])

        # 4. Dropped cross-ref
        bad_xref = CLEAN_HUMAN_EN.replace(r"\ref{fig:pareto}", "the figure")
        res_xref = verify_deai_rewrite(AI_HEAVY_EN, bad_xref)
        self.assertEqual(res_xref["status"], "FAIL")
        self.assertIn("LOCKED_CROSSREF_DRIFT", [e["code"] for e in res_xref["blocking_errors"]])

        # 5. Introduced new overclaim during rewrite
        bad_claim = CLEAN_HUMAN_EN.replace(
            "cuts allocation cost by 14.6\\%",
            "achieves the globally optimal schedule and cuts allocation cost by 14.6\\%",
        )
        res_claim = verify_deai_rewrite(AI_HEAVY_EN, bad_claim)
        self.assertEqual(res_claim["status"], "FAIL")
        self.assertIn("NEW_OVERCLAIM_INTRODUCED", [e["code"] for e in res_claim["blocking_errors"]])

    def test_detects_colon_bullet_prose_and_low_burstiness(self) -> None:
        robotic = "\n".join(
            [
                "- **First Point**: The baseline solver processes twenty items every single hour.",
                "- **Second Point**: The routing engine updates twenty routes every single hour.",
                "- **Third Point**: The dispatch module checks twenty trucks every single hour.",
                "The fleet handles twenty loads in one shift.",
                "The depot stores twenty pallets in one shift.",
                "The driver logs twenty miles in one shift.",
                "The crew packs twenty crates in one shift.",
                "The dock clears twenty vans in one shift.",
            ]
        )
        report = audit_deai_text(robotic, language="en")
        codes = {f["code"] for f in report["findings"]}
        self.assertIn("COLON_BULLET_PROSE", codes)
        self.assertIn("LOW_SENTENCE_BURSTINESS", codes)

    def test_cli_paper_deai_audit_brief_and_strict_verify(self) -> None:
        parser = cli._parser()
        parsed = parser.parse_args(
            ["paper", "deai", "draft.tex", "--verify-against", "orig.tex", "--max-risk", "25", "--strict"]
        )
        self.assertEqual(parsed.domain, "paper")
        self.assertEqual(parsed.action, "deai")
        self.assertEqual(parsed.max_risk, 25.0)
        self.assertTrue(parsed.strict)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            orig = root / "draft.tex"
            polished = root / "polished.tex"
            brief = root / "deai-brief.md"
            out_json = root / "deai-report.json"
            orig.write_text(AI_HEAVY_EN, encoding="utf-8")
            polished.write_text(CLEAN_HUMAN_EN, encoding="utf-8")

            # Strict audit on AI-heavy draft must exit 1 (FAIL) and emit brief
            rc_fail, out_fail, _ = _run_qimen(
                ["paper", "deai", str(orig), "--emit-brief", str(brief), "--strict"]
            )
            self.assertEqual(rc_fail, 1)
            payload_fail = json.loads(out_fail)
            self.assertEqual(payload_fail["status"], "FAIL")
            self.assertTrue(brief.is_file())
            brief_text = brief.read_text(encoding="utf-8")
            self.assertIn("Hard Preservation Locks", brief_text)
            self.assertIn("--verify-against", brief_text)

            # Strict verification on clean zero-drift rewrite must exit 0 (PASS)
            rc_pass, out_pass, _ = _run_qimen(
                [
                    "paper",
                    "deai",
                    str(polished),
                    "--verify-against",
                    str(orig),
                    "--output",
                    str(out_json),
                    "--strict",
                ]
            )
            self.assertEqual(rc_pass, 0, out_pass)
            payload_pass = json.loads(out_pass)
            self.assertEqual(payload_pass["status"], "PASS")
            self.assertTrue(payload_pass["all_scientific_locks_passed"])
            self.assertTrue(out_json.is_file())

    def test_render_brief_clean_manuscript(self) -> None:
        report = audit_deai_text(CLEAN_HUMAN_EN)
        md = render_deai_brief_markdown(report, source_path="paper/main.tex")
        self.assertIn("Hard Preservation Locks", md)
        self.assertIn("Paragraph-Level Surgical Plan", md)
        self.assertIn("paper/main.tex", md)

    def test_fullwidth_semicolon_split_and_count(self) -> None:
        zh = "样本均值为十二点五；方差为三点四；极差为八点一。"
        metrics = _sentence_metrics(zh, "zh")
        self.assertEqual(metrics["sentence_count"], 3)
        self.assertEqual(metrics["semicolon_count"], 2)

    def test_expanded_chinese_rules_and_thesis_profile(self) -> None:
        with self.assertRaises(ValueError):
            audit_deai_text(CLEAN_HUMAN_ZH, profile="invalid")

        sample = "\n\n".join(
            [
                "其一，调度响应明显偏慢，其二，储能成本居高不下，这为后续研究奠定了坚实的基础。",
                "在时间维度上，算法收敛较慢；在空间维度上，节点压力偏高，具体表现为：负荷波动大；电压越限多；备用容量紧。",
                "这种现象折射出机制失衡，进而实现多目标协同优化。",
            ]
        )
        comp = audit_deai_text(sample, language="zh", profile="competition")
        comp_codes = {f["code"] for f in comp["findings"]}
        for expected in (
            "ZH_BUREAUCRATIC_ENUM",
            "ZH_PREPOSITIONAL_PARALLEL",
            "ZH_COLON_PARALLEL_CLAUSE",
            "ZH_MACRO_HOOK_OR_PUFFERY",
            "ZH_ACADEMIC_CLICHE",
        ):
            self.assertIn(expected, comp_codes)
        self.assertNotIn("ZH_THESIS_CONNECTOR_CLICHE", comp_codes)
        self.assertNotIn("ZH_DENSE_SEMICOLONS", comp_codes)

        thesis = audit_deai_text(sample, language="zh", profile="thesis")
        thesis_codes = {f["code"] for f in thesis["findings"]}
        self.assertIn("ZH_THESIS_CONNECTOR_CLICHE", thesis_codes)
        self.assertIn("ZH_DENSE_SEMICOLONS", thesis_codes)

    def test_thesis_nonstat_significant_context_awareness(self) -> None:
        no_stat = "试验结果表明，改进方法显著提升了系统运行稳定性，同时减少了人工干预。"
        with_stat = "回归检验表明，改进方法显著提升了系统运行稳定性（p < 0.05，95% CI 为 [0.12, 0.34]）。"

        r_no_stat = audit_deai_text(no_stat, language="zh", profile="thesis")
        r_with_stat = audit_deai_text(with_stat, language="zh", profile="thesis")

        self.assertIn("ZH_NONSTAT_SIGNIFICANT", {f["code"] for f in r_no_stat["findings"]})
        self.assertNotIn("ZH_NONSTAT_SIGNIFICANT", {f["code"] for f in r_with_stat["findings"]})

    def test_author_year_citation_drift_lock(self) -> None:
        orig_clean = "已有研究表明组织支持感影响员工建言，谭小宏 (2012) 与 Rhoades & Eisenberger (2002) 给出实证。"
        drift_et_al = "已有研究表明组织支持感影响员工建言，谭小宏等 (2012) 与 Rhoades & Eisenberger (2002) 给出实证。"
        res_drift = verify_deai_rewrite(orig_clean, drift_et_al)
        self.assertEqual(res_drift["status"], "FAIL")
        self.assertIn("LOCKED_CITATION_DRIFT", [e["code"] for e in res_drift["blocking_errors"]])

        drop_en = "已有研究表明组织支持感影响员工建言，谭小宏 (2012) 给出实证。"
        res_drop = verify_deai_rewrite(orig_clean, drop_en)
        self.assertEqual(res_drop["status"], "FAIL")
        self.assertIn("LOCKED_CITATION_DRIFT", [e["code"] for e in res_drop["blocking_errors"]])

    def test_surgical_paragraph_plan_and_brief(self) -> None:
        doc = "\n\n".join(
            [
                "在 48 个样本上，模型把相对误差控制在 3.25% 以内，与基线相比差异来自约束收紧。",
                "值得注意的是，该框架扮演着至关重要的角色，全面助力系统并为其提供了坚实的基础。",
            ]
        )
        report = audit_deai_text(doc, language="zh")
        self.assertEqual(report["locked_paragraphs"], 1)
        self.assertEqual(report["target_paragraphs"], 1)
        self.assertEqual(report["paragraph_plan"][0]["action"], "LOCKED")
        self.assertEqual(report["paragraph_plan"][1]["action"], "REWRITE_TARGET")

        brief = render_deai_brief_markdown(report, source_path="thesis.docx", profile="thesis")
        self.assertIn("## Paragraph-Level Surgical Plan", brief)
        self.assertIn("LOCKED (do not edit)", brief)
        self.assertIn("REWRITE_TARGET", brief)
        self.assertIn("--profile thesis", brief)

    def test_docx_audit_table_prose_and_cli_thesis_profile(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            orig_docx = root / "orig.docx"
            clean_docx = root / "clean.docx"
            bad_num_docx = root / "bad_num.docx"
            brief = root / "brief.md"

            _write_minimal_docx(
                orig_docx,
                paragraphs=[
                    "在 48 个样本上，基线模型将预测误差控制在 3.25% 以内，结果来自交叉验证。",
                    "这种现象折射出结构性失衡，进而实现多目标协同优化，亟须建立动态机制。",
                ],
                table_rows=[
                    ["指标", "机制说明"],
                    ["调度延迟", "在高峰时段表现为响应滞后；在低谷时段表现为资源闲置；折射出调度策略亟须优化且提升幅度达到 42.5%。"],
                ],
            )
            _write_minimal_docx(
                clean_docx,
                paragraphs=[
                    "在 48 个样本上，基线模型将预测误差控制在 3.25% 以内，结果来自交叉验证。",
                    "分时电价约束改变了峰谷负荷分配，从而把峰值需量压低到安全边界内。",
                ],
                table_rows=[
                    ["指标", "机制说明"],
                    ["调度延迟", "高峰响应滞后而低谷资源闲置，将调度策略改为分时段阈值后峰谷差降幅达到 42.5%。"],
                ],
            )
            _write_minimal_docx(
                bad_num_docx,
                paragraphs=[
                    "在 48 个样本上，基线模型将预测误差控制在 3.25% 以内，结果来自交叉验证。",
                    "分时电价约束改变了峰谷负荷分配，从而把峰值需量压低到安全边界内。",
                ],
                table_rows=[
                    ["指标", "机制说明"],
                    ["调度延迟", "高峰响应滞后而低谷资源闲置，峰谷差降幅达到 41.0%。"],
                ],
            )

            report = run_paper_deai(orig_docx, profile="thesis", emit_brief=brief)
            self.assertEqual(report["format"], "docx")
            self.assertEqual(report["profile"], "thesis")
            self.assertEqual(report["max_risk_score"], 20.0)
            self.assertTrue(any(f["category"] == "table_prose" for f in report["findings"]))
            brief_text = brief.read_text(encoding="utf-8")
            self.assertIn("LOCKED (do not edit)", brief_text)
            self.assertIn("Table-Cell Targets", brief_text)

            rc_pass, out_pass, _ = _run_qimen(
                ["paper", "deai", str(clean_docx), "--verify-against", str(orig_docx), "--profile", "thesis", "--strict"]
            )
            self.assertEqual(rc_pass, 0, out_pass)
            payload_pass = json.loads(out_pass)
            self.assertEqual(payload_pass["format"], "docx")
            self.assertEqual(payload_pass["profile"], "thesis")
            self.assertEqual(payload_pass["max_risk_score"], 20.0)
            self.assertEqual(payload_pass["status"], "PASS")

            # Dropping a number inside a .docx table cell must fail verification
            rc_fail, out_fail, _ = _run_qimen(
                ["paper", "deai", str(bad_num_docx), "--verify-against", str(orig_docx), "--profile", "thesis", "--strict"]
            )
            self.assertEqual(rc_fail, 1)
            payload_fail = json.loads(out_fail)
            self.assertIn("LOCKED_NUMBER_DRIFT", [e["code"] for e in payload_fail["blocking_errors"]])

            # Default competition threshold should resolve to 30.0
            comp_md = root / "comp.md"
            comp_md.write_text(CLEAN_HUMAN_ZH, encoding="utf-8")
            rc_comp, out_comp, _ = _run_qimen(["paper", "deai", str(comp_md)])
            self.assertEqual(rc_comp, 0, out_comp)
            payload_comp = json.loads(out_comp)
            self.assertEqual(payload_comp["profile"], "competition")
            self.assertEqual(payload_comp["max_risk_score"], 30.0)


if __name__ == "__main__":
    unittest.main()
