"""CLI surface contract tests.

The installed entry points are documented as six stable domains in README.md
and exercised by ``release_check.py --full``.  Pin the surface so a renamed or
removed domain cannot silently diverge from the documentation.
"""

from __future__ import annotations

import argparse
import io
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from cumcm_lab import cli, qimen_cli
from cumcm_lab.cli import _parser

ROOT = Path(__file__).resolve().parents[1]


class CliSurfaceTests(unittest.TestCase):
    def test_modeling_cli_forwards_sources_and_bound_responses(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            argv = ["qimen", "modeling", "run", "--project", folder,
                    "--problem", "problem.md", "--data", "one.csv", "--data", "two.csv",
                    "--run-id", "model-1", "--resume", "--model-response", "candidate.json",
                    "--review-response", "review.json", "--max-invocations", "9"]
            for state, expected in (("WAITING_INPUT", 1), ("NEEDS_HUMAN", 1), ("COMPLETED", 0)):
                with (self.subTest(state=state), patch.object(sys, "argv", argv),
                      patch("cumcm_lab.agent.modeling.run_modeling_agent", return_value={"state": state}) as run,
                      redirect_stdout(io.StringIO())):
                    self.assertEqual(cli.main(), expected)
                    values = run.call_args.kwargs
                    self.assertEqual(values["data_paths"], [Path("one.csv"), Path("two.csv")])
                    self.assertEqual(values["model_response"], Path("candidate.json"))
                    self.assertEqual(values["review_response"], Path("review.json"))
                    self.assertEqual(values["max_invocations"], 9)
                    self.assertTrue(values["resume"])

    def test_modeling_resume_can_omit_locked_source_arguments(self) -> None:
        args = _parser().parse_args(["modeling", "run", "--project", ".",
                                    "--resume", "--run-id", "saved", "--model-response", "response.json"])
        self.assertIsNone(args.problem)
        self.assertEqual(args.data, [])

    def test_modeling_invalid_bound_response_returns_configuration_code(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with (patch.object(sys, "argv", ["qimen", "modeling", "run", "--project", folder,
                                            "--resume", "--run-id", "saved"]),
                  patch("cumcm_lab.agent.modeling.run_modeling_agent", side_effect=ValueError("SOURCE_CHANGED")),
                  redirect_stdout(io.StringIO()) as output):
                self.assertEqual(cli.main(), 2)
                self.assertIn("SOURCE_CHANGED", output.getvalue())
                self.assertFalse((Path(folder) / "logs/cli-internal-error.log").exists())

    def test_domain_agent_options_parse_and_keep_budget(self) -> None:
        for domain in ("prediction", "optimization"):
            with self.subTest(domain=domain):
                args = _parser().parse_args([domain, "run", "--project", ".", "--config", "task.json",
                                            "--agent", "--run-id", "resume-me", "--resume",
                                            "--max-invocations", "2", "--max-wall-seconds", "30"])
                self.assertTrue(args.agent and args.resume)
                self.assertEqual(args.run_id, "resume-me")
                self.assertEqual(args.max_invocations, 2)
                self.assertEqual(args.max_wall_seconds, 30)

    def test_domain_agent_partial_completion_returns_nonzero(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            project = Path(folder)
            config = project / "task.json"
            config.write_text("{}", encoding="utf-8")
            for domain in ("prediction", "optimization"):
                for state, expected_code in (("BLOCKED", 1), ("COMPLETED", 0)):
                    with (
                        self.subTest(domain=domain, state=state),
                        patch.object(sys, "argv", ["qimen", domain, "run", "--project", folder,
                                                   "--config", str(config), "--agent"]),
                        patch.object(cli, "_load_config", return_value=({}, "test")),
                        patch(f"cumcm_lab.{domain}.agent.run_{domain}_agent", return_value={"state": state}) as run,
                        redirect_stdout(io.StringIO()),
                    ):
                        self.assertEqual(cli.main(), expected_code)
                        self.assertEqual(run.call_count, 1)

    def test_cli_exposes_documented_domains(self) -> None:
        parser = _parser()
        domain_action = next(
            action
            for action in parser._actions
            if isinstance(action, argparse._SubParsersAction)
            and action.dest == "domain"
        )
        self.assertEqual(
            sorted(domain_action.choices),
            [
                "competition",
                "evaluation",
                "modeling",
                "optimization",
                "paper",
                "prediction",
                "solve",
                "statistics",
            ],
        )

    @staticmethod
    def _invoke(entry, args: list[str]) -> tuple[int, str, int]:
        output = io.StringIO()
        errors = io.StringIO()
        with (
            patch.object(sys, "argv", ["qimen", *args]),
            patch(
                "cumcm_lab.innovation_structure.pipeline.solve_innovation_structure",
                return_value={"status": "PARTIAL"},
            ) as solve,
            patch.object(qimen_cli, "inspect_runtime_origin", return_value={"contaminated": False}),
            redirect_stdout(output),
            redirect_stderr(errors),
        ):
            code = entry()
        return code, output.getvalue() + errors.getvalue(), solve.call_count

    def test_final_project_value_controls_thesis_isolation(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            thesis = root / "thesis"
            normal = root / "normal"
            thesis.mkdir()
            normal.mkdir()
            (thesis / "thesis-project.json").write_text("{}", encoding="utf-8")
            cases = (
                (["--project", str(thesis)], True),
                ([f"--project={thesis}"], True),
                (["--project", str(normal), "--project", str(thesis)], True),
                (["--project", str(thesis), "--project", str(normal)], False),
            )
            for entry in (cli.main, qimen_cli.main):
                for project_args, blocked in cases:
                    with self.subTest(entry=entry.__module__, args=project_args):
                        before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
                        code, output, solve_calls = self._invoke(
                            entry, ["solve", *project_args, "--insight-text", "保留关键覆盖点。"]
                        )
                        if blocked:
                            self.assertEqual(code, 2)
                            self.assertIn("THESIS_PROJECT_REQUIRES_THESIS_ENTRY", output)
                            self.assertEqual(solve_calls, 0)
                        else:
                            self.assertEqual(code, 0)
                            self.assertEqual(solve_calls, 1)
                        self.assertEqual(
                            sorted(p.relative_to(root).as_posix() for p in root.rglob("*")),
                            before,
                        )

    def test_empty_run_id_rejected_without_running_solver(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            for entry in (cli.main, qimen_cli.main):
                with self.subTest(entry=entry.__module__):
                    code, output, solve_calls = self._invoke(
                        entry,
                        ["solve", "--project", folder, "--insight-text", "保留关键覆盖点。",
                         "--run-id", ""],
                    )
                    self.assertEqual(code, 2)
                    self.assertIn("INVALID_RUN_ID", output)
                    self.assertEqual(solve_calls, 0)

    def test_solve_rejects_mode_abbreviation_in_both_orders(self) -> None:
        for tail in (
            ["--mode", "innovation_structure", "--modeling-handoff", "handoff.yaml"],
            ["--modeling-handoff", "handoff.yaml", "--mode", "innovation_structure"],
        ):
            with self.subTest(tail=tail), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as caught:
                    _parser().parse_args(["solve", "--project", ".", *tail])
                self.assertEqual(caught.exception.code, 2)

    def test_profile_and_handoff_parse_in_both_orders(self) -> None:
        for tail in (
            ["--profile", "innovation_structure", "--modeling-handoff", "handoff.yaml"],
            ["--modeling-handoff", "handoff.yaml", "--profile", "innovation_structure"],
        ):
            with self.subTest(tail=tail):
                args = _parser().parse_args(["solve", "--project", ".", *tail])
                self.assertEqual(args.profile, "innovation_structure")
                self.assertEqual(args.modeling_handoff, Path("handoff.yaml"))
        paper = _parser().parse_args(
            ["paper", "prepare", "--project", ".", "--question", "q1", "--mode", "learning"]
        )
        self.assertEqual(paper.mode, "learning")

    def test_documented_solve_command_uses_profile(self) -> None:
        for relative in (
            "README.md",
            "docs/beginner/02_FIRST_RUN.md",
            "docs/advanced/PRODUCT_REFERENCE.md",
        ):
            with self.subTest(document=relative):
                text = (ROOT / relative).read_text(encoding="utf-8")
                self.assertIn("solve --profile innovation_structure", text)
                self.assertNotIn("solve --mode innovation_structure", text)

    def test_real_cli_entries_reject_thesis_without_writes(self) -> None:
        for module in ("cumcm_lab.qimen_cli", "cumcm_lab.cli"):
            with self.subTest(module=module), tempfile.TemporaryDirectory() as folder:
                project = Path(folder) / "thesis"
                project.mkdir()
                (project / "thesis-project.json").write_text("{}", encoding="utf-8")
                before = sorted(p.relative_to(project).as_posix() for p in project.rglob("*"))
                env = os.environ.copy()
                env["PYTHONPATH"] = str(ROOT / "src")
                env["QIMEN_BUNDLE_ROOT"] = str(ROOT)
                env["PYTHONNOUSERSITE"] = "1"
                command = [
                    sys.executable, "-B", "-m", module, "solve", f"--project={project}",
                    "--insight-text", "保留关键覆盖点。",
                ]
                process = subprocess.run(
                    command, cwd=ROOT, env=env, capture_output=True, text=True, timeout=30
                )
                self.assertEqual(process.returncode, 2, process.stdout + process.stderr)
                self.assertIn(
                    "THESIS_PROJECT_REQUIRES_THESIS_ENTRY", process.stdout + process.stderr
                )
                self.assertEqual(
                    sorted(p.relative_to(project).as_posix() for p in project.rglob("*")),
                    before,
                )


if __name__ == "__main__":
    unittest.main()
