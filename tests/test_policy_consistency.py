"""Tests for the cross-Skill policy registry and its consistency gate."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

from scripts import check_policy_consistency as checker

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "references" / "policies" / "qimen-policies.yaml"

FIXTURE_SKILL = "qimen-trust"
FIXTURE_TYPESETTER_REFERENCE = ".agents/skills/qimen-typesetter/references/workflow.md"
REGISTRY_CITATION = "`references/policies/qimen-policies.yaml`"


def fixture_registry() -> str:
    """Return a minimal registry that satisfies every structural requirement."""

    return f"""\
version: 1
registry_id: qimen-policies
authority: Paper Strategy
statement: 测试用最小注册表
scanned_globs: [.agents/skills/**/*.md, references/**/*.md]
binding:
  registry_path: references/policies/qimen-policies.yaml
  required_citation_sites:
    - path: .agents/skills/{FIXTURE_SKILL}/SKILL.md
      policies: [external-style-skills]
policies:
  - id: external-style-skills
    statement: 外部风格技能只允许在冻结后的候选表达优化中使用
    scope:
      skills: [{FIXTURE_SKILL}]
      stages: [step4]
      allowed_mode: 冻结后的候选表达
      forbidden_mode: 主线写作依赖
    authority: qimen-argument
    rationale: 测试夹具
    applies_when:
      - 事实与 Claim 强度已冻结
    does_not_apply_when:
      - 正式论文主线写作
  - id: provider-authority
    statement: 外部提供者不得绕过 QIMEN 门禁
    scope:
      skills: [{FIXTURE_SKILL}]
      stages: [all]
    authority: QIMEN 门禁
    rationale: 测试夹具
    applies_when:
      - 外部提供者接入
    does_not_apply_when:
      - 只读目录探测
  - id: external-write-scope
    statement: 正式论文正文内容权属于 Paper Strategy
    scope:
      skills: [{FIXTURE_SKILL}]
      stages: [step4]
      can_write_main_text: [{FIXTURE_SKILL}]
      advice_or_findings_only: [external-providers]
    authority: Paper Strategy
    rationale: 测试夹具
    applies_when:
      - 生成或覆盖正文
    does_not_apply_when:
      - 只输出 findings
  - id: evidence-authority
    statement: 事实只能来自已登记实验与 Results Manifest
    scope:
      skills: [{FIXTURE_SKILL}]
      stages: [step4]
    authority: Results Manifest
    rationale: 测试夹具
    applies_when:
      - 写入论文数字
    does_not_apply_when:
      - 纯粹措辞调整
