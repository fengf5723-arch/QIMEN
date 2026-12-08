# Artifact Index v2

Artifact Index v2 makes shared terminal evidence auditable after later
experiments update fixed workspace paths. New terminal experiments write v2;
historical v1 indexes remain read-only and are never upgraded automatically.

## Categories and policies

| Category | Example | Verification |
| --- | --- | --- |
| `immutable_experiment` | `experiment.json`, `run-summary.json`, experiment-numbered tables | current path, size, and SHA-256 |
| `shared_mutable` | result manifest, state, fixed paper/review/analysis files | immutable experiment snapshot |
| `derived_snapshot` | a file already inside the experiment snapshot tree | strict current hash |
| `external_input` | large raw/external data registered directly | strict original metadata/hash; no automatic bulk copy |

Every v2 record contains a role, kind, category, original path and runtime
hash/size, optional snapshot path and hash/size, content type, optional document
Schema version, and an explicit verification policy. Unknown versions,
categories, policies, path traversal, conflicting roles, and project escapes
are rejected.

## Terminal snapshot order

```text
domain execution and validation
→ shared manifest/paper/review writes
→ state transition and terminal warning snapshot
→ final experiment detail
→ atomic shared-file snapshots
→ Artifact Index v2
→ strict index verification
```

Successful experiments automatically include
`snapshots/outputs/results-manifest.json` and
`snapshots/state/project-state.yaml` when those terminal files exist. Other
registered shared files retain their project-relative layout below:

```text
experiments/runs/<EXP>/snapshots/
├── analysis/
├── outputs/
├── paper/generated/
├── review/
└── state/
```

Only files actually referenced by the experiment are copied. Snapshot writes
use a same-directory temporary file, flush before replace, reject project
escapes and symlink sources, and never replace different existing snapshot
bytes. A later change to the shared source does not invalidate the historical
experiment; a changed snapshot does.

## Validation

```powershell
python scripts/validate_artifacts.py --project <project>
python scripts/validate_artifacts.py --project <project> --experiment <EXP>
```

The validator dispatches by index version. It prints `legacy v1` for old
indexes, validates v2 structure and hashes, and validates result-manifest and
state snapshots against their Schemas. For a successful modeling result
snapshot, the question's `source_experiment` must equal the indexed experiment.
A downstream `paper_strategy` experiment instead checks that the snapshot still
points to the model experiment recorded in its own `source_experiment` field;
paper enhancement must not replace the mathematical result source.

## v1 migration boundary

```powershell
python scripts/migrate_artifact_index.py `
  --project <project> `
  --experiment <EXP> `
  --dry-run
```

The migration script still provides only a read-only plan (`--dry-run` is required). A v1 shared file is recoverable only if
its current SHA-256 still equals the v1 runtime SHA-256. Missing or changed
historical bytes cannot be guessed, reconstructed, or relabelled as an
immutable snapshot. The command never writes an index or historical run.
