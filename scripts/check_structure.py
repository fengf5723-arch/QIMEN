"""Check the QIMEN repository structure and skill metadata."""

from __future__ import annotations

import argparse
import json
import os
import re
from pathlib import Path


DEFAULT_ROOT = Path(__file__).resolve().parents[1]


def discover_skills(root: Path = DEFAULT_ROOT) -> tuple[str, ...]:
    """Discover the existing Skill directories from their canonical SKILL.md."""

    skill_root = root / ".agents" / "skills"
    if not skill_root.is_dir():
        return ()
    return tuple(
        path.name
        for path in sorted(skill_root.iterdir(), key=lambda item: item.name)
        if path.is_dir() and (path / "SKILL.md").is_file()
    )


SKILLS = discover_skills()

REQUIRED_DIRECTORIES = (
    ".agents/skills",
    "config",
    "docs",
    "references/models",
    "references/data",
    "references/validation",
    "references/paper",
    "references/rules",
    "references/training",
    "schemas",
    "templates",
    "scripts",
    "evals/cases",
    "evals/rubrics",
    "workspace",
    "src/cumcm_lab/io",
    "src/cumcm_lab/audit",
    "src/cumcm_lab/prediction",
    "src/cumcm_lab/optimization",
    "src/cumcm_lab/optimization/solvers",
    "src/cumcm_lab/optimization/structures",
    "src/cumcm_lab/evaluation",
    "src/cumcm_lab/statistics",
    "src/cumcm_lab/statistics/workflows",
    "src/cumcm_lab/experiments",
    "src/cumcm_lab/workflows",
    "src/cumcm_lab/schemas",
    "src/cumcm_lab/reporting",
    "tests",
    "tests/golden/statistics",
    "evals/fixtures",
    "evals/fixtures/optimization",
    "evals/fixtures/evaluation",
    "evals/fixtures/statistics",
    "evals/fixtures/paper-quality",
    "integrations/nature-skills",
    "src/cumcm_lab/paper_strategy",
    "src/cumcm_lab/history",
    "references/history",
    "knowledge/cumcm-history",
    "knowledge/cumcm-history/progress",
    "knowledge/cumcm-history/index",
    "evals/history-corpus",
    "evals/topic-selection",
    "evals/topic-selection/fixtures",
    "evals/topic-selection/expected",
    "evals/topic-selection/results",
    "human",
    "knowledge/cumcm-history/ab-analysis",
)