"""


class PolicyRegistryTests(unittest.TestCase):
    """The registry itself must stay valid and complete."""

    def test_registry_parses_with_unique_ids_and_required_fields(self) -> None:
        registry = checker.load_registry(ROOT)
        self.assertEqual(registry["registry_id"], "qimen-policies")
        self.assertEqual(registry["binding"]["registry_path"], checker.REGISTRY_RELATIVE)
        ids = [entry["id"] for entry in registry["policies"]]
        self.assertEqual(len(ids), len(set(ids)), "policy ids must be unique")
        for required in checker.REQUIRED_POLICY_IDS:
            self.assertIn(required, ids)
        for entry in registry["policies"]:
            for field in checker.REQUIRED_POLICY_FIELDS:
                self.assertIn(field, entry, f"{entry['id']} missing {field}")
                self.assertTrue(entry[field], f"{entry['id']} has empty {field}")
            self.assertTrue(entry["applies_when"], f"{entry['id']} needs applies_when")
            self.assertTrue(
                entry["does_not_apply_when"], f"{entry['id']} needs does_not_apply_when"
            )

    def test_registry_references_exist(self) -> None:
        findings, policies = checker.validate_registry(ROOT, checker.load_registry(ROOT))
        failures = [item.render() for item in findings if item.severity == "fail"]
        self.assertEqual(failures, [])
        self.assertEqual(sorted(policies), sorted(checker.REQUIRED_POLICY_IDS))
        for entry in checker.load_registry(ROOT)["policies"]:
            for skill in entry["scope"]["skills"]:
                path = ROOT / ".agents" / "skills" / skill / "SKILL.md"
                self.assertTrue(path.is_file(), f"{skill} is not an installed Skill")

    def test_registry_is_never_scanned_as_a_document(self) -> None:
        scanned = {document.relative for document in checker.scan_documents(ROOT)}
        self.assertNotIn(checker.REGISTRY_RELATIVE, scanned)
        self.assertFalse([item for item in scanned if item.startswith(checker.REGISTRY_DIRECTORY)])


class RealBundlePolicyTests(unittest.TestCase):
    """The current repository state must pass the gate."""

    def test_real_bundle_passes(self) -> None:
        report = checker.run(ROOT)
        failures = [
            item for item in report["findings"] if item["severity"] in {"fail", "unknown"}
        ]
        self.assertEqual(failures, [], json.dumps(failures, ensure_ascii=False, indent=2))
        self.assertTrue(report["passed"])
        self.assertEqual(report["unknown_count"], 0)
        self.assertEqual(sorted(report["policies"]), sorted(checker.REQUIRED_POLICY_IDS))
        self.assertGreater(report["documents_scanned"], 0)

    def test_conflict_topics_are_scoped_by_the_registry(self) -> None:
        report = checker.run(ROOT)
        topics = {item["policy"]: item for item in report["topics"]}
        style = topics["external-style-skills"]
        self.assertEqual(style["status"], "ok")
        self.assertTrue(style["scoped"])
        self.assertGreaterEqual(style["allow_evidence"], 1)
        self.assertGreaterEqual(style["deny_evidence"], 1)

    def test_cli_returns_zero_and_writes_json(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "policy-consistency.json"
            with contextlib.redirect_stdout(io.StringIO()) as buffer:
                code = checker.main(["--root", str(ROOT), "--output", str(output)])
            self.assertEqual(code, 0)
            self.assertIn('"passed": true', buffer.getvalue())
            payload = json.loads(output.read_text(encoding="utf-8"))
            self.assertTrue(payload["passed"])
            self.assertEqual(payload["registry"], checker.REGISTRY_RELATIVE)

    def test_conflict_sites_cite_the_unified_policy(self) -> None:
        sites = {
            ".agents/skills/qimen-trust/references/refine-mode.md": ["external-style-skills", "external-write-scope"],
            ".agents/skills/qimen-typesetter/references/workflow.md": ["external-style-skills"],
            ".agents/skills/qimen-typesetter/references/standalone-workflow.md": [
                "external-style-skills"
            ],
        }
        for relative, policies in sites.items():
            text = (ROOT / relative).read_text(encoding="utf-8")
            self.assertIn(checker.REGISTRY_RELATIVE, text, relative)
            for policy in policies:
                self.assertIn(policy, text, f"{relative} must cite {policy}")

    def test_humanizer_fallback_matches_nature_fallback_shape(self) -> None:
        trust = (ROOT / ".agents" / "skills" / "qimen-trust" / "references" / "refine-mode.md").read_text(
            encoding="utf-8"
        )
        argument = (ROOT / ".agents" / "skills" / "qimen-argument" / "references" / "refine-mode.md").read_text(
            encoding="utf-8"
        )
        self.assertIn("NATURE_SKILL_UNAVAILABLE", argument)
        self.assertIn("HUMANIZER_SKILL_UNAVAILABLE", trust)
        self.assertIn("不得静默跳过", trust)


class ContradictionDetectionTests(unittest.TestCase):
    """A synthetic bundle proves the gate can fail."""

    def _write(self, root: Path, relative: str, text: str) -> None:
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _bundle(self, temporary: str, *, trust_body: str, typesetter_body: str) -> Path:
        root = Path(temporary)
        self._write(root, checker.REGISTRY_RELATIVE, fixture_registry())
        self._write(
            root,
            f".agents/skills/{FIXTURE_SKILL}/SKILL.md",
            "# fixture skill\n\n本 Skill 的边界见 "
            f"{REGISTRY_CITATION} 的 `external-style-skills`。\n\n{trust_body}\n",
        )
        self._write(root, FIXTURE_TYPESETTER_REFERENCE, f"# fixture workflow\n\n{typesetter_body}\n")
        return root

    def test_contradicting_rules_fail(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._bundle(
                temporary,
                trust_body="- 冻结 Claim 强度后可以调用 `humanizer-zh` 改善自然度。",
                typesetter_body="- 正式论文主线不得触发或依赖外部 `humanizer`、`paper-spine`。",
            )
            report = checker.run(root)
            codes = {item["code"] for item in report["findings"]}
            self.assertFalse(report["passed"])
            self.assertIn("TOPIC_CONTRADICTION", codes)
            self.assertIn("SELF_DEFINED_RULE", codes)
            contradiction = next(
                item for item in report["findings"] if item["code"] == "TOPIC_CONTRADICTION"
            )
            self.assertEqual(contradiction["policy"], "external-style-skills")
            self.assertIn("humanizer", contradiction["detail"])
            topics = {item["policy"]: item for item in report["topics"]}
            self.assertEqual(topics["external-style-skills"]["status"], "conflict")

    def test_scoped_rules_pass(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._bundle(
                temporary,
                trust_body=(
                    "- 冻结 Claim 强度后可以调用 `humanizer-zh` 改善自然度；"
                    f"作用域见 {REGISTRY_CITATION} 的 `external-style-skills`。"
                ),
                typesetter_body=(
                    "- 正式论文主线不得触发或依赖外部 `humanizer`；"
                    f"作用域见 {REGISTRY_CITATION} 的 `external-style-skills`。"
                ),
            )
            report = checker.run(root)
            failures = [
                item for item in report["findings"] if item["severity"] in {"fail", "unknown"}
            ]
            self.assertEqual(failures, [], json.dumps(failures, ensure_ascii=False, indent=2))
            self.assertTrue(report["passed"])

    def test_unclassifiable_stance_is_unknown_and_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = self._bundle(
                temporary,
                trust_body="- `humanizer-zh` 的权限由团队当场决定。",
                typesetter_body="- 本阶段无跨技能规则。",
            )
            report = checker.run(root)
            codes = {item["code"] for item in report["findings"]}
            self.assertFalse(report["passed"])
            self.assertIn("UNKNOWN_TOPIC_STANCE", codes)
            self.assertEqual(report["unknown_count"], 1)

    def test_missing_registry_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            report = checker.run(Path(temporary))
            self.assertFalse(report["passed"])
            self.assertEqual(report["findings"][0]["code"], "REGISTRY_UNREADABLE")

    def test_duplicate_policy_id_is_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            duplicated = fixture_registry().replace(
                "  - id: provider-authority", "  - id: external-style-skills"
            )
            self._write(root, checker.REGISTRY_RELATIVE, duplicated)
            self._write(root, f".agents/skills/{FIXTURE_SKILL}/SKILL.md", "# fixture\n")
            report = checker.run(root)
            codes = {item["code"] for item in report["findings"]}
            self.assertFalse(report["passed"])
            self.assertIn("REGISTRY_POLICY_ID_DUPLICATE", codes)

    def test_missing_binding_citation_fails(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            self._write(root, checker.REGISTRY_RELATIVE, fixture_registry())
            self._write(
                root,
                f".agents/skills/{FIXTURE_SKILL}/SKILL.md",
                "# fixture skill without any policy citation\n",
            )
            report = checker.run(root)
            codes = {item["code"] for item in report["findings"]}
            self.assertFalse(report["passed"])
            self.assertIn("UNBOUND_POLICY_SITE", codes)


class RegistrySubsetParserTests(unittest.TestCase):
    """The registry loader must fail loudly instead of guessing."""

    def test_tabs_are_rejected(self) -> None:
        with self.assertRaises(checker.RegistryError):
            checker.parse_registry_text("version: 1\n\tpolicies: []\n")

    def test_unterminated_flow_sequence_is_rejected(self) -> None:
        with self.assertRaises(checker.RegistryError):
            checker.parse_registry_text("version: 1\npolicies: [a, b\n")

    def test_duplicate_keys_are_rejected(self) -> None:
        with self.assertRaises(checker.RegistryError):
            checker.parse_registry_text("version: 1\nversion: 2\n")


if __name__ == "__main__":
    unittest.main()
