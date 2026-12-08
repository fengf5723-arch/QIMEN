# Testing strategy

## Test classes

| Class | Location | Writes |
| --- | --- | --- |
| unit & integration | `tests/test_*.py` | temporary directories only |
| statistics golden | `tests/golden/statistics/` + equivalence gate | disposable project |
| artifact & governance | `tests/test_artifact_*.py`, `tests/test_*contract*.py` | temporary directories |
| evaluation contracts | `evals/` | no |
| persistent / paper smokes | sibling `../work/*-smoke` | designated ignored workspaces |

## Execution policy

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
python -B -m unittest discover -s tests
```

- Tests must use isolated `TemporaryDirectory` roots and never mutate tracked fixtures, `data/raw/`, or user workspaces.
- Run with `PYTHONDONTWRITEBYTECODE=1` / `-B` so checks leave zero `__pycache__` in source.
- Optional numerical dependencies gate their own tests; never fabricate passes for missing packages.
- Historical smoke validation hashes the tree before and after to ensure read-only behavior.

## Release tiers (`scripts/release_check.py`)

- `--fast`: syntax, structure, evaluation contracts, version consistency, dependency boundaries, hygiene, statistics dispatcher, Artifact Index v2 contracts.
- `--full`: adds full `unittest` suite, skill validators, CLI help surfaces, golden equivalence, module complexity, and paper/domain smokes.