REQUIRED_FILES = (
    "AGENTS.md",
    "README.md",
    "CHANGELOG.md",
    "pyproject.toml",
    "config/modes.yaml",
    "config/solver-registry.yaml",
    "config/output-conventions.md",
    "references/INDEX.md",
    "references/routing-index.yaml",
    "references/modeling-workflow.md",
    "references/tools-and-solvers.md",
    "references/models/model-selection.md",
    "references/models/prediction.md",
    "references/models/evaluation.md",
    "references/models/optimization.md",
    "references/models/statistics.md",
    "references/models/classification-clustering.md",
    "references/models/graph-network.md",
    "references/models/differential-equations.md",
    "references/models/stochastic-simulation.md",
    "references/models/machine-learning.md",
    "references/data/data-analysis.md",
    "references/validation/model-validation.md",
    "references/paper/paper-writing.md",
    "references/paper/review-framework.md",
    "references/rules/rules-index.yaml",
    "references/rules/competition-compliance.md",
    "references/rules/ai-usage-policy.md",
    "references/training/prediction-training.md",
    "schemas/project-input.schema.json",
    "schemas/project-state.schema.json",
    "schemas/experiment.schema.json",
    "schemas/result-manifest.schema.json",
    "schemas/ai-usage.schema.json",
    "schemas/prediction-config.schema.json",
    "schemas/optimization-config.schema.json",
    "schemas/evaluation-config.schema.json",
    "schemas/statistics-config.schema.json",
    "schemas/history-task.schema.json",
    "schemas/history-problem.schema.json",
    "schemas/history-attachment.schema.json",
    "schemas/history-index.schema.json",
    "schemas/warning.schema.json",
    "schemas/artifact-index.schema.json",
    "schemas/claim-ledger.schema.json",
    "templates/project.yaml",
    "templates/project-state.yaml",
    "templates/problem-map.md",
    "templates/assumptions.md",
    "templates/model-candidates.md",
    "templates/experiment-registry.csv",
    "templates/decision-log.md",
    "templates/results-manifest.json",
    "templates/paper-draft.md",
    "templates/review-report.md",
    "templates/ai-interaction-log.md",
    "scripts/build_cumcm_history.py",
    "scripts/search_cumcm_history.py",
    "scripts/run_history_tests.py",
    "scripts/run_history_external_checks.py",
    "scripts/build_history_acceptance_report.py",
    "scripts/validate_cumcm_history.py",
    "scripts/build_topic_selection_assets.py",
    "references/history/cumcm-problem-index.md",
    "references/history/cumcm-taxonomy.md",
    "references/history/cumcm-model-routing.md",
    "references/history/cumcm-common-failures.md",
    "references/history/cumcm-validation-patterns.md",
    "references/history/cumcm-data-patterns.md",
    "human/team-profile.yaml",
    "evals/rubrics/topic-selection-rubric.yaml",
    "evals/topic-selection/rubric.yaml",
    "evals/topic-selection/results/summary.json",
    "evals/topic-selection/results/report.md",
    "knowledge/cumcm-history/competition-group-policy.json",
    "knowledge/cumcm-history/competition-group-audit.csv",
    "knowledge/cumcm-history/v0.7.0-ab-candidates.csv",
    "knowledge/cumcm-history/v0.7.0-ab-candidates.md",
    "knowledge/cumcm-history/ab-analysis/ab-problem-list.csv",
    "knowledge/cumcm-history/ab-analysis/ab-question-list.csv",
    "knowledge/cumcm-history/ab-analysis/a-topic-patterns.md",
    "knowledge/cumcm-history/ab-analysis/b-topic-patterns.md",
    "knowledge/cumcm-history/ab-analysis/a-vs-b-comparison.csv",
    "knowledge/cumcm-history/ab-analysis/a-vs-b-comparison.md",
    "knowledge/cumcm-history/ab-analysis/recent-ab-trends.md",
    "knowledge/cumcm-history/ab-analysis/ab-skill-coverage.csv",
    "knowledge/cumcm-history/ab-analysis/ab-capability-gaps.csv",
    "knowledge/cumcm-history/ab-analysis/ab-risk-report.md",
    "templates/prediction-config.yaml",
    "templates/prediction-paper-template.md",
    "templates/optimization-config.yaml",
    "templates/optimization-problem.yaml",
    "templates/optimization-paper-template.md",
    "templates/evaluation-config.yaml",
    "templates/evaluation-indicators.yaml",
    "templates/statistics-config.yaml",
    "templates/statistics-variables.yaml",
    "templates/hypotheses.yaml",
    "templates/ahp-pairwise-matrix.csv",
    "templates/fuzzy-membership.yaml",
    "templates/warnings.json",
    "templates/claim-ledger.json",
    "templates/author-profile.yaml",
    "scripts/init_project.py",
    "scripts/check_structure.py",
    "scripts/validate_state.py",
    "scripts/validate_results.py",
    "scripts/run_evals.py",
    "scripts/generate_prediction_fixture.py",
    "scripts/generate_optimization_fixtures.py",
    "scripts/generate_evaluation_fixtures.py",
    "scripts/generate_statistics_fixtures.py",
    "scripts/audit_module_complexity.py",
    "scripts/check_dependencies.py",
    "scripts/release_check.py",
    "scripts/audit_statistics_workflow.py",
    "scripts/check_statistics_equivalence.py",
    "scripts/validate_artifacts.py",
    "scripts/migrate_artifact_index.py",
    "scripts/lint_paper_numbers.py",
    "scripts/lint_paper_language.py",
    "scripts/check_paper_smoke.py",
    "docs/repository-layout.md",
    "docs/architecture.md",
    "docs/module-ownership.md",
    "docs/workflow-contracts.md",
    "docs/schema-versioning.md",
    "docs/testing-strategy.md",
    "docs/artifact-index-v2.md",
    "src/cumcm_lab/__init__.py",
    "src/cumcm_lab/cli.py",
    "src/cumcm_lab/topic_selection.py",
    "src/cumcm_lab/history/competition.py",
    "src/cumcm_lab/history/topic_assets.py",
    "src/cumcm_lab/io/__init__.py",
    "src/cumcm_lab/io/tabular.py",
    "src/cumcm_lab/audit/__init__.py",
    "src/cumcm_lab/audit/time_series.py",
    "src/cumcm_lab/prediction/__init__.py",
    "src/cumcm_lab/prediction/base.py",
    "src/cumcm_lab/prediction/baselines.py",
    "src/cumcm_lab/prediction/config.py",
    "src/cumcm_lab/prediction/statistical.py",
    "src/cumcm_lab/prediction/features.py",
    "src/cumcm_lab/prediction/ml_models.py",
    "src/cumcm_lab/prediction/backtesting.py",
    "src/cumcm_lab/prediction/metrics.py",
    "src/cumcm_lab/prediction/selection.py",
    "src/cumcm_lab/prediction/pipeline.py",
    "src/cumcm_lab/optimization/__init__.py",
    "src/cumcm_lab/optimization/types.py",
    "src/cumcm_lab/optimization/problem.py",
    "src/cumcm_lab/optimization/variables.py",
    "src/cumcm_lab/optimization/expressions.py",
    "src/cumcm_lab/optimization/constraints.py",
    "src/cumcm_lab/optimization/objectives.py",
    "src/cumcm_lab/optimization/config.py",
    "src/cumcm_lab/optimization/scaling.py",
    "src/cumcm_lab/optimization/validation.py",
    "src/cumcm_lab/optimization/baselines.py",
    "src/cumcm_lab/optimization/selection.py",
    "src/cumcm_lab/optimization/sensitivity.py",
    "src/cumcm_lab/optimization/multiobjective.py",
    "src/cumcm_lab/optimization/pipeline.py",
    "src/cumcm_lab/optimization/solvers/__init__.py",
    "src/cumcm_lab/optimization/solvers/base.py",
    "src/cumcm_lab/optimization/solvers/registry.py",
    "src/cumcm_lab/optimization/solvers/scipy_adapter.py",
    "src/cumcm_lab/optimization/solvers/enumeration.py",
    "src/cumcm_lab/optimization/solvers/highs_adapter.py",
    "src/cumcm_lab/optimization/solvers/pulp_adapter.py",
    "src/cumcm_lab/optimization/solvers/ortools_adapter.py",
    "src/cumcm_lab/optimization/solvers/optional_commercial.py",
    "src/cumcm_lab/optimization/structures/__init__.py",
    "src/cumcm_lab/optimization/structures/assignment.py",
    "src/cumcm_lab/optimization/structures/transportation.py",
    "src/cumcm_lab/optimization/structures/knapsack.py",
    "src/cumcm_lab/optimization/structures/covering.py",
    "src/cumcm_lab/optimization/structures/facility.py",
    "src/cumcm_lab/optimization/structures/network.py",
    "src/cumcm_lab/experiments/__init__.py",
    "src/cumcm_lab/experiments/registry.py",
    "src/cumcm_lab/experiments/manifest.py",
    "src/cumcm_lab/experiments/state.py",
    "src/cumcm_lab/experiments/warnings.py",
    "src/cumcm_lab/workflows/__init__.py",
    "src/cumcm_lab/workflows/context.py",
    "src/cumcm_lab/workflows/environment.py",
    "src/cumcm_lab/workflows/evidence.py",
    "src/cumcm_lab/workflows/artifacts.py",
    "src/cumcm_lab/workflows/gates.py",
    "src/cumcm_lab/workflows/failures.py",
    "src/cumcm_lab/workflows/lifecycle.py",
    "src/cumcm_lab/workflows/artifact_migrations.py",
    "src/cumcm_lab/schemas/__init__.py",
    "src/cumcm_lab/schemas/versioning.py",
    "src/cumcm_lab/reporting/__init__.py",
    "src/cumcm_lab/reporting/figures.py",
    "src/cumcm_lab/reporting/tables.py",
    "src/cumcm_lab/reporting/paper_renderer.py",
    "src/cumcm_lab/reporting/optimization_outputs.py",
    "src/cumcm_lab/reporting/evaluation_outputs.py",
    "src/cumcm_lab/reporting/statistics_outputs.py",
    "src/cumcm_lab/evaluation/__init__.py",
    "src/cumcm_lab/evaluation/types.py",
    "src/cumcm_lab/evaluation/config.py",
    "src/cumcm_lab/evaluation/indicators.py",
    "src/cumcm_lab/evaluation/audit.py",
    "src/cumcm_lab/evaluation/transforms.py",
    "src/cumcm_lab/evaluation/normalization.py",
    "src/cumcm_lab/evaluation/weights.py",
    "src/cumcm_lab/evaluation/entropy.py",
    "src/cumcm_lab/evaluation/critic.py",
    "src/cumcm_lab/evaluation/ahp.py",
    "src/cumcm_lab/evaluation/weighted_score.py",
    "src/cumcm_lab/evaluation/topsis.py",
    "src/cumcm_lab/evaluation/fuzzy.py",
    "src/cumcm_lab/evaluation/pca_score.py",
    "src/cumcm_lab/evaluation/comparison.py",
    "src/cumcm_lab/evaluation/stability.py",
    "src/cumcm_lab/evaluation/validation.py",
    "src/cumcm_lab/evaluation/selection.py",
    "src/cumcm_lab/evaluation/pipeline.py",
    "src/cumcm_lab/statistics/__init__.py",
    "src/cumcm_lab/statistics/types.py",
    "src/cumcm_lab/statistics/config.py",
    "src/cumcm_lab/statistics/variables.py",
    "src/cumcm_lab/statistics/audit.py",
    "src/cumcm_lab/statistics/descriptive.py",
    "src/cumcm_lab/statistics/correlations.py",
    "src/cumcm_lab/statistics/multicollinearity.py",
    "src/cumcm_lab/statistics/hypotheses.py",
    "src/cumcm_lab/statistics/effect_sizes.py",
    "src/cumcm_lab/statistics/multiple_testing.py",
    "src/cumcm_lab/statistics/linear_regression.py",
    "src/cumcm_lab/statistics/regularization.py",
    "src/cumcm_lab/statistics/logistic_regression.py",
    "src/cumcm_lab/statistics/anova.py",
    "src/cumcm_lab/statistics/diagnostics.py",
    "src/cumcm_lab/statistics/intervals.py",
    "src/cumcm_lab/statistics/bootstrap.py",
    "src/cumcm_lab/statistics/comparison.py",
    "src/cumcm_lab/statistics/validation.py",
    "src/cumcm_lab/statistics/selection.py",
    "src/cumcm_lab/statistics/_workflow_context.py",
    "src/cumcm_lab/statistics/_workflow_inputs.py",
    "src/cumcm_lab/statistics/_workflow_methods.py",
    "src/cumcm_lab/statistics/_workflow_finalize.py",
    "src/cumcm_lab/statistics/pipeline.py",
    "src/cumcm_lab/statistics/workflows/__init__.py",
    "src/cumcm_lab/statistics/workflows/contracts.py",
    "src/cumcm_lab/statistics/workflows/dispatcher.py",
    "src/cumcm_lab/statistics/workflows/common.py",
    "src/cumcm_lab/statistics/workflows/data.py",
    "src/cumcm_lab/statistics/workflows/evidence.py",
    "src/cumcm_lab/statistics/workflows/regression.py",
    "src/cumcm_lab/statistics/workflows/logistic.py",
    "src/cumcm_lab/statistics/workflows/one_sample.py",
    "src/cumcm_lab/statistics/workflows/group_comparison.py",
    "src/cumcm_lab/statistics/workflows/paired_comparison.py",
    "src/cumcm_lab/statistics/workflows/descriptive.py",
    "src/cumcm_lab/statistics/workflows/correlation.py",
    "src/cumcm_lab/statistics/workflows/contingency.py",
    "src/cumcm_lab/statistics/workflows/proportion.py",
    "src/cumcm_lab/statistics/workflows/posthoc.py",
    "src/cumcm_lab/statistics/workflows/robustness.py",
    "src/cumcm_lab/paper_strategy/__init__.py",
    "src/cumcm_lab/paper_strategy/types.py",
    "src/cumcm_lab/paper_strategy/config.py",
    "src/cumcm_lab/paper_strategy/human_reasoning.py",
    "src/cumcm_lab/paper_strategy/model_choice.py",
    "src/cumcm_lab/paper_strategy/innovation.py",
    "src/cumcm_lab/paper_strategy/interpretation.py",
    "src/cumcm_lab/paper_strategy/claim_ledger.py",
    "src/cumcm_lab/paper_strategy/abstract_builder.py",
    "src/cumcm_lab/paper_strategy/figure_contract.py",
    "src/cumcm_lab/paper_strategy/number_lint.py",
    "src/cumcm_lab/paper_strategy/language_lint.py",
    "src/cumcm_lab/paper_strategy/nature_adapter.py",
    "src/cumcm_lab/paper_strategy/revision_audit.py",
    "src/cumcm_lab/paper_strategy/reviewer.py",
    "src/cumcm_lab/paper_strategy/defense.py",
    "src/cumcm_lab/paper_strategy/validation.py",
    "src/cumcm_lab/paper_strategy/experiment.py",
    "src/cumcm_lab/paper_strategy/pipeline.py",
    "src/cumcm_lab/reviewer_trust.py",
    "integrations/nature-skills/README.md",
    "integrations/nature-skills/discovery.py",
    "integrations/nature-skills/contracts.py",
    "integrations/nature-skills/routing.yaml",
    "integrations/nature-skills/handoff.py",
    "integrations/nature-skills/result_import.py",
    "integrations/nature-skills/revision_audit.py",
    "tests/test_metrics.py",
    "tests/test_backtesting.py",
    "tests/test_baselines.py",
    "tests/test_data_audit.py",
    "tests/test_experiment_registry.py",
    "tests/test_results_manifest.py",
    "tests/test_paper_renderer.py",
    "tests/test_prediction_pipeline.py",
    "tests/test_optimization_model.py",
    "tests/test_optimization_solvers.py",
    "tests/test_optimization_structures.py",
    "tests/test_optimization_manifest_renderer.py",
    "tests/test_warning_registry.py",
    "tests/test_evaluation_config_selection.py",
    "tests/test_evaluation_indicators.py",
    "tests/test_evaluation_methods.py",
    "tests/test_evaluation_stability.py",
    "tests/test_evaluation_weights.py",
    "tests/test_stage5_project_integration.py",
    "tests/test_statistics_pure_core.py",
    "tests/test_statistics_regression_math.py",
    "tests/test_statistics_inference_math.py",
    "tests/test_statistics_manifest.py",
    "tests/test_statistics_workflow.py",
    "tests/test_statistics_dispatcher.py",
    "tests/test_statistics_executor_contract.py",
    "tests/test_statistics_equivalence.py",
    "tests/test_statistics_legacy_imports.py",
    "tests/test_artifact_index_v2.py",
    "tests/test_artifact_snapshot_integrity.py",
    "tests/test_artifact_v1_compatibility.py",
    "tests/test_artifact_path_security.py",
    "tests/test_artifact_migration_dry_run.py",
    "tests/test_human_reasoning.py",
    "tests/test_model_choice_evidence.py",
    "tests/test_innovation_evidence.py",
    "tests/test_result_interpretation.py",
    "tests/test_claim_ledger.py",
    "tests/test_paper_number_lint.py",
    "tests/test_paper_language_lint.py",
    "tests/test_abstract_builder.py",
    "tests/test_figure_contract.py",
    "tests/test_nature_discovery.py",
    "tests/test_nature_handoff.py",
    "tests/test_nature_revision_audit.py",
    "tests/test_paper_quality_rubric.py",
    "tests/test_paper_state_gates.py",
    "tests/test_defense_generation.py",
    "tests/test_paper_strategy_pipeline.py",
    "tests/test_paper_cli.py",
    "tests/test_competition_group_filter.py",
    "tests/test_topic_selection_rubric.py",
    "tests/test_topic_selection_a_analysis.py",
    "tests/test_topic_selection_b_analysis.py",
    "tests/test_topic_selection_c_fallback.py",
    "tests/test_topic_selection_profile.py",
    "tests/test_topic_selection_honesty.py",
    "tests/test_topic_selection_cli.py",
    "tests/test_topic_selection_history_eval.py",
    "tests/test_topic_selection_author_confirmation.py",
    "tests/golden/statistics/linear-regression-summary.json",
    "tests/golden/statistics/logistic-summary.json",
    "tests/golden/statistics/group-comparison-summary.json",
    "tests/golden/statistics/paired-comparison-summary.json",
    "tests/golden/statistics/failure-summary.json",
    "evals/README.md",
    "evals/cases/prediction-case.md",
    "evals/cases/optimization-case.md",
    "evals/cases/data-quality-case.md",
    "evals/cases/debugging-case.md",
    "evals/cases/paper-consistency-case.md",
    "evals/cases/prediction-end-to-end.md",
    "evals/cases/optimization-end-to-end.md",
    "evals/cases/evaluation-end-to-end.md",
    "evals/cases/statistics-end-to-end.md",
    "evals/rubrics/core-rubric.yaml",
    "evals/rubrics/prediction-rubric.yaml",
    "evals/rubrics/optimization-rubric.yaml",
    "evals/rubrics/evaluation-rubric.yaml",
    "evals/rubrics/statistics-rubric.yaml",
    "evals/rubrics/paper-quality-rubric.yaml",
    "evals/cases/paper-quality-end-to-end.md",
    "evals/fixtures/paper-quality/README.md",
    "evals/fixtures/paper-quality/fixtures-manifest.json",
    "evals/fixtures/optimization/README.md",
    "evals/fixtures/optimization/fixture-a-linear-production.json",
    "evals/fixtures/optimization/fixture-b-binary-knapsack.json",
    "evals/fixtures/optimization/fixture-c-assignment.json",
    "evals/fixtures/optimization/fixture-d-transportation.json",
    "evals/fixtures/optimization/fixture-e-infeasible.json",
    "evals/fixtures/optimization/fixture-f-unbounded.json",
    "evals/fixtures/optimization/fixture-g-multiobjective.json",
    "evals/fixtures/evaluation/README.md",
    "evals/fixtures/evaluation/fixtures-manifest.json",
    "evals/fixtures/evaluation/fixture-a-config.json",
    "evals/fixtures/evaluation/fixture-c-config.json",
    "evals/fixtures/evaluation/fixture-d-config.json",
    "evals/fixtures/evaluation/fixture-e-config.json",
    "evals/fixtures/evaluation/fixture-f-config.json",
    "evals/fixtures/evaluation/fixture-g-config.json",
    "workspace/README.md",
)

