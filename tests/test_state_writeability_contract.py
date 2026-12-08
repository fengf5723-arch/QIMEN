"""Contract tests for the state-name registry and the writeability gate.

These tests protect the closure of the P3 defect: a Skill document used to
require ``STOP_USER_REASONING_PATH = true`` while the field is derived and has no
setter.  The registry now declares that, and the gate fails any document that
assigns a derived or read-only name under an obligation cue.
"""

from __future__ import annotations

import ast
import importlib.util
import json
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
CHECKER_PATH = REPO_ROOT / "scripts" / "check_state_writeability.py"


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_state_writeability", CHECKER_PATH)
    if spec is None or spec.loader is None:  # pragma: no cover - import machinery failure
        raise RuntimeError(f"cannot load {CHECKER_PATH}")
    module = importlib.util.module_from_spec(spec)
    # dataclasses resolves string annotations through sys.modules.
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    module.load_registry()
    return module


CHECKER = _load_checker()

from cumcm_lab.contracts.state_fields import (  # noqa: E402 - import after path bootstrap
    DERIVED_NAMES,
    KINDS,
    READONLY_NAMES,
    STATE_FIELDS,
    STATE_FIELD_INDEX,
    WRITABLE_NAMES,
    lookup,
)
from cumcm_lab.math_intuition.human_insight import (  # noqa: E402
    InsightTrigger,
    InsightWorkflowState,
    expose_thinking_opportunity,
)
from cumcm_lab.research_agent.state_machine import ResearchStateMachine  # noqa: E402
from cumcm_lab.research_agent.types import ResearchState, StateSnapshot  # noqa: E402


def _write_fixture(root: Path, text: str, skill: str = "demo") -> Path:
    directory = root / ".agents" / "skills" / skill
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "SKILL.md"
    path.write_text(text, encoding="utf-8")
    return path


class RegistryIntegrityTests(unittest.TestCase):
    def test_every_entry_declares_a_definition_and_a_doc(self) -> None:
        for entry in STATE_FIELDS:
            with self.subTest(name=entry.name):
                self.assertIn(entry.kind, KINDS)
                self.assertTrue(entry.owner)
                self.assertTrue(entry.definition)
                self.assertTrue(entry.doc.strip())
                self.assertTrue((REPO_ROOT / entry.owner).exists(), entry.owner)

    def test_kind_exclusivity_and_names_are_unique(self) -> None:
        self.assertEqual(len(STATE_FIELD_INDEX), len(STATE_FIELDS))
        derived = set(DERIVED_NAMES)
        writable = set(WRITABLE_NAMES)
        readonly = set(READONLY_NAMES)
        self.assertEqual(set(), derived & writable)
        self.assertEqual(set(), derived & readonly)
        self.assertEqual(set(), writable & readonly)
        self.assertEqual(set(STATE_FIELD_INDEX), derived | writable | readonly)

    def test_derived_and_writable_names_have_writers_and_readonly_do_not(self) -> None:
        for entry in STATE_FIELDS:
            with self.subTest(name=entry.name):
                if entry.kind in {"derived", "writable"}:
                    self.assertTrue(entry.writer, entry.name)
                    self.assertIn("::", entry.writer)
                else:
                    self.assertEqual("", entry.writer)

    def test_lookup_returns_none_for_unknown_names(self) -> None:
        self.assertIsNone(lookup("NOT_A_REGISTERED_STATE"))
        self.assertIsNotNone(lookup("STOP_USER_REASONING_PATH"))


class RegistryMatchesRealCodeTests(unittest.TestCase):
    def test_every_registry_claim_resolves_in_the_source_tree(self) -> None:
        findings = CHECKER.verify_registry(REPO_ROOT)
        self.assertGreater(len(findings), len(STATE_FIELDS))
        broken = [item for item in findings if not item.ok]
        self.assertEqual([], [f"{item.token}:{item.field}: {item.detail}" for item in broken])

    def test_research_states_and_project_states_are_registered(self) -> None:
        for state in ResearchState:
            with self.subTest(state=state.value):
                entry = lookup(state.value)
                self.assertIsNotNone(entry)
                self.assertEqual("writable", entry.kind)

    def test_thinking_opportunity_derivation_is_registered(self) -> None:
        opportunity = expose_thinking_opportunity(
            structure_probe_id="SP-1",
            trigger=InsightTrigger.CORE_MATHEMATICAL_STRUCTURE,
            observed_structure="observed",
            why_unusual="unusual",
            standard_method="standard",
            redundant_constrained_or_unexplained="tension",
            question_for_user="what do you notice?",
            mode="learning",
            high_value=True,
        )
        self.assertTrue(opportunity.user_insight_required)
        self.assertIs(
            InsightWorkflowState.USER_INSIGHT_REQUIRED, opportunity.workflow_state
        )
        entry = lookup("THINKING_OPPORTUNITY")
        self.assertEqual("derived", entry.kind)
        self.assertIn("expose_thinking_opportunity", entry.writer)


