"""Executable contracts for agent-facing Markdown (see scripts/check_agent_text.py)."""
from __future__ import annotations

import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import check_agent_text as cat  # noqa: E402


def _write(root: Path, rel: str, body: str) -> Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(body), encoding="utf-8")
    return path


class AgentTextCheckerUnitTests(unittest.TestCase):
    def test_broken_repo_path_is_reported_and_placeholders_are_ignored(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "scripts/real.py", "")
            doc = _write(root, "docs/a.md", """
                Use `scripts/real.py`, not `scripts/gone.py`.
                Output goes to `<project>/outputs/x.json` and `tests/test_*.py`.
                """)
            findings = cat.check_paths(doc, doc.read_text(encoding="utf-8"), root)
            self.assertEqual([f["detail"] for f in findings], ["scripts/gone.py"])

    def test_skill_local_reference_resolves_against_skill_dir(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, ".agents/skills/s/references/ok.md", "x")
            skill = _write(root, ".agents/skills/s/SKILL.md", "Read `references/ok.md` and `references/missing.md`.\n")
            findings = cat.check_paths(skill, skill.read_text(encoding="utf-8"), root)
            self.assertEqual([f["detail"] for f in findings], ["references/missing.md"])

    def test_duplicate_paragraph_across_files_is_reported(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            para = "This exact rule paragraph is long enough to count as a copied block. " * 4
            a = _write(root, "docs/a.md", para + "\n")
            b = _write(root, "docs/b.md", "Intro.\n\n" + para + "\n")
            files = {p: p.read_text(encoding="utf-8") for p in (a, b)}
            findings = cat.check_duplicates(files, root)
            self.assertEqual(len(findings), 1)
            self.assertIn("docs/a.md, docs/b.md", findings[0]["detail"])

    def test_unknown_qimen_subcommand_is_reported(self) -> None:
        doc = ROOT / "docs" / "__virtual__.md"
        files = {doc: "Run `qimen paper definitely-not-a-command --x` then `qimen doctor`.\n"}
        stats: dict = {}
        findings = cat.check_commands(files, ROOT, stats)
        self.assertEqual([f["detail"] for f in findings], ["qimen paper definitely-not-a-command"])
        self.assertEqual(stats["commands_checked"], 2)

    def test_unknown_symbol_is_reported_but_fstring_suffixes_count_as_defined(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "src/mod.py", 'def detect_result_type():\n    return f"{prefix}_READY"\n')
            doc = _write(root, "docs/a.md", "Use `detect_result_type()` not `ResultTypeDetector`; levels `B_READY`.\n")
            findings = cat.check_symbols({doc: doc.read_text(encoding="utf-8")}, root)
            self.assertEqual([f["detail"].split()[0] for f in findings], ["ResultTypeDetector"])

    def test_stale_version_only_applies_to_agent_reachable_text(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "pyproject.toml", 'version = "1.4.0"\n')
            agent = _write(root, "references/a.md", "`v0.3.0` CLI runs this; QIMEN 1.4.0 too.\n")
            history = _write(root, "docs/h.md", "Split happened in v0.5.2.\n")
            files = {p: p.read_text(encoding="utf-8") for p in (agent, history)}
            findings = cat.check_versions(files, {"references/a.md"}, root)
            self.assertEqual([(f["file"], f["detail"][:13]) for f in findings], [("references/a.md", "cites 'v0.3.0")])

    def test_skill_metadata_router_coverage_and_shadow_frontmatter(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, ".agents/skills/qimen-router/SKILL.md", "| x | qimen-a |\n| y | qimen-ghost |\n")
            _write(root, ".agents/skills/qimen-router/agents/openai.yaml",
                   'interface:\n  display_name: "R"\n  short_description: "r"\n  default_prompt: "use $qimen-router"\n')
            _write(root, ".agents/skills/qimen-a/SKILL.md", "a\n")
            _write(root, ".agents/skills/qimen-a/agents/openai.yaml",
                   'interface:\n  display_name: "A"\n  short_description: ""\n  default_prompt: "use it"\n')
            _write(root, ".agents/skills/qimen-b/SKILL.md", "b\n")
            _write(root, ".agents/skills/qimen-b/references/old.md", "name: qimen-b\ndescription: \"old\"\n")
            details = sorted(f"{f['rule']}:{f['detail']}" for f in cat.check_skills(root))
            self.assertIn("router-coverage:routes to non-existent qimen-ghost", details)
            self.assertIn("router-coverage:routing table omits qimen-b", details)
            self.assertIn("skill-metadata:short_description", details)
            self.assertIn("skill-metadata:default_prompt does not invoke $qimen-a", details)
            self.assertIn("skill-metadata:display_name", details)  # qimen-b has no openai.yaml
            self.assertTrue(any(d.startswith("shadow-frontmatter:") for d in details))


class RepositoryAgentTextContract(unittest.TestCase):
    def test_repository_agent_text_has_no_mechanical_findings(self) -> None:
        report = cat.run(ROOT, commands=True)
        rendered = "\n".join(f"{f['rule']} {f['file']}:{f['line']} {f['detail']}" for f in report["findings"])
        self.assertEqual(report["findings"], [], rendered)

    def test_every_agent_text_file_is_cited_by_an_agent_or_human_entry_point(self) -> None:
        report = cat.run(ROOT, commands=False)
        self.assertEqual(report["reachability"]["unreachable"], [],
                         "nobody cites these files; link them from an entry point or delete them")

    def test_agents_md_budget_tightened_to_1024_bytes(self) -> None:
        self.assertEqual(cat.ROOT_BUDGETS["AGENTS.md"], 1024)
        agents_size = (ROOT / "AGENTS.md").stat().st_size
        self.assertLessEqual(agents_size, 1024)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            _write(root, "AGENTS.md", "x" * 1025)
            findings = cat.check_budgets(root)
            self.assertEqual(len(findings), 1)
            self.assertEqual(findings[0]["rule"], "budget")
            self.assertEqual(findings[0]["file"], "AGENTS.md")


if __name__ == "__main__":
    unittest.main()