SCALE_IGNORED_DIRECTORIES = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".venv",
    "venv",
    "env",
    "work",
    "workspace",
    "outputs",
    "reports",
    "build",
    "dist",
    "tmp",
    "temp",
}


def parse_frontmatter(path: Path) -> tuple[dict[str, str], str]:
    """Parse the restricted name/description YAML frontmatter used by skills."""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    if not lines or lines[0].strip() != "---":
        raise ValueError("missing opening YAML delimiter")
    try:
        closing = lines.index("---", 1)
    except ValueError as exc:
        raise ValueError("missing closing YAML delimiter") from exc
    metadata: dict[str, str] = {}
    for line in lines[1:closing]:
        if not line.strip():
            continue
        if ":" not in line:
            raise ValueError(f"invalid frontmatter line: {line}")
        key, value = line.split(":", 1)
        metadata[key.strip()] = value.strip()
    return metadata, "\n".join(lines[closing + 1 :]).strip()


def check_skill(root: Path, skill: str) -> list[str]:
    """Return errors for one skill."""
    errors: list[str] = []
    path = root / ".agents" / "skills" / skill / "SKILL.md"
    if not path.is_file():
        return [f"missing skill: {path.relative_to(root)}"]
    try:
        metadata, body = parse_frontmatter(path)
    except (OSError, ValueError) as exc:
        return [f"{path.relative_to(root)}: {exc}"]
    if set(metadata) != {"name", "description"}:
        errors.append(f"{path.relative_to(root)}: frontmatter must contain only name/description")
    if metadata.get("name") != skill:
        errors.append(f"{path.relative_to(root)}: name must equal folder name")
    if not re.fullmatch(r"[a-z0-9-]{1,63}", metadata.get("name", "")):
        errors.append(f"{path.relative_to(root)}: invalid skill name")
    if len(metadata.get("description", "")) < 30:
        errors.append(f"{path.relative_to(root)}: description is not specific enough")
    if len(body) < 200 or "TODO" in body:
        errors.append(f"{path.relative_to(root)}: body is empty or still a TODO skeleton")
    for link in re.findall(r"\((\.\./[^)#]+)\)", body):
        if not (path.parent / link).resolve().is_file():
            errors.append(f"{path.relative_to(root)}: missing linked file {link}")
    openai_yaml = path.parent / "agents" / "openai.yaml"
    if not openai_yaml.is_file():
        errors.append(f"{path.relative_to(root)}: missing agents/openai.yaml")
    return errors


