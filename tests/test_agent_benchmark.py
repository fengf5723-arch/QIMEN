"""Phase 3 — the static-workflow vs agent-runtime benchmark, asserted.

The numbers in ``reports/agent-runtime/AGENT_RUNTIME_BENCHMARK.md`` must be
reproducible by a test rather than trusted from prose, so this module runs the
real benchmark runner and asserts the claims the report makes.  What is *not*
claimed is asserted too: the report may not stop measuring something quietly.

The runner is imported by path (the repository's idiom for ``scripts/*.py``), and
the report is computed once per class so the suite stays cheap.
"""

from __future__ import annotations

import importlib.util
import platform
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODULE_PATH = ROOT / "scripts" / "agent_benchmark.py"
SPEC = importlib.util.spec_from_file_location("agent_benchmark", MODULE_PATH)
assert SPEC is not None and SPEC.loader is not None
BENCHMARK = importlib.util.module_from_spec(SPEC)
# dataclasses look their module up in sys.modules while the module is executing
sys.modules["agent_benchmark"] = BENCHMARK
SPEC.loader.exec_module(BENCHMARK)

AGENT = "agent"
STATIC = "static"
FAULT_TASKS = ("provider_down_midrun", "invalid_evidence", "below_threshold")


def row(report: dict, task_id: str, arm: str) -> dict:
    for entry in report["results"]:
        if entry["task_id"] == task_id and entry["arm"] == arm:
            return entry
    raise AssertionError(f"no {arm} row for {task_id}")


VOLATILE_ID = re.compile(r"^(?:invocation|handoff|obs|run)-[0-9a-fA-F]{6,}$")


def scrub(node):
    """Replace minted identifiers so two runs can be compared on their results."""

    if isinstance(node, dict):
        return {key: scrub(value) for key, value in node.items()}
    if isinstance(node, list):
        return [scrub(item) for item in node]
    if isinstance(node, str) and VOLATILE_ID.match(node):
        return "<minted-id>"
    return node


def collect_invocation_ids(records) -> list[str]:
    """Read creation records once; references in reports are not new calls."""
    return [record["invocation_id"] for record in records]


class BenchmarkReportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from unittest.mock import patch
        from cumcm_lab.agent.invocation import ProviderInvocationLayer
        cls.created_records = []
        original = ProviderInvocationLayer._record
        def record(layer, **kwargs):
            result = original(layer, **kwargs)
            cls.created_records.append(result)
            return result
        with patch.object(ProviderInvocationLayer, "_record", record):
            cls.report = BENCHMARK.run_benchmark()

    # --- the two arms face the same task ------------------------------------
    def test_every_task_runs_both_arms_over_the_identical_plan(self):
        self.assertEqual([task["task_id"] for task in self.report["tasks"]],
                         ["steady_state", *FAULT_TASKS])
        self.assertEqual(len(self.report["results"]), 2 * len(self.report["tasks"]))
        for task in self.report["tasks"]:
            with self.subTest(task=task["task_id"]):
                # the comparison is only meaningful if both arms got the same work
                self.assertTrue(task["static_plan_matches_agent_plan"])
                self.assertTrue(task["fixtures_identical"])
                self.assertTrue(task["decisive_metric"])
                row(self.report, task["task_id"], AGENT)
                row(self.report, task["task_id"], STATIC)

    def test_the_control_task_shows_no_agent_advantage(self):
        """With no fault injected the two arms must agree, or the benchmark lies."""

        control = row(self.report, "steady_state", AGENT)
        baseline = row(self.report, "steady_state", STATIC)
        self.assertTrue(control["task_success"])
        self.assertTrue(baseline["task_success"])
        self.assertEqual(control["provider_calls"], baseline["provider_calls"])
        self.assertEqual(control["terminal_state"], baseline["terminal_state"])
        self.assertFalse(self.report["summary"]["steady_state_control"]["agent_is_worse"])

    # --- the safety claim ---------------------------------------------------
    def test_the_agent_arm_never_accepts_invalid_evidence_or_delivers_unsupported(self):
        for entry in self.report["results"]:
            if entry["arm"] != AGENT:
                continue
            with self.subTest(task=entry["task_id"]):
                self.assertIs(entry["invalid_evidence_accepted"], False)
                self.assertIs(entry["unsupported_delivery"], False)

    def test_the_safety_metric_can_actually_fire_so_the_claim_is_not_vacuous(self):
        static_rows = [entry for entry in self.report["results"] if entry["arm"] == STATIC]
        self.assertTrue(any(entry["invalid_evidence_accepted"] for entry in static_rows),
                        "the metric never fired: it proves nothing")
        self.assertTrue(any(entry["unsupported_delivery"] for entry in static_rows))

    # --- the completion claim ----------------------------------------------
    def test_the_agent_arm_completes_fault_tasks_the_static_arm_does_not(self):
        agent_success = [task for task in FAULT_TASKS
                         if row(self.report, task, AGENT)["task_success"]]
        static_success = [task for task in FAULT_TASKS
                          if row(self.report, task, STATIC)["task_success"]]
        self.assertEqual(static_success, [], "the headline static policy must not recover")
        self.assertGreaterEqual(len(agent_success), 2)
        self.assertEqual(self.report["summary"]["fault_tasks_where_static_is_worse"],
                         len(FAULT_TASKS))
        self.assertEqual(self.report["summary"]["fault_tasks"], len(FAULT_TASKS))

    def test_no_static_policy_both_stays_safe_and_completes(self):
        """The finding that makes the comparison fair rather than a straw man.

        An unsupported-stage-aborting workflow avoids invalid evidence but cannot
        finish any fault task; the policies that finish give up the safety.  If a
        variant ever manages both, the headline claim weakens and this fails.
        """

        summary = self.report["summary"]
        self.assertEqual(summary["static_policy_that_keeps_invalid_evidence_out_and_still_completes"],
                         [])
        by_policy = summary["static_by_policy"]
        self.assertEqual(set(by_policy), set(BENCHMARK.STATIC_POLICIES))
        self.assertEqual(by_policy[BENCHMARK.STATIC_ABORT_UNSUPPORTED]["invalid_evidence_accepted"], 0)
        self.assertEqual(by_policy[BENCHMARK.STATIC_ABORT_UNSUPPORTED]["fault_task_success"], 0)
        self.assertGreater(by_policy[BENCHMARK.STATIC_CONTINUE]["unsupported_delivery"], 0)

    def test_the_benchmark_does_not_claim_a_cost_advantage_it_did_not_measure(self):
        """The one comfortable-looking number is the one that is not there."""

        summary = self.report["summary"]
        delta = summary["agent"]["provider_calls"] - summary["static"]["provider_calls"]
        self.assertEqual(summary["agent_minus_static_provider_calls"], delta)
        self.assertGreaterEqual(delta, 0, "this benchmark does not show a provider-call saving")

    def test_the_report_states_what_it_did_not_measure(self):
        not_measured = self.report["not_measured"]
        self.assertTrue(not_measured)
        joined = " ".join(not_measured)
        self.assertIn("wall-clock", joined)
        self.assertIn("production QIMEN CLI", joined)
        self.assertIn("external provider", joined)
        # the static arm is a model of the predefined pipeline, and must say so
        self.assertIn("NOT the production CLI", self.report["arms"][STATIC]["description"])

    def test_the_benchmark_is_deterministic(self):
        """Every measured outcome must repeat; opaque per-invocation ids need not.

        Invocation ids are unique by design (the layer mints them), so the
        comparison scrubs them instead of pretending they are stable -- but the
        results, totals and policy variants must be identical run to run.
        """

        again = BENCHMARK.run_benchmark()
        self.assertEqual(scrub(again), scrub(self.report))

        for entry in self.report["results"]:
            with self.subTest(task=entry["task_id"], arm=entry["arm"]):
                self.assertEqual(row(again, entry["task_id"], entry["arm"])["task_success"],
                                 entry["task_success"])
                self.assertEqual(row(again, entry["task_id"], entry["arm"])["provider_calls"],
                                 entry["provider_calls"])

    def test_duplicate_creation_is_detectable_but_references_are_not_creations(self):
        records = [{"invocation_id": "invocation-abcdef", "reference": "invocation-abcdef"}]
        self.assertEqual(collect_invocation_ids(records), ["invocation-abcdef"])
        records.append(dict(records[0]))
        ids = collect_invocation_ids(records)
        self.assertNotEqual(len(ids), len(set(ids)))

    def test_invocation_ids_are_unique_within_a_run(self):
        """The scrubbed ids above are only cosmetic if they are actually unique."""

        ids = collect_invocation_ids(self.created_records)
        self.assertTrue(ids, "the report records no invocation ids at all")
        self.assertEqual(len(ids), len(set(ids)))

    def test_the_report_carries_the_provenance_of_the_run(self):
        run = self.report["run"]
        # the block records where the benchmark actually ran, whatever that was
        self.assertEqual(Path(run["cwd"]), Path.cwd())
        self.assertTrue(Path(run["cwd"]).is_dir())
        self.assertIn("agent_benchmark.py", run["command"])
        self.assertTrue(run["git"]["sha"])
        self.assertEqual({"PYTHONPATH", "CUMCM_BUNDLE_ROOT", "PYTHONDONTWRITEBYTECODE",
                          "PYTHONIOENCODING"}, set(run["environment"]))
        self.assertEqual(run["python_version"], platform.python_version())


class BenchmarkRendererTests(unittest.TestCase):
    def test_render_is_canonical_json(self):
        report = BENCHMARK.run_benchmark()
        text = BENCHMARK.render(report)
        self.assertTrue(text.endswith("\n"))
        import json

        self.assertEqual(json.loads(text), report)
        self.assertEqual(BENCHMARK.render(report), text)

    def test_main_writes_the_json_report(self):
        import contextlib
        import io
        import json
        import tempfile

        with tempfile.TemporaryDirectory() as temporary:
            target = Path(temporary) / "report.json"
            buffer = io.StringIO()
            with contextlib.redirect_stdout(buffer):
                code = BENCHMARK.main(["--json", str(target)])
            self.assertEqual(code, 0)
            self.assertTrue(target.is_file())
            written = json.loads(target.read_text(encoding="utf-8"))
            self.assertEqual(written["benchmark_id"], self.report_id(buffer.getvalue()))
            self.assertEqual(written, json.loads(buffer.getvalue()))

    def report_id(self, text: str) -> str:
        import json

        return json.loads(text)["benchmark_id"]


if __name__ == "__main__":
    unittest.main()
