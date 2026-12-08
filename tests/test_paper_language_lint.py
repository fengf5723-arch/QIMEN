from __future__ import annotations

import unittest

from cumcm_lab.paper_strategy.language_lint import lint_language


class PaperLanguageLintTests(unittest.TestCase):
    def test_template_and_causal_language_are_found_without_ai_score(self) -> None:
        codes = {item["code"] for item in lint_language("本文创新性地处理并导致结果显著提高，具有重要意义。")}
        self.assertIn("INNOVATION_CLICHE", codes)
        self.assertIn("CAUSAL_UPGRADE", codes)
        self.assertIn("UNSUPPORTED_IMPROVEMENT", codes)
        english = {item["code"] for item in lint_language("This novel groundbreaking method is an excellent significant improvement.")}
        self.assertIn("INNOVATION_CLICHE", english)

    def test_exact_solver_optimality_and_mechanism_causal_statements_are_allowed(self) -> None:
        certified = (
            "调用 HiGHS 整数规划求解器在 216 组候选时间点上精确求解（MIP Gap = 0.00%），"
            "获得了该混合整数线性规划模型的全局最优解。"
            "若忽略保洁员的跨单通行时间约束，会造成时刻冲突并导致部分长耗时订单延迟。"
        )
        self.assertEqual(lint_language(certified), [])
        unsubstantiated = "我们的算法一定能得到全局最优，并决定了整个行业的发展。"
        codes = {item["code"] for item in lint_language(unsubstantiated)}
        self.assertIn("OPTIMALITY_UPGRADE", codes)
        self.assertIn("CAUSAL_UPGRADE", codes)

        for text, expected_code in (
            ("HiGHS达到时间上限，未证明最优性，我们仍宣称得到全局最优解。", "OPTIMALITY_UPGRADE"),
            ("本研究没有使用整数规划，却宣称算法得到全局最优解。", "OPTIMALITY_UPGRADE"),
            ("求解器返回 MIP Gap = 0.5%，因此得到全局最优解。", "OPTIMALITY_UPGRADE"),
            ("求解器返回 Gap = 0.01，因此得到全局最优解。", "OPTIMALITY_UPGRADE"),
            ("最优性间隙为0.2，该方案为全局最优。", "OPTIMALITY_UPGRADE"),
            ("采用分支定界，间隙为12%，获得全局最优解。", "OPTIMALITY_UPGRADE"),
            ("问题一通过分支定界求得 MIP Gap = 0.00%；问题二改用遗传算法，同样求得全局最优解。", "OPTIMALITY_UPGRADE"),
            ("虽然小规模算例验证了零间隙，但大规模下粒子群算法仍宣称获得全局最优解。", "OPTIMALITY_UPGRADE"),
            ("样本误差之间存在相关性，因此误差造成疾病。", "CAUSAL_UPGRADE"),
            ("模型引入了容量约束，因此气温升高直接导致订单违约率翻倍。", "CAUSAL_UPGRADE"),
        ):
            with self.subTest(text=text):
                found = {item["code"] for item in lint_language(text)}
                self.assertIn(expected_code, found)

    def test_negated_optimality_disclaimers_and_relative_lint_language_files(self) -> None:
        import tempfile
        from pathlib import Path
        from cumcm_lab.paper_strategy.language_lint import lint_language_files

        for honest in (
            "受限于非凸搜索空间，该启发式算法不能保证全局最优。",
            "限时求解未证明全局最优，仅报告当前可行上界。",
            "本文启发式局部搜索无法保证理论最优解。",
            "退火过程不具备全局最优性证明。",
        ):
            with self.subTest(honest=honest):
                self.assertEqual(lint_language(honest), [])

        for dishonest in (
            "虽然启发式算法未证明最优性，但本文仍得到全局最优解。",
            "初值不能保证收敛，然而最终求得了全局最优解。",
        ):
            with self.subTest(dishonest=dishonest):
                codes = {item["code"] for item in lint_language(dishonest)}
                self.assertIn("OPTIMALITY_UPGRADE", codes)

        with tempfile.TemporaryDirectory(prefix="qimen-lang-relpath-") as directory:
            project = Path(directory) / "proj"
            (project / "paper").mkdir(parents=True)
            (project / "paper" / "draft.md").write_text(
                "受限于非凸搜索空间，该启发式算法不能保证全局最优。\n",
                encoding="utf-8",
            )
            output, report = lint_language_files(project, "Q1", [Path("paper/draft.md")])
            self.assertTrue(output.is_file())
            self.assertEqual(report["finding_count"], 0)
            self.assertEqual(report["documents"][0]["path"], "paper/draft.md")

    def test_machine_local_paths_and_validate_summary_prose(self) -> None:
        import sys
        import tempfile
        from pathlib import Path

        repo_root = Path(__file__).resolve().parents[1]
        if str(repo_root) not in sys.path:
            sys.path.insert(0, str(repo_root))
        from scripts.validate_results import validate_summary_prose

        clean_text = (
            "Run `python -B src/run_forecast.py` and verify `outputs/tables/metrics.csv`.\n"
            "Promotion and demand show a positive predictive association, not a causal estimate.\n"
        )
        self.assertEqual(lint_language(clean_text), [])

        win_path = "C:" + "\\Users\\" + "alice\\work\\trial_06\\src\\run_forecast.py"
        win_slash = "D:" + "/Users/" + "bob/project/data.csv"
        linux_path = "/" + "home/" + "alice/qimen/run.py"
        mac_path = "/" + "Users/" + "alice/Desktop/out.md"
        for bad_path in (
            f"Run {win_path} to reproduce.",
            f"Input {win_slash}",
            f"Script {linux_path} failed.",
            f"Path {mac_path}",
        ):
            with self.subTest(bad_path=bad_path):
                codes = {item["code"] for item in lint_language(bad_path)}
                self.assertIn("MACHINE_LOCAL_PATH", codes)

        with tempfile.TemporaryDirectory(prefix="qimen-summary-lint-") as tmp:
            summary = Path(tmp) / "summary.md"
            summary.write_text(clean_text, encoding="utf-8")
            self.assertEqual(validate_summary_prose(summary), [])

            summary.write_text(
                f"Promotion directly causes demand growth.\nReproduce via {win_path}.\n",
                encoding="utf-8",
            )
            errors = validate_summary_prose(summary)
            self.assertEqual(len(errors), 2)
            self.assertTrue(any("CAUSAL_UPGRADE" in err for err in errors))
            self.assertTrue(any("MACHINE_LOCAL_PATH" in err for err in errors))


if __name__ == "__main__":
    unittest.main()