def check_json_files(root: Path) -> list[str]:
    """Check that JSON schemas/templates parse and have content."""
    errors: list[str] = []
    candidates = list((root / "schemas").glob("*.json"))
    candidates.append(root / "templates" / "results-manifest.json")
    for path in candidates:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"{path.relative_to(root)}: invalid JSON: {exc}")
            continue
        if not isinstance(value, dict) or not value:
            errors.append(f"{path.relative_to(root)}: expected a non-empty object")
    return errors


def check_routing_paths(root: Path) -> list[str]:
    """Check all explicit file paths in the routing index."""
    path = root / "references" / "routing-index.yaml"
    if not path.is_file():
        return []
    text = path.read_text(encoding="utf-8")
    references = set(
        re.findall(
            r"(?<![A-Za-z0-9_./-])(?:\.agents/skills/[A-Za-z0-9_-]+/references|references|config|schemas)/[A-Za-z0-9_./-]+\.(?:md|yaml|json)",
            text,
        )
    )
    return [
        f"routing-index.yaml: missing {item}"
        for item in references
        if not (root / item).is_file()
    ]


def count_repository_entries(root: Path) -> tuple[int, int]:
    """Count files/directories while pruning Git metadata and build caches."""
    file_count = 0
    directory_count = 0
    for _, directory_names, file_names in os.walk(root):
        directory_names[:] = [
            name
            for name in directory_names
            if (
                name not in SCALE_IGNORED_DIRECTORIES
                and not name.endswith(".egg-info")
            )
        ]
        directory_count += len(directory_names)
        file_count += len(file_names)
    return file_count, directory_count


def parse_args() -> argparse.Namespace:
    """Parse command-line arguments."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    return parser.parse_args()


def main() -> int:
    """Run all structure checks."""
    root = parse_args().root.resolve()
    errors: list[str] = []
    for relative in REQUIRED_DIRECTORIES:
        if not (root / relative).is_dir():
            errors.append(f"missing directory: {relative}")
    for relative in REQUIRED_FILES:
        path = root / relative
        if not path.is_file():
            errors.append(f"missing file: {relative}")
        elif path.stat().st_size == 0:
            errors.append(f"empty file: {relative}")
    skills = discover_skills(root)
    for skill in skills:
        errors.extend(check_skill(root, skill))
    errors.extend(check_json_files(root))
    errors.extend(check_routing_paths(root))

    if errors:
        print(f"[FAIL] {len(errors)} structure problem(s):")
        for error in errors:
            print(f"  - {error}")
        return 1

    files, directories = count_repository_entries(root)
    print(f"[OK] Structure check passed: {files} files, {directories} directories.")
    print(f"[OK] Validated {len(skills)} skill metadata blocks and routing references.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
