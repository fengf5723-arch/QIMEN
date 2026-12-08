"""Regression tests for Codex red-team findings #4 (timeline false checkmarks),
#5 (memo check loopholes & grounded numeric verification), and #20 (README 1.2.x links).
"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from cumcm_lab import paper_check
from cumcm_lab._timeline_ext import collect_questions
from cumcm_lab.qimen_timeline import value_in_paper


REPO_ROOT = Path(__file__).resolve().parents[1]


class TimelineFalseCompletionRegressionTests(unittest.TestCase):
    def test_codex_reproducer_planned_strategy_and_empty_headings_all_false(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-codex-tl-") as folder:
            p = Path(folder)
            (p / "pack.json").write_text(
                json.dumps(
                    {
                        "modeling_strategy": {
                            "questions": [
                                {
                                    "id": "Q1",
                                    "models": [{"role": "baseline"}],
                                    "validation": "planned",
                                }
                            ]
                        }
                    }
                ),
                encoding="utf-8",
            )
            rows = collect_questions(p, [], "# Q1\n\n# Q2\n", lambda _: None)
            q_map = {row["id"]: row for row in rows}
            self.assertIn("Q1", q_map)
            self.assertTrue(q_map["Q1"]["planned"])
            self.assertFalse(q_map["Q1"]["baseline"])
            self.assertFalse(q_map["Q1"]["result"])
            self.assertFalse(q_map["Q1"]["validation"])
            self.assertFalse(q_map["Q1"]["figure"])
            self.assertFalse(q_map["Q1"]["in_paper"])
            self.assertNotIn("Q2", q_map)

    def test_planned_unrun_statuses_ignored_across_pack_runs_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-codex-unrun-") as folder:
            p = Path(folder)
            (p / "outputs").mkdir()
            (p / "experiments" / "runs" / "exp-q3").mkdir(parents=True)
            (p / "outputs" / "results-manifest.json").write_text(
                json.dumps(
                    {
                        "questions": {
                            "Q1": {"status": "planned", "baseline": "naive", "validation": "planned"},
                            "Q2": {"status": "validated", "metrics": {"rmse": 2.5}, "validation": "pending"},
                        }
                    }
                ),
                encoding="utf-8",
            )
            (p / "pack.json").write_text(
                json.dumps(
                    {
                        "questions": [
                            {"id": "Q1", "status": "todo", "models": [{"role": "baseline"}], "validation": "draft"},
                            {"id": "Q4", "models": [{"role": "baseline", "status": "not_run"}], "validation": "not_started"},
                        ],
                        "experiment_records": [
                            {"question_id": "Q1", "status": "pending", "is_baseline": True, "validation": "planned"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            (p / "experiments" / "runs" / "exp-q3" / "experiment.json").write_text(
                json.dumps({"question_id": "Q3", "status": "planned", "baseline": True, "validation": "planned"}),
                encoding="utf-8",
            )
            rows = collect_questions(p, [], "", lambda _: None)
            q_map = {row["id"]: row for row in rows}
            for qid in ("Q1", "Q3", "Q4"):
                self.assertIn(qid, q_map)
                self.assertTrue(q_map[qid]["planned"], qid)
                self.assertFalse(q_map[qid]["result"], qid)
                self.assertFalse(q_map[qid]["baseline"], qid)
                self.assertFalse(q_map[qid]["validation"], qid)
            self.assertTrue(q_map["Q2"]["result"])
            # Q2 had manifest status="validated" even though nested validation="pending"
            self.assertTrue(q_map["Q2"]["validation"])

    def test_in_paper_requires_substantive_section_body_or_matched_number(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-codex-inpaper-") as folder:
            p = Path(folder)
            (p / "outputs").mkdir()
            (p / "outputs" / "results-manifest.json").write_text(
                json.dumps(
                    {
                        "questions": {
                            "Q1": {"metrics": {"rmse": 12.34}},
                            "Q2": {"metrics": {"obj": 89}},
                            "Q3": {"metrics": {"score": 0.91}},
                            "Q4": {"metrics": {"cost": 45.6}},
                        }
                    }
                ),
                encoding="utf-8",
            )
            paper = "\n".join(
                [
                    "## Q1",
                    "",
                    "### Q1.1",
                    "",
                    "## Q2",
                    "TODO",
                    "",
                    "## Q3",
                    "Score is 0.91.",
                    "",
                    "## Q4",
                    "We establish a constrained optimization formulation for Q4 and compare against the equal baseline.",
                ]
            )
            rows = collect_questions(p, [], paper, lambda _: None, value_in_paper)
            q_map = {row["id"]: row for row in rows}
            self.assertFalse(q_map["Q1"]["in_paper"])  # nested empty heading only
            self.assertFalse(q_map["Q2"]["in_paper"])  # < 20 chars and no matched number
            self.assertTrue(q_map["Q3"]["in_paper"])   # short body but matched verified Q3 number 0.91
            self.assertTrue(q_map["Q4"]["in_paper"])   # substantive prose >= 20 non-ws chars


class MemoCheckLoopholeAndGroundingTests(unittest.TestCase):
    def test_codex_reproducer_empty_and_terse_memos_are_rejected(self) -> None:
        empty_errs = paper_check.check_actionable_recommendations("# Policy Memo\n\n")
        self.assertTrue(empty_errs)
        self.assertIn("empty", empty_errs[0].lower())

        headers_only_errs = paper_check.check_actionable_recommendations(
            "# Policy Memo\nTo: Operations Director\nDate: 2026\n"
        )
        self.assertTrue(headers_only_errs)
        self.assertIn("empty", headers_only_errs[0].lower())

        terse_errs = paper_check.check_actionable_recommendations("# Policy Memo\n\nImprove operations.")
        self.assertTrue(terse_errs)

        # Even with allow_qualitative_only=True, a terse slogan must still fail,
        # while a substantive multi-sentence qualitative memo is permitted.
        self.assertTrue(
            paper_check.check_actionable_recommendations(
                "# Policy Memo\n\nImprove operations.",
                allow_qualitative_only=True,
            )
        )
        substantive_qualitative = (
            "# Policy Memo\n\n"
            "First, establish a cross-functional gate coordination protocol so agents escalate standby bottlenecks before boarding opens.\n"
            "Second, institute quarterly passenger goodwill audits to monitor unmeasured service disruption risks across regional stations."
        )
        self.assertEqual(
            paper_check.check_actionable_recommendations(
                substantive_qualitative,
                allow_qualitative_only=True,
            ),
            [],
        )

    def test_grounded_manifest_and_expected_decisions_catch_bogus_999_and_pass_valid_89(self) -> None:
        manifest = {
            "questions": {
                "Q1": {"key_results": {"J1_limit": 71, "J2_limit": 89, "J3_limit": 90, "net_gain": 1612.7312}}
            }
        }
        expected = [
            {"entity": "J1", "value": 71, "unit": "seats"},
            {"entity": "J2", "value": 89, "unit": "reservations"},
            {"entity": "J3", "value": 90, "unit": "seats"},
        ]

        bogus_memo = "# Policy Memo\n\nOn flight J2, accept at most 999 reservations."
        errs_manifest = paper_check.check_actionable_recommendations(bogus_memo, manifest=manifest)
        self.assertTrue(errs_manifest)
        self.assertTrue(any("999" in e for e in errs_manifest), errs_manifest)

        errs_expected = paper_check.check_actionable_recommendations(bogus_memo, expected_decisions=expected)
        self.assertTrue(errs_expected)
        self.assertTrue(any("J2" in e and "999" in e and "89" in e for e in errs_expected), errs_expected)

        valid_memo = (
            "# Policy Memo\n\n"
            "Set Flight J1 to 71 seats (+$1,612.73 net gain), Flight J2 to 89 reservations, and Flight J3 to 90 seats."
        )
        self.assertEqual(
            paper_check.check_actionable_recommendations(
                valid_memo,
                manifest=manifest,
                expected_decisions=expected,
            ),
            [],
        )

    def test_check_paper_auto_discovers_adjacent_results_manifest(self) -> None:
        with tempfile.TemporaryDirectory(prefix="qimen-codex-paper-") as folder:
            root = Path(folder)
            (root / "outputs").mkdir()
            (root / "paper").mkdir()
            (root / "outputs" / "results-manifest.json").write_text(
                json.dumps({"questions": {"Q1": {"key_results": {"J2": 89}}}}),
                encoding="utf-8",
            )
            tex = root / "paper" / "apmcm_memo.tex"
            tex.write_text(
                r"\newcommand{\teamcontrolnumber}{2607788}" "\n"
                r"\begin{document}" "\n"
                r"\section{Introduction}See \cite{ref1}." "\n"
                r"\section{Policy Memo}" "\n"
                r"\begin{apmcmmemo}{Operations Director}{Booking Caps}{2026}" "\n"
                r"On flight J2, accept at most 999 reservations." "\n"
                r"\end{apmcmmemo}" "\n"
                r"\begin{thebibliography}{9}\bibitem{ref1}Author, 2024.\end{thebibliography}" "\n"
                r"\section*{AI Usage Declaration}No AI tools were used." "\n"
                r"\end{document}",
                encoding="utf-8",
            )
            tex.with_suffix(".log").write_text("Output written on apmcm_memo.pdf (2 pages).", encoding="utf-8")
            tex.with_suffix(".pdf").write_bytes(b"stub")

            orig_run = paper_check.subprocess.run
            orig_check_pdf = paper_check.check_pdf
            orig_layout = paper_check.check_apmcm_layout
            try:
                paper_check.subprocess.run = lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr="")
                paper_check.check_pdf = lambda *a, **k: ([], 2)
                paper_check.check_apmcm_layout = lambda *a, **k: []
                report = paper_check.check_paper(tex)
            finally:
                paper_check.subprocess.run = orig_run
                paper_check.check_pdf = orig_check_pdf
                paper_check.check_apmcm_layout = orig_layout

            self.assertEqual(report["status"], "failed", report)
            rec = next(c for c in report["checks"] if c["name"] == "Actionable Recommendations")
            self.assertEqual(rec["status"], "failed")
            self.assertTrue(any("999" in e for e in rec["errors"]), rec["errors"])


class ReadmeCurrentVersionLinksTests(unittest.TestCase):
    def test_readme_replaces_stale_1_1_0_links_with_1_2_x_entrypoints(self) -> None:
        readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
        self.assertNotIn("INSTALL_1.1.0.md", readme)
        self.assertNotIn("RELEASE_NOTES_1.1.0.md", readme)
        self.assertNotIn("1.1.0", readme)
        self.assertIn("install.ps1 -FullStack", readme)
        self.assertIn("qimen-local.cmd doctor --strict", readme)
        self.assertIn("CHANGELOG.md", readme)
        self.assertIn("docs/RELEASE_STATUS.md", readme)


if __name__ == "__main__":
    unittest.main()
