from __future__ import annotations

import unittest
from pathlib import Path
from unittest.mock import patch

from scripts import release_check


ROOT = Path(__file__).resolve().parents[1]


class RepositoryHygieneTests(unittest.TestCase):
    def test_ignore_contract_covers_generated_and_environment_paths(self) -> None:
        lines = {
            line.strip()
            for line in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.startswith("#")
        }
        required = {
            "__pycache__/",
            ".pytest_cache/",
            ".mypy_cache/",
            ".ruff_cache/",
            "*.py[cod]",
            "*.egg-info/",
            ".venv/",
            "venv/",
            "env/",
            "work/",
            "workspace/*",
            "outputs/",
            "reports/",
            "dist/",
            "build/",
            "tmp/",
            "temp/",
        }
        self.assertFalse(required - lines)

    def test_no_generated_artifact_is_tracked(self) -> None:
        tracked = [
            "src/cumcm_lab/cli.py",
            "tests/test_repository_hygiene.py",
            "templates/results-manifest.json",
        ]
        with patch.object(release_check, "git_files", return_value=tracked):
            suspects = [
                path
                for path in release_check.git_files()
                if any(
                    pattern.search(path)
                    for pattern in release_check.TRACKED_GENERATED_PATTERNS
                )
            ]
            self.assertEqual(suspects, [])
        self.assertTrue(
            any(
                pattern.search("reports/module-complexity.json")
                for pattern in release_check.TRACKED_GENERATED_PATTERNS
            )
        )

    def test_declared_reference_images_are_not_generated_artifacts(self) -> None:
        self.assertFalse(
            release_check.is_tracked_generated(
                "docs/assets/showcase/qimen-banner.png"
            )
        )
        self.assertFalse(
            release_check.is_tracked_generated("benchmarks/case/expected-figure.png")
        )
        self.assertFalse(
            release_check.is_tracked_generated("work/frozen-historical-run/result.json")
        )
        self.assertTrue(release_check.is_tracked_generated("outputs/figure.png"))

    def test_repository_count_categories_are_explicit(self) -> None:
        tracked = [
            "README.md",
            "src/cumcm_lab/cli.py",
            "scripts/release_check.py",
            "tests/test_repository_hygiene.py",
        ]
        with patch.object(release_check, "git_files", return_value=tracked):
            counts = release_check.repository_counts()
        expected = {
            "git_tracked",
            "source_and_config",
            "python_source",
            "test_files",
            "docs_and_knowledge",
            "generated_artifacts",
            "git_internal",
            "cache_files",
            "total_filesystem",
        }
        self.assertEqual(set(counts), expected)
        self.assertGreater(counts["git_tracked"], 0)


if __name__ == "__main__":
    unittest.main()
