from __future__ import annotations

import json
import shutil
import tempfile
import unittest
from pathlib import Path

from cumcm_lab.topic_selection import select_topics


ROOT = Path(__file__).resolve().parents[1]


class TopicSelectionAuthorConfirmationTests(unittest.TestCase):
    def test_recommendation_stops_with_unconfirmed_author_contract(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            select_topics(project=project, problem_root=ROOT / "knowledge/cumcm-history/problems/2025", group="undergraduate", profile_path=ROOT / "human/team-profile.yaml")
            confirmation = json.loads((project / "analysis/topic-selection/author-confirmation.yaml").read_text(encoding="utf-8"))
            self.assertFalse(confirmation["confirmed"])
            self.assertIsNone(confirmation["selected_problem"])
            self.assertEqual(confirmation["status"], "awaiting_author_confirmation")
            self.assertEqual(confirmation["recommended_first"], "A")
            self.assertEqual(confirmation["selection_mode"], "competition")


    def _run(self, project: Path, **overrides):
        arguments = {
            "project": project,
            "problem_root": ROOT / "knowledge/cumcm-history/problems/2025",
            "group": "undergraduate",
            "profile_path": ROOT / "human/team-profile.yaml",
        }
        arguments.update(overrides)
        return select_topics(**arguments)

    def _confirmed_project(self, root: Path):
        project = root / "project"
        self._run(project)
        path = project / "analysis/topic-selection/author-confirmation.yaml"
        record = json.loads(path.read_text(encoding="utf-8"))
        record.update(confirmed=True, selected_problem="A", author_decision="SYNTHETIC_TEST: choose A")
        path.write_text(json.dumps(record, ensure_ascii=False) + "\n", encoding="utf-8")
        return project, path, record

    def _assert_blocked(self, project, path, before, result, reason):
        self.assertEqual(path.read_bytes(), before)
        validation = result["confirmation_validation"]
        self.assertFalse(validation["valid"])
        self.assertTrue(validation["formal_selection_blocked"])
        self.assertEqual(validation["reason"], reason)
        self.assertIsNone(validation["selected_problem"])
        self.assertTrue(result["author_confirmation_required"])
        self.assertFalse(result["problem_solved"])
        evidence = json.loads((path.parent / "evidence-map.json").read_text(encoding="utf-8"))
        self.assertEqual(evidence["confirmation_validation"], validation)
        self.assertIn("provisional/draft", (path.parent / "recommendation.md").read_text(encoding="utf-8"))
        self.assertFalse((project / "state/project-state.yaml").exists())

    def test_same_scope_rerun_preserves_and_reuses_confirmation(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, path, _ = self._confirmed_project(Path(temporary))
            before = path.read_bytes()
            result = self._run(project)
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(result["confirmation_validation"]["valid"])
            self.assertFalse(result["author_confirmation_required"])
            self.assertEqual(result["confirmation_validation"]["selected_problem"], "A")
            self.assertIn("复用作者已确认的 A 题", (path.parent / "recommendation.md").read_text(encoding="utf-8"))
            self.assertFalse((project / "state/project-state.yaml").exists())

    def test_group_and_mode_changes_do_not_reuse_confirmation(self):
        for changed in ({"group": "vocational_college"}, {"selection_mode": "training"}):
            with self.subTest(changed=changed), tempfile.TemporaryDirectory() as temporary:
                project, path, _ = self._confirmed_project(Path(temporary))
                before = path.read_bytes()
                result = self._run(project, **changed)
                self._assert_blocked(project, path, before, result, "scope_mismatch")

    def _copy_metadata(self, root):
        target = root / "metadata"
        for path in (ROOT / "knowledge/cumcm-history/problems/2025").glob("*/problem-metadata.json"):
            copy = target / path.parent.name / path.name
            copy.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, copy)
        return target

    def test_competition_year_and_problem_content_changes_do_not_reuse(self):
        for change in ("year", "problem", "identity"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                project, path, _ = self._confirmed_project(root)
                before = path.read_bytes()
                metadata = self._copy_metadata(root)
                for item in metadata.glob("*/problem-metadata.json"):
                    problem = json.loads(item.read_text(encoding="utf-8"))
                    if change == "year":
                        problem["year"] = "2024"
                        problem["stable_id"] = "CUMCM-2024-" + problem["problem_code"]
                    elif change == "problem" and problem["problem_code"] == "A":
                        problem["title"] += " changed problem"
                    elif change == "identity":
                        problem["stable_id"] = "OTHER-2025-" + problem["problem_code"]
                    item.write_text(json.dumps(problem), encoding="utf-8")
                result = self._run(project, problem_root=metadata)
                reason = "scope_unverifiable" if change == "identity" else "scope_mismatch"
                self._assert_blocked(project, path, before, result, reason)

    def test_metadata_relocation_and_rescoring_do_not_invalidate_scope(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            project, path, _ = self._confirmed_project(root)
            before = path.read_bytes()
            metadata = self._copy_metadata(root)
            profile = json.loads((ROOT / "human/team-profile.yaml").read_text(encoding="utf-8"))
            profile["author_understanding"]["reachable_task_tags"] = []
            profile_path = root / "profile.json"
            profile_path.write_text(json.dumps(profile), encoding="utf-8")
            result = self._run(project, problem_root=metadata, profile_path=profile_path)
            self.assertEqual(path.read_bytes(), before)
            self.assertTrue(result["confirmation_validation"]["valid"])

    def test_legacy_unbound_confirmation_is_preserved_but_not_reused(self):
        with tempfile.TemporaryDirectory() as temporary:
            project, path, record = self._confirmed_project(Path(temporary))
            del record["confirmation_scope"]
            path.write_text(json.dumps(record), encoding="utf-8")
            before = path.read_bytes()
            self._assert_blocked(project, path, before, self._run(project), "scope_unverifiable")

    def test_corrupt_records_are_preserved_and_fail_closed(self):
        payloads = [b"{broken", b"[]", b"\xff", b'{"confirmed":true,"confirmed":false}']
        for payload in payloads:
            with self.subTest(payload=payload), tempfile.TemporaryDirectory() as temporary:
                project, path, _ = self._confirmed_project(Path(temporary))
                path.write_bytes(payload)
                self._assert_blocked(project, path, payload, self._run(project), "invalid_record")

    def test_malformed_fields_and_ineligible_choice_fail_closed(self):
        changes = [({"confirmed": "true"}, "invalid_record"),
                   ({"schema_version": True}, "invalid_record"),
                   ({"schema_version": 999}, "invalid_record"),
                   ({"selected_problem": "D"}, "selected_problem_not_eligible"),
                   ({"author_decision": ""}, "invalid_record")]
        for update, reason in changes:
            with self.subTest(update=update), tempfile.TemporaryDirectory() as temporary:
                project, path, record = self._confirmed_project(Path(temporary))
                record.update(update)
                path.write_text(json.dumps(record), encoding="utf-8")
                before = path.read_bytes()
                self._assert_blocked(project, path, before, self._run(project), reason)

    def test_rerun_never_auto_confirms_initial_record(self):
        with tempfile.TemporaryDirectory() as temporary:
            project = Path(temporary) / "project"
            self._run(project)
            path = project / "analysis/topic-selection/author-confirmation.yaml"
            before = path.read_bytes()
            self._assert_blocked(project, path, before, self._run(project), "not_confirmed")


if __name__ == "__main__":
    unittest.main()
