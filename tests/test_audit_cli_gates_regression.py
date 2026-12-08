from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path


REPO_ROOT = Path(__file__).resolve().parents[1]


def _run_py(args: list[str], *, cwd: Path | None = None, env_override: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    env = {
        **os.environ,
        "PYTHONPATH": f"{REPO_ROOT / 'src'}{os.pathsep}{REPO_ROOT}",
        "QIMEN_BUNDLE_ROOT": str(REPO_ROOT),
        "CUMCM_BUNDLE_ROOT": str(REPO_ROOT),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    if env_override:
        env.update(env_override)
    return subprocess.run(
        [sys.executable, "-B", *args],
        cwd=cwd or REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )


class AuditCliGatesRegressionTests(unittest.TestCase):
    def test_validate_results_rejects_nan_bool_empty_baseline_unverified_and_escape(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "outputs").mkdir()
            (proj / "experiments").mkdir()
            (proj / "experiments" / "experiment-registry.csv").write_text(
                "experiment_id,question_id,timestamp,model_name,baseline_or_candidate,code_entry,code_version,data_version,parameters,random_seed,runtime_environment,solver,status,metrics,output_files,selected_for_paper,decision_reason,notes\n"
                "EXP-1,Q1,2026-01-01T00:00:00Z,m1,candidate,run.py,1,1,{},0,{},highs,succeeded,{},[],true,ok,\n",
                encoding="utf-8",
            )
            (proj / "outputs" / "results-manifest.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "manifest_version": 1,
                        "project": {"name": "demo"},
                        "questions": {},
                        "change_log": [],
                    }
                ),
                encoding="utf-8",
            )
            p_empty = _run_py([str(REPO_ROOT / "scripts" / "validate_results.py"), "--project", str(proj)])
            self.assertNotEqual(p_empty.returncode, 0)

            (proj / "outputs" / "results-manifest.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "manifest_version": 1,
                        "project": {"name": "demo"},
                        "questions": {
                            "Q1": {
                                "status": "unverified",
                                "domain": "prediction",
                                "source_experiment": "EXP-1",
                                "selected_model": "arima",
                                "metrics": {"mae": True, "rmse": 1.0, "smape": 1.0},
                                "key_results": {"y": 1.0},
                                "baseline_comparison": {},
                                "forecast_horizon": False,
                                "future_predictions_file": "../escape.csv",
                                "backtest_predictions_file": "outputs/bt.csv",
                                "validation": ["experiments\\runs\\EXP-1\\missing.json"],
                                "conclusions": ["ok"],
                                "limitations": ["lim"],
                            }
                        },
                        "change_log": [{"experiment_id": "EXP-1", "reason": "init"}],
                    }
                ),
                encoding="utf-8",
            )
            p_bad = _run_py([str(REPO_ROOT / "scripts" / "validate_results.py"), "--project", str(proj)])
            self.assertNotEqual(p_bad.returncode, 0)
            self.assertIn("unverified", p_bad.stdout)
            self.assertIn("baseline_comparison", p_bad.stdout)

    def test_validate_state_blocks_unverified_results_failed_experiment_and_escaped_evidence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            _run_py([str(REPO_ROOT / "scripts" / "init_project.py"), "--name", "proj", "--output", str(proj)])
            outside = Path(tmp) / "outside.txt"
            outside.write_text("x", encoding="utf-8")
            (proj / "experiments" / "experiment-registry.csv").write_text(
                "experiment_id,question_id,timestamp,model_name,baseline_or_candidate,code_entry,code_version,data_version,parameters,random_seed,runtime_environment,solver,status,metrics,output_files,selected_for_paper,decision_reason,notes\n"
                "EXP-1,Q1,2026-01-01T00:00:00Z,m1,candidate,run.py,1,1,{},0,{},highs,failed,{},[],true,ok,\n",
                encoding="utf-8",
            )
            (proj / "outputs" / "results-manifest.json").write_text(
                json.dumps(
                    {
                        "schema_version": 1,
                        "manifest_version": 1,
                        "project": {"name": "proj"},
                        "questions": {"Q1": {"status": "unverified", "source_experiment": "EXP-1"}},
                        "change_log": [],
                    }
                ),
                encoding="utf-8",
            )
            state_path = proj / "state" / "project-state.yaml"
            state = json.loads(state_path.read_text(encoding="utf-8"))
            state["current_state"] = "VALIDATED"
            state["evidence"] = [".", "../outside.txt"]
            state_path.write_text(json.dumps(state, indent=2), encoding="utf-8")
            p_state = _run_py([str(REPO_ROOT / "scripts" / "validate_state.py"), "--project", str(proj)])
            self.assertNotEqual(p_state.returncode, 0)
            self.assertIn("escapes workspace", p_state.stdout)

    def test_validate_artifacts_rejects_missing_runs_dir_and_missing_experiment(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            p_no_runs = _run_py([str(REPO_ROOT / "scripts" / "validate_artifacts.py"), "--project", str(proj)])
            self.assertEqual(p_no_runs.returncode, 1)

            (proj / "experiments" / "runs" / "EXP-EMPTY").mkdir(parents=True)
            p_missing_exp = _run_py(
                [str(REPO_ROOT / "scripts" / "validate_artifacts.py"), "--project", str(proj), "--experiment", "EXP-NOPE"]
            )
            self.assertEqual(p_missing_exp.returncode, 1)

            p_missing_idx = _run_py([str(REPO_ROOT / "scripts" / "validate_artifacts.py"), "--project", str(proj)])
            self.assertEqual(p_missing_idx.returncode, 1)

    def test_portable_release_manifest_and_bootstrap_bundle_isolation(self) -> None:
        install_ps1 = (REPO_ROOT / "install.ps1").read_text(encoding="utf-8")
        canonical_ps1 = (REPO_ROOT / "scripts" / "install_canonical.ps1").read_text(encoding="utf-8")
        self.assertIn("-local.cmd", install_ps1)
        self.assertIn("runtime-local.json", install_ps1)
        self.assertIn("UTF8Encoding]::new($false)", canonical_ps1)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "rel"
            p_build = _run_py([str(REPO_ROOT / "scripts" / "build_release.py"), "--profile", "public", "--output-root", str(out_dir), "--no-zip"])
            self.assertEqual(p_build.returncode, 0, msg=p_build.stdout + p_build.stderr)
            build_info = json.loads(p_build.stdout)
            staging = Path(build_info["dist_root"])
            self.assertTrue((staging / "CANONICAL_MANIFEST.json").is_file())

            p_doc = _run_py(
                [str(REPO_ROOT / "scripts" / "doctor.py"), "--bundle-root", str(staging), "--json"],
                env_override={"PYTHONPATH": "", "QIMEN_BUNDLE_ROOT": str(REPO_ROOT), "CUMCM_BUNDLE_ROOT": str(REPO_ROOT)},
            )
            doc_json = json.loads(p_doc.stdout)
            self.assertEqual(doc_json["QIMEN_RUNTIME_ORIGIN"], "PASS")
            self.assertFalse(any(f.get("id") == "ENVIRONMENT_CONTAMINATION" for f in doc_json.get("findings", [])))

            p_ho = _run_py(
                [str(REPO_ROOT / "scripts" / "check_handoff_contract.py"), "--root", str(staging)],
                env_override={"PYTHONPATH": "", "QIMEN_BUNDLE_ROOT": str(REPO_ROOT), "CUMCM_BUNDLE_ROOT": str(REPO_ROOT)},
            )
            self.assertEqual(p_ho.returncode, 0, msg=p_ho.stdout + p_ho.stderr)

    def test_cli_nonzero_on_missing_solve_input_and_blocked_paper_enhance_audit(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp) / "proj"
            _run_py([str(REPO_ROOT / "scripts" / "init_project.py"), "--name", "proj", "--output", str(proj)])
            p_solve = _run_py(["-m", "cumcm_lab.cli", "solve", "--project", str(proj), "--problem", "missing.md"])
            self.assertEqual(p_solve.returncode, 2)

    def test_lint_paper_scripts_accept_relative_paths_and_return_nonzero_on_findings(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "paper" / "strategy").mkdir(parents=True)
            (proj / "analysis").mkdir(parents=True)
            (proj / "paper" / "strategy" / "Q1-claim-ledger.json").write_text(
                json.dumps({"question_id": "Q1", "claims": []}), encoding="utf-8"
            )
            draft = proj / "paper" / "draft.md"
            draft.write_text("本文模型已经证明取得了绝对最优的全局最优解。\n", encoding="utf-8")

            p_lang = _run_py(
                [str(REPO_ROOT / "scripts" / "lint_paper_language.py"), "--project", str(proj), "--question", "Q1", "--paper", "paper/draft.md"],
                cwd=proj,
            )
            self.assertEqual(p_lang.returncode, 1)

            draft_num = proj / "paper" / "clean_num.md"
            draft_num.write_text("本文仅陈述定性流程而不引用未登记数字。\n", encoding="utf-8")
            p_num = _run_py(
                [str(REPO_ROOT / "scripts" / "lint_paper_numbers.py"), "--project", str(proj), "--question", "Q1", "--paper", "paper/clean_num.md"],
                cwd=proj,
            )
            self.assertEqual(p_num.returncode, 0, msg=p_num.stdout + p_num.stderr)

    def test_handoff_preserves_readonly_data_raw_and_rejects_bool_size_bytes(self) -> None:
        from cumcm_lab.contracts.handoff import HandoffContractError, reference_shape, verify_handoff

        with tempfile.TemporaryDirectory() as tmp:
            proj = Path(tmp)
            (proj / "data" / "raw").mkdir(parents=True)
            raw_file = proj / "data" / "raw" / "in.csv"
            raw_file.write_text("x\n1\n", encoding="utf-8")
            before = sorted(p.relative_to(proj).as_posix() for p in (proj / "data" / "raw").rglob("*"))
            res = verify_handoff(proj, "data/raw/missing-handoff.json", purpose="review")
            after = sorted(p.relative_to(proj).as_posix() for p in (proj / "data" / "raw").rglob("*"))
            self.assertFalse(res["passed"])
            self.assertEqual(before, after)

            with self.assertRaises(HandoffContractError):
                reference_shape({"path": "data/raw/in.csv", "sha256": "a" * 64, "size_bytes": True}, "ref")

    def test_qimen_timeline_percentages_delivery_pdf_and_explicit_tex_trace(self) -> None:
        from cumcm_lab.qimen_timeline import is_final_pdf, value_in_paper

        self.assertTrue(value_in_paper("0.5%", "最终误差率仅为 0.5%。"))
        self.assertFalse(value_in_paper("0.5%", "最终误差率高达 50%。"))
        self.assertTrue(value_in_paper("100%", "约束满足率为 100%。"))
        self.assertTrue(value_in_paper("125%", "产能提升达 125%。"))
        self.assertTrue(is_final_pdf("delivery/paper.pdf"))

        with tempfile.TemporaryDirectory() as tmp:
            import pymupdf

            proj = Path(tmp)
            (proj / "build").mkdir()
            (proj / "paper").mkdir()
            tex_src = (
                "\\documentclass{article}\n"
                "\\newcommand{\\teamnumber}{20260001}\n"
                "\\begin{document}\n"
                "Hello world~\\cite{r1}.\n"
                "\\begin{thebibliography}{9}\n"
                "\\bibitem{r1} Author. Title, 2024.\n"
                "\\end{thebibliography}\n"
                "\\end{document}\n"
            )
            (proj / "paper" / "main.tex").write_text(tex_src, encoding="utf-8")
            time.sleep(0.02)
            doc = pymupdf.open()
            page = doc.new_page()
            page.insert_text((72, 72), "Hello world [1].")
            doc.save(proj / "build" / "main.pdf")
            doc.close()
            (proj / "build" / "main.log").write_text(
                "This is XeTeX, Version 3.141592653\nOutput written on build/main.pdf (1 page).\n",
                encoding="utf-8",
            )
            p = _run_py(
                [
                    "-m",
                    "cumcm_lab.qimen_cli",
                    "trace",
                    str(proj),
                    "--skill",
                    "qimen-typesetter",
                    "--stage",
                    "排版",
                    "--note",
                    "编译排版",
                    "--outputs",
                    "build/main.pdf,paper/main.tex",
                ]
            )
            self.assertEqual(p.returncode, 0, msg=p.stdout + p.stderr)

    def test_qimen_project_status_preserves_run_state_and_blocks_pack_escape(self) -> None:
        from cumcm_lab.qimen_project import status

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            proj = base / "proj"
            run_dir = proj / "paper-run" / "run-1"
            (run_dir / "state").mkdir(parents=True)
            (run_dir / "checkpoints").mkdir(parents=True)
            (proj / "materials.json").write_text(json.dumps({"schema_version": 1, "system": "qimen", "title": "Demo"}), encoding="utf-8")
            (proj / "qimen-project.json").write_text(
                json.dumps({"schema_version": 1, "system": "qimen", "mode": "learning", "pack": "materials.json"}),
                encoding="utf-8",
            )
            (run_dir / "state" / "run.json").write_text(json.dumps({"status": "RUNNING", "run_id": "run-1"}), encoding="utf-8")
            (run_dir / "state" / "run-result.json").write_text(json.dumps({"state": "WAITING_FOR_USER", "run_id": "run-1"}), encoding="utf-8")
            time.sleep(0.02)
            (run_dir / "checkpoints" / "checkpoint.json").write_text(
                json.dumps({"schema_version": 1, "run_id": "run-1", "task_id": "t1", "completed_steps": {}, "artifacts": {}, "decisions": [], "assumptions": [], "open_questions": []}),
                encoding="utf-8",
            )
            st = status(proj)
            self.assertEqual(st["最近运行"]["state"], "WAITING_FOR_USER")

            (base / "outside.json").write_text(json.dumps({"schema_version": 1, "system": "qimen", "title": "Escaped"}), encoding="utf-8")
            (proj / "qimen-project.json").write_text(
                json.dumps({"schema_version": 1, "system": "qimen", "mode": "learning", "pack": "../outside.json"}),
                encoding="utf-8",
            )
            with self.assertRaises(ValueError):
                status(proj)

    def test_init_project_default_output_and_maintenance_help_flags(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cwd = Path(tmp)
            p_init = _run_py([str(REPO_ROOT / "scripts" / "init_project.py"), "--name", "demo-proj"], cwd=cwd)
            self.assertEqual(p_init.returncode, 0, msg=p_init.stdout + p_init.stderr)
            self.assertTrue((cwd / "workspace" / "demo-proj").is_dir())

        for script_name in ("run_history_external_checks.py", "run_real_modeling_v2_case.py"):
            p_help = _run_py([str(REPO_ROOT / "scripts" / script_name), "--help"])
            self.assertEqual(p_help.returncode, 0, msg=p_help.stdout + p_help.stderr)


if __name__ == "__main__":
    unittest.main()
