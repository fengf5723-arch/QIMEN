# Repository layout

Counts come from `scripts/release_check.py`; generated artifacts and Git internals are excluded from source counts.

| Area | Classification | Tracked |
| --- | --- | --- |
| `src/cumcm_lab/` | installable Python source | yes |
| `scripts/` | maintenance, contract, and validation scripts | yes |
| `.agents/skills/` | 13 Skill entrypoints and references | yes |
| `schemas/`, `templates/`, `config/` | JSON Schemas and project defaults | yes |
| `references/`, `docs/` | domain knowledge and developer docs | yes |
| `tests/`, `evals/` | unit/integration tests and eval rubrics/fixtures | yes |
| `workspace/README.md` | private-workspace policy placeholder | yes |
| `workspace/*/`, `work/`, `outputs/`, `reports/`, `build/`, `dist/`, `.git/` | private runs, regenerable outputs, Git DB | no |

## Counting rules

- Git-tracked count comes from `git ls-files`; Python source count excludes `tests/`.
- Documentation/knowledge count covers `docs/`, `references/`, tracked root Markdown, and Skill Markdown.
- Local/sibling workspaces and caches are never counted as source size.
