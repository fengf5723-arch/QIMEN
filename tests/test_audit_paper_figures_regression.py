from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace


REPO_ROOT = Path(__file__).resolve().parents[1]


class AuditPaperFiguresRegressionTests(unittest.TestCase):
    def test_not_run_question_insight_blocked_from_verified_ledger_and_abstract(self) -> None:
        from cumcm_lab.paper_strategy.abstract_factsheet import compose_abstract, fact_sheet_from_ledger
        from cumcm_lab.paper_strategy.claim_ledger import build_claim_ledger

        question = {
            "problem": "物资调度问题",
            "status": "NOT_RUN",
            "validation_status": "NOT_RUN",
            "source_experiment": "EXP-Q1-001",
            "selected_model": "ROBUST-LP",
            "conclusions": ["调度总成本降低"],
        }
        candidate = SimpleNamespace(
            source_insight_id="INS-01",
            canonical_ledger_written=False,
            raw_user_insight="在当前实验口径下采用 ROBUST-LP 进行建模",
            attribution=("USER_ORIGINATED",),
            provenance={"origin": "USER_ORIGINATED"},
            claim=SimpleNamespace(
                status="CANDIDATE",
                text="在本实验中 ROBUST-LP 提升稳定性",
                source_result_ids=("EXP-Q1-001",),
            ),
        )
        ledger = build_claim_ledger(
            "Q1",
            question,
            insight_claim_candidates=[(candidate, "analysis/insights/INS-01.json")],
        )
        verified_claims = [c for c in ledger["claims"] if c["verification_status"] == "verified"]
        self.assertEqual(verified_claims, [])
        sheet = fact_sheet_from_ledger(problem=question["problem"], ledger=ledger, question=question, question_id="Q1")
        composed = compose_abstract(sheet, technical=True)
        self.assertNotIn("在本实验中 ROBUST-LP 提升稳定性", composed)

    def test_revision_audit_clause_negation_section_counts_locked_occurrences_and_orphan_dot(self) -> None:
        from cumcm_lab.paper_strategy.revision_audit import audit_revision

        r1 = audit_revision(
            "问题一得到了启发式近似解。",
            "虽然数据预处理未见异常，但本文证明得到了全局最优解。",
            locked_limitations=[],
            locked_author_views=[],
        )
        self.assertFalse(r1.accepted)

        r2 = audit_revision(
            "## 问题一\n线性规划模型得到了全局最优解。\n\n## 问题二\n遗传算法得到了满意解。",
            "## 问题一\n线性规划模型得到了全局最优解。\n\n## 问题二\n遗传算法得到了全局最优解。",
            locked_limitations=[],
            locked_author_views=[],
        )
        self.assertFalse(r2.accepted)

        locked = ["当前结果仅适用于稳态工况"]
        r3 = audit_revision(
            "局限性：当前结果仅适用于稳态工况。",
            "局限性：当前结果仅适用于稳态工况。补充说明：当前结果仅适用于稳态工况不再成立。",
            locked_limitations=locked,
            locked_author_views=[],
        )
        self.assertFalse(r3.accepted)

        r4 = audit_revision(
            "参数 alpha = 1. % 保持不变。",
            "参数 alpha = 1. % 保持不变。",
            locked_limitations=[],
            locked_author_views=[],
        )
        self.assertIsInstance(r4.accepted, bool)

    def test_typeset_escape_special_chars_and_fatal_warnings_downgrade_level(self) -> None:
        from cumcm_lab.paper_agent.evidence_freshness import _escape_latex, render_ablation_table, review_subject
        from cumcm_lab.paper_agent.pipeline import classify_paper_level
        from cumcm_lab.paper_agent.typeset_formal import _escape_text, parse_typesetting_log

        escaped = _escape_text("脚本路径为 `C:\\work\\solve.py`，配置为 `{\"gap\": 0.01}`，价格 $5~10。")
        self.assertIn("\\textbackslash{}", escaped)
        self.assertIn("\\{", escaped)
        self.assertIn("\\}", escaped)
        self.assertIn("\\$", escaped)
        parsed_undef = parse_typesetting_log("LaTeX Warning: There were undefined references.\n")
        self.assertGreaterEqual(parsed_undef["fatal_count"], 1)

        escaped_cell = _escape_latex("x_{1} & $2")
        self.assertIn("\\$2", escaped_cell)
        ablation_res = render_ablation_table(
            {
                "experiment_records": [
                    {"experiment_id": "E0", "question_id": "Q1", "role": "baseline", "variant": "base_$1", "metric_name": "RMSE", "metric_value": 2.0, "split_protocol": "holdout"},
                    {"experiment_id": "E1", "question_id": "Q1", "role": "ablation", "variant": "x_{1} & $2", "metric_name": "RMSE", "metric_value": 1.5, "split_protocol": "holdout"},
                ]
            }
        )
        self.assertNotIn("$2", ablation_res["latex_booktabs"].replace("\\$2", ""))

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            (run_dir / "paper").mkdir(parents=True)
            (run_dir / "final" / "paper").mkdir(parents=True)
            (run_dir / "reviews").mkdir(parents=True)
            (run_dir / "paper" / "candidate.md").write_text("# 标题\n", encoding="utf-8")
            (run_dir / "paper" / "sections.json").write_text(json.dumps({"abstract": "测试"}), encoding="utf-8")
            (run_dir / "final" / "paper" / "final.docx").write_bytes(b"PK")
            (run_dir / "final" / "paper" / "final.pdf").write_bytes(b"%PDF-1.4\n")
            (run_dir / "paper" / "paper-fidelity.json").write_text(json.dumps({"ARGUMENT_READY": True}), encoding="utf-8")
            (run_dir / "paper" / "render-report.json").write_text(
                json.dumps(
                    {
                        "candidate_only": False,
                        "formal_typesetting": {
                            "status": "COMPILED_WITH_FATAL_WARNINGS",
                            "TYPESETTING_FATAL_WARNINGS": 1,
                            "warnings": {"fatal_warnings": ["LaTeX Warning: There were undefined references."]},
                        },
                    }
                ),
                encoding="utf-8",
            )
            rev = {
                "passed": True,
                "math_ok": True,
                "numeric_ok": True,
                "evidence_ok": True,
                "findings": [],
                "subject_snapshot": review_subject(run_dir),
            }
            (run_dir / "reviews" / "review.json").write_text(json.dumps(rev), encoding="utf-8")
            level = classify_paper_level(run_dir, "COMPLETED", {})
            self.assertNotEqual(level, "SUBMISSION_CANDIDATE")

    def test_ai_use_statement_after_references_and_unused_wording(self) -> None:
        from cumcm_lab.paper_strategy.ai_use_compliance import _statement, insert_statement_after_references

        unused = _statement([])
        self.assertIn("本参赛队未使用任何AI工具", unused)

        doc = "## 正文\n内容。\n\n## 参考文献\n[1] 文献。\n\n## 附录\n代码。\n"
        merged = insert_statement_after_references(doc, unused)
        self.assertLess(merged.index("## 参考文献"), merged.index("人工智能工具使用声明"))
        self.assertLess(merged.index("人工智能工具使用声明"), merged.index("## 附录"))

    def test_thesis_fenced_code_dedup_figures_consistency_gate_and_readonly_status(self) -> None:
        from PIL import Image
        from cumcm_lab.paper_agent.evidence_freshness import claim_context, digest, fingerprint
        from cumcm_lab.paper_agent.typeset_formal import _split_top_level_sections, markdown_to_latex
        from cumcm_lab.thesis.workflow import build, initialize, stage, status

        md_with_code = "## 模型实现\n```python\n## 代码内注释标题不应切分章节\nx = 1\n```\n"
        _, split_secs = _split_top_level_sections(md_with_code)
        self.assertEqual(len(split_secs), 1)
        tex_out = markdown_to_latex(md_with_code)
        self.assertIn("## 代码内注释标题不应切分章节", tex_out)

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "thesis_proj"
            initialize(proj, "engineering")
            fig_dir = proj / "assets"
            fig_dir.mkdir(parents=True, exist_ok=True)
            fig_path = fig_dir / "conv.png"
            Image.new("RGB", (800, 600), color=(255, 255, 255)).save(fig_path)
            prod_py = proj / "prod.py"
            ver_py = proj / "ver.py"
            prod_py.write_text("print(0.25)\n", encoding="utf-8")
            ver_py.write_text("print(0.2500)\n", encoding="utf-8")
            prod_sha = hashlib.sha256(prod_py.read_bytes()).hexdigest()
            ver_sha = hashlib.sha256(ver_py.read_bytes()).hexdigest()
            tpl_tex = proj / "school.tex"
            tpl_tex.write_text("\\documentclass{article}\n\\usepackage{graphicx}\n\\begin{document}\n{{TITLE}}\n{{BODY}}\n\\end{document}\n", encoding="utf-8")

            user_insight = "引入分段线性约束降低振荡"
            trace_row = {
                "idea_id": "I-01",
                "claim_id": "CLM-1",
                "paper_sentence_or_claim_id": "CLM-1",
                "source": "USER_ORIGINAL",
                "original_text": user_insight,
                "adoption_status": "ADOPTED_CORE",
                "reason": "消除非线性振荡",
                "paper_usage": "核心方法与实验结论",
                "evidence_status": "VERIFIED",
                "formalization": "建立分段线性规划模型求解调度出力",
                "claim": "在稳态负荷下分段线性模型将振荡幅值降至 0.25",
                "model_component_changed": "约束线性化模块",
                "mechanism": "消除非凸切换跳跃",
                "experiment_id": "EXP-1",
                "result": {"oscillation_drop": 0.25},
                "required_evidence": ["EXP-1"],
                "failure_or_limit": "仅适用于稳态负荷区间",
                "paper_section": "results",
            }
            pack = json.loads((proj / "materials.json").read_text(encoding="utf-8"))
            pack.update(
                {
                    "title": "电网弹性调度方法设计",
                    "user_insight": user_insight,
                    "research_nature": "design",
                    "problem_facts": {"objectives": ["降低调度振荡"], "conditions": ["稳态负荷"], "constraints": ["功率平衡约束"], "units": {}},
                    "formalization": {
                        "definitions": ["定义1：弹性裕度"],
                        "symbols": [],
                        "assumptions": [{"text": "负荷波动有界", "source": "实测曲线", "impact": "可行域非空", "scope": "稳态区间"}],
                        "mathematical_translation": "建立分段线性规划模型求解调度出力",
                        "design_basis": "满足实时调频响应时延约束",
                        "derivation": "",
                        "objective_function": "min c^T x",
                        "parameters": ["c = 1.0"],
                        "computational_convention": "双精度浮点",
                        "implementation": "基于单纯形求解器实现",
                    },
                    "idea_argument_trace": [trace_row],
                    "experiment_records": [{"experiment_id": "EXP-1", "claim_ids": ["CLM-1"], "status": "VERIFIED", "supports_claim": True, "result": {"oscillation_drop": 0.25}, "description": "基准测试"}],
                    "figures": [
                        {"id": "fig-dup", "figure_id": "fig-dup", "path": str(fig_path), "caption": "图1 收敛曲线", "paper_section": "results", "supports_claim": "CLM-1", "supports_idea": "I-01", "why_needed": "收敛", "data_source": "EXP-1", "verified": True},
                        {"id": "fig-dup", "figure_id": "fig-dup", "path": str(fig_path), "caption": "图2 重复图号", "paper_section": "results", "supports_claim": "CLM-1", "supports_idea": "I-01", "why_needed": "对比", "data_source": "EXP-1", "verified": True},
                    ],
                    "output_requirements": {"docx": True, "pdf": False},
                    "school_format": {"latex_template": str(tpl_tex), "requirements": []},
                }
            )
            ctx_sha = fingerprint(claim_context(pack, "CLM-1"))
            subj = {k: trace_row.get(k) for k in ("claim_id", "claim", "formalization", "failure_or_limit", "adoption_status")}
            trace_row["author_confirmation"] = {"source": "USER_ORIGINAL", "confirmed": True, "response": "Confirm", "subject_sha256": digest(subj), "context_sha256": ctx_sha}
            chk = {
                "id": "CHK-1",
                "claim_id": "CLM-1",
                "kind": "INDEPENDENT_IMPLEMENTATION",
                "independent": True,
                "verification_scope": "FINITE_NUMERICAL_CHECK",
                "result_pointer": ["oscillation_drop"],
                "status": "VERIFIED",
                "production_path": "prod:run",
                "verification_path": "ver:run",
                "production_file": str(prod_py),
                "verification_file": str(ver_py),
                "production_file_sha256": prod_sha,
                "verification_file_sha256": ver_sha,
                "production_source_sha256": prod_sha,
                "verification_source_sha256": ver_sha,
                "inputs": {"load": 1.0},
                "production_output": 0.25,
                "verification_output": 0.25,
                "tolerance": 1e-6,
                "context_sha256": ctx_sha,
            }
            chk["receipt_sha256"] = digest(chk)
            pack["scientific_checks"] = [chk]
            (proj / "materials.json").write_text(json.dumps(pack, ensure_ascii=False, indent=2), encoding="utf-8")

            build(proj, run_id="run01", render=True)
            run_dir = proj / "thesis-runs" / "run01"
            tex_text = (run_dir / "paper" / "main.tex").read_text(encoding="utf-8")
            self.assertEqual(tex_text.count("\\includegraphics"), 2)

            hist_dir = proj / "thesis-history"
            before_hist = sorted(hist_dir.glob("*.json")) if hist_dir.is_dir() else []
            st1 = status(proj)
            after_hist = sorted(hist_dir.glob("*.json")) if hist_dir.is_dir() else []
            self.assertEqual(len(before_hist), len(after_hist))
            self.assertFalse(st1["local_argument_ready"])
            with self.assertRaises(ValueError):
                stage(proj)

    def test_fidelity_handles_none_provenance_text_and_review_includes_formal_root(self) -> None:
        from cumcm_lab.paper_agent.equations import EquationRegistry
        from cumcm_lab.paper_agent.fidelity import argument_report
        from cumcm_lab.paper_agent.io import write_json, write_text
        from cumcm_lab.paper_agent.longform import assemble_longform
        from cumcm_lab.paper_agent.longform_generic import build_generic_longform
        from cumcm_lab.paper_agent.review import review_paper

        bad_sections = {"model": "内容", "_content_provenance": json.dumps([{"unit_id": "U1", "section": "model", "text": None, "source": "AI_FORMALIZATION", "pointer": "formal/x"}])}
        fid = argument_report(pack={}, original="", sections=bad_sections, figures=[], engineering_ready=True, source_roots={})
        self.assertFalse(fid["ARGUMENT_READY"])

        with tempfile.TemporaryDirectory() as tmp:
            run_dir = Path(tmp)
            pack = {"problem_code": "GENERIC_2026_A", "title": "物流配送路径优化", "problem_facts": {"objectives": ["降低总配送时延"]}}
            insight = {"raw_user_insight": "利用弧分解策略缩减搜索空间。"}
            formal = {"mathematical_translation": "将路径选择建模为集合划分整数规划", "algorithm_steps": ["生成候选路径池", "求解主问题"]}
            eqs = EquationRegistry()
            sections = build_generic_longform(insight=insight, formal=formal, numbers={}, equations=eqs, pack=pack)
            md = assemble_longform(sections, figures=[], pack=pack)
            write_json(run_dir / "inputs" / "project-pack.json", pack)
            write_json(run_dir / "insight" / "formalization.json", formal)
            write_text(run_dir / "paper" / "candidate.md", md)
            report = review_paper(run_dir, sections=sections, markdown=md, numbers={}, insight=insight, equations=eqs.to_dict(), literature={}, robustness={})
            mismatches = [f for f in report["findings"] if f.get("code") == "SOURCE_BINDING_MISMATCH"]
            self.assertEqual(mismatches, [])

    def test_export_bundle_groups_by_stem_and_runner_marks_qa_fail(self) -> None:
        from PIL import Image
        from cumcm_lab.figures.qa import inspect_export_bundle
        from cumcm_lab.figures.runner import render_from_spec
        from cumcm_lab.paper_strategy.claim_ledger import build_claim_ledger

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bad_svg, bad_pdf, bad_png = root / "fig1.svg", root / "fig1.pdf", root / "fig1.png"
            good_svg, good_pdf, good_png = root / "fig2.svg", root / "fig2.pdf", root / "fig2.png"
            bad_svg.write_text("<svg></svg>", encoding="utf-8")
            bad_pdf.write_bytes(b"not-a-pdf")
            Image.new("RGB", (100, 100), color=(255, 255, 255)).save(bad_png)
            good_svg.write_text("<svg><text>ok</text></svg>", encoding="utf-8")
            good_pdf.write_bytes(b"%PDF-1.4\n%%EOF\n")
            Image.new("RGB", (800, 800), color=(255, 255, 255)).save(good_png)

            combined = inspect_export_bundle([bad_svg, bad_pdf, bad_png, good_svg, good_pdf, good_png])
            self.assertFalse(combined.passed)
            proc = subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(REPO_ROOT / "scripts" / "check_figure_bundle.py"),
                    str(bad_svg),
                    str(bad_pdf),
                    str(bad_png),
                    str(good_svg),
                    str(good_pdf),
                    str(good_png),
                ],
                capture_output=True,
                text=True,
                env={**os.environ, "QIMEN_BUNDLE_ROOT": str(REPO_ROOT), "CUMCM_BUNDLE_ROOT": str(REPO_ROOT)},
                check=False,
            )
            self.assertEqual(proc.returncode, 1)

            proj = root / "fig_proj"
            (proj / "outputs" / "data").mkdir(parents=True)
            (proj / "outputs" / "specs").mkdir(parents=True)
            (proj / "paper" / "strategy").mkdir(parents=True)
            ledger = build_claim_ledger(
                "Q1",
                {"problem": "收敛测试", "status": "COMPLETED", "source_experiment": "EXP-Q1-001", "selected_method": "梯度法", "key_numbers": {"loss": 2.5}},
            )
            (proj / "paper" / "strategy" / "Q1-claim-ledger.json").write_text(json.dumps(ledger, ensure_ascii=False), encoding="utf-8")
            cid = ledger["claims"][0]["claim_id"]
            panel_json = proj / "outputs" / "data" / "panel.json"
            panel_json.write_text(
                json.dumps({"x": [1, 2, 3], "y": [10.0, 5.0, 2.5], "lower": [9.5, 4.5, 2.0], "upper": [10.5, 5.5, 3.0], "xlabel": "超长横轴标签溢出画布测试_" * 25, "ylabel": "Loss"}, ensure_ascii=False),
                encoding="utf-8",
            )
            panel_sha = hashlib.sha256(panel_json.read_bytes()).hexdigest()
            spec = {
                "schema_version": 1,
                "figure_id": "fig-qa-fail",
                "question_id": "Q1",
                "claim_ids": [cid],
                "core_conclusion": "损失随迭代步下降至 2.5",
                "reviewer_question": "收敛趋势是否平稳？",
                "why_figure": "展示收敛过程",
                "evidence_role": "conclusion",
                "modality": "trend_uncertainty",
                "backend": "matplotlib",
                "source_evidence": [{"source_id": "s1", "path": "outputs/data/panel.json", "sha256": panel_sha, "evidence_type": "panel_snapshot"}],
                "epistemic_boundary": {"allowed_claims": ["样本内收敛"], "required_qualifiers": ["给定步长"], "forbidden_claims": ["全局收敛"]},
                "panels": [{"panel_id": "p1", "question": "损失变化", "source_ids": ["s1"]}],
                "layout": {"profile": "single_column", "preset": "SINGLE", "width_mm": 85.0, "height_mm": 62.0, "minimum_text_pt": 7.0},
                "caption": {"lead": "损失变化", "methods": "重复统计", "limitations": "当前算例"},
                "qa": {"required_checks": ["object_qa", "bundle_qa"]},
                "status": "planned",
            }
            spec_path = proj / "outputs" / "specs" / "fig-qa-fail.json"
            spec_path.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
            res = render_from_spec(project=proj, spec_path=spec_path, panel_data_path=panel_json, output_directory=proj / "outputs" / "figs")
            self.assertFalse(res["automated_qa_passed"])
            rendered = json.loads(Path(res["rendered_spec"]).read_text(encoding="utf-8"))
            self.assertEqual(rendered["status"], "qa_fail")

    def test_number_lint_multidot_language_lint_negation_and_figure_consistency_bool(self) -> None:
        from cumcm_lab.figures.consistency import FigureConsistencyError, audit_formal_figure
        from cumcm_lab.paper_strategy.language_lint import lint_language
        from cumcm_lab.paper_strategy.number_lint import lint_text_numbers, source_number_ledger

        src_text = "实验环境采用 Python 3.11.5，详见第 2.1.1 节，样本容量为 100。"
        ledger = source_number_ledger({"env": src_text})
        num_rep = lint_text_numbers(src_text, ledger)
        self.assertEqual(num_rep["untraced_count"], 0)

        lang_findings = lint_language("受限于非凸搜索空间，该启发式算法不能保证全局最优。")
        self.assertEqual(lang_findings, [])

        ok_fig = audit_formal_figure(
            purpose="展示不同系统负载下的平均排队等待时间变化趋势",
            values=[12.5, 18.0],
            caption="图 1 峰值等待时间为 18.0",
        )
        self.assertIsInstance(ok_fig, dict)
        with self.assertRaises(FigureConsistencyError):
            audit_formal_figure(
                purpose="展示不同系统负载下的平均排队等待时间变化趋势",
                values=[12.5, 18.0],
                caption="误差上界不超过 1，峰值等待时间为 18.0",
                extra={"converged": True},
            )


if __name__ == "__main__":
    unittest.main()