class StopUserReasoningPathTests(unittest.TestCase):
    def test_field_exists_and_has_no_direct_setter(self) -> None:
        tree = ast.parse(
            (REPO_ROOT / "src/cumcm_lab/research_agent/types.py").read_text(encoding="utf-8")
        )
        fields: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef) and node.name == "StateSnapshot":
                for statement in node.body:
                    if isinstance(statement, ast.AnnAssign) and isinstance(
                        statement.target, ast.Name
                    ):
                        fields.add(statement.target.id)
        self.assertIn("stop_user_reasoning_path", fields)

        setters: list[str] = []
        for path in (REPO_ROOT / "src").rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            if "def set_stop_user_reasoning_path" in source:
                setters.append(str(path.relative_to(REPO_ROOT)))
        self.assertEqual([], setters)

    def test_only_the_state_machine_transition_writes_the_field(self) -> None:
        writers: set[str] = set()
        for path in (REPO_ROOT / "src").rglob("*.py"):
            source = path.read_text(encoding="utf-8")
            if "stop_user_reasoning_path=" not in source:
                continue
            relative = path.relative_to(REPO_ROOT).as_posix()
            if relative == "src/cumcm_lab/research_agent/state_machine.py":
                writers.add(relative)
            else:
                tree = ast.parse(source)
                for node in ast.walk(tree):
                    if isinstance(node, ast.keyword) and node.arg == "stop_user_reasoning_path":
                        writers.add(relative)
        self.assertEqual({"src/cumcm_lab/research_agent/state_machine.py"}, writers)

    def test_transition_derives_the_flag_from_the_target_state(self) -> None:
        machine = ResearchStateMachine()
        snapshot = StateSnapshot(
            state=ResearchState.STRUCTURE_DISCOVERY,
            available_artifacts=frozenset({"mathematical_abstraction"}),
            completion_flags=frozenset({"structure_probe_recorded"}),
        )
        self.assertFalse(snapshot.stop_user_reasoning_path)
        stopped = machine.transition(
            snapshot, ResearchState.USER_INSIGHT_REQUIRED, reason="teaching pause"
        )
        self.assertTrue(stopped.stop_user_reasoning_path)
        origin = machine.with_evidence(
            stopped,
            artifacts=("thinking_opportunity",),
            flags=("user_insight_resolved",),
            insight_origin="TEST_FIXTURE",
        )
        resumed = machine.transition(
            origin, ResearchState.MODEL_FORMALIZATION, reason="insight resolved"
        )
        self.assertFalse(resumed.stop_user_reasoning_path)

    def test_registry_marks_the_field_derived_with_the_transition_writer(self) -> None:
        entry = lookup("STOP_USER_REASONING_PATH")
        self.assertEqual("derived", entry.kind)
        self.assertEqual("stop_user_reasoning_path", entry.attribute)
        self.assertIn("ResearchStateMachine.transition", entry.writer)


class GateBehaviourTests(unittest.TestCase):
    def _report(self, text: str, **kwargs):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            _write_fixture(root, text)
            return CHECKER.build_report(root, registry_root=REPO_ROOT, **kwargs)

    def test_derived_field_assignment_is_a_failure(self) -> None:
        report = self._report(
            "# demo\n\n教学/coach 且 `USER_INSIGHT_REQUIRED` 时必须令 "
            "`STOP_USER_REASONING_PATH=true` 并停止核心创新分叉。\n"
        )
        codes = [item.code for item in report.requirements if item.code]
        self.assertIn("DERIVED_FIELD_DIRECT_ASSIGNMENT", codes)
        self.assertTrue(
            any("STOP_USER_REASONING_PATH" in item for item in report.errors), report.errors
        )

    def test_cueless_derived_assignment_is_still_a_failure(self) -> None:
        report = self._report("# demo\n\n旧写法：`STOP_USER_REASONING_PATH=true` 才是暂停。\n")
        self.assertTrue(
            any("DERIVED_FIELD_DIRECT_ASSIGNMENT" in item for item in report.errors),
            report.errors,
        )

    def test_derived_field_description_is_allowed(self) -> None:
        report = self._report(
            "# demo\n\n教学/coach 且路由到 `USER_INSIGHT_REQUIRED` 时，"
            "`STOP_USER_REASONING_PATH` 由状态机派生为 true。\n"
        )
        self.assertEqual([], report.errors)
        self.assertNotIn(
            "DERIVED_FIELD_DIRECT_ASSIGNMENT",
            [item.code for item in report.requirements],
        )

    def test_missing_writer_is_reported_as_unknown(self) -> None:
        report = self._report("# demo\n\n必须先设置 `MADE_UP_STATE_NAME = true` 才能继续。\n")
        self.assertTrue(report.unknown)
        self.assertTrue(any("UNKNOWN_STATE_NAME" in item for item in report.errors))

    def test_allow_unknown_downgrades_but_never_hides_assignment_failures(self) -> None:
        report = self._report(
            "# demo\n\n必须先设置 `MADE_UP_STATE_NAME = true`，"
            "并令 `STOP_USER_REASONING_PATH=true`。\n",
            allow_unknown=True,
        )
        self.assertTrue(any("ALLOW_UNKNOWN" in item for item in report.warnings))
        self.assertFalse(any("UNKNOWN_STATE_NAME" in item for item in report.errors))
        self.assertTrue(
            any("DERIVED_FIELD_DIRECT_ASSIGNMENT" in item for item in report.errors),
            report.errors,
        )

    def test_readonly_field_assignment_is_a_failure(self) -> None:
        report = self._report("# demo\n\n必须令 `MAX_VISUAL_REPAIR_ROUNDS = 9` 后继续。\n")
        self.assertTrue(
            any("READONLY_FIELD_DIRECT_ASSIGNMENT" in item for item in report.errors),
            report.errors,
        )

    def test_unregistered_mention_is_a_warning_not_a_failure(self) -> None:
        report = self._report("# demo\n\n综述提到 `SOME_UNKNOWN_LABEL` 一词。\n")
        self.assertEqual([], report.errors)
        self.assertTrue(any("UNREGISTERED_MENTION" in item for item in report.warnings))

    def test_machine_readable_report_round_trips(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "reports" / "state-writeability.json"
            exit_code = CHECKER.main(["--root", str(REPO_ROOT), "--output", str(output)])
            self.assertEqual(0, exit_code)
            self.assertTrue(output.is_file())
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertEqual(1, payload["schema_version"])
            self.assertEqual("scripts/check_state_writeability.py", payload["generated_by"])
            self.assertIn("summary", payload)
            self.assertTrue(payload["table"])
            self.assertIn(
                "STOP_USER_REASONING_PATH",
                {entry["name"] for entry in payload["table"]}
                | {name for name in payload["mentions"]},
            )

    def test_json_report_lists_every_requirement_with_a_verdict(self) -> None:
        report = CHECKER.build_report(REPO_ROOT)
        payload = report.to_dict()
        for row in payload["requirements"]:
            with self.subTest(name=f"{row['document']}:{row['line']}:{row['token']}"):
                self.assertTrue(row["verdict"])
                self.assertIn("kind", row)


class RepositoryCorpusTests(unittest.TestCase):
    def test_repository_has_no_unknown_and_no_assignment_violation(self) -> None:
        report = CHECKER.build_report(REPO_ROOT)
        self.assertEqual([], report.unknown)
        self.assertEqual(
            [],
            [
                item
                for item in report.errors
                if "DERIVED_FIELD_DIRECT_ASSIGNMENT" in item
                or "READONLY_FIELD_DIRECT_ASSIGNMENT" in item
                or item.startswith("REGISTRY_")
            ],
        )

    def test_repository_requirements_cover_the_registered_machines(self) -> None:
        report = CHECKER.build_report(REPO_ROOT)
        seen = {item.token for item in report.requirements if item.kind != "mention"}
        for expected in (
            "USER_INSIGHT_REQUIRED",
            "PAPER_DRAFTED",
            "SUBMISSION_READY",
            "NO_FIGURE_NEEDED",
            "STRUCTURE_PROBE_INCOMPLETE",
        ):
            with self.subTest(name=expected):
                self.assertIn(expected, seen)


if __name__ == "__main__":
    unittest.main()
