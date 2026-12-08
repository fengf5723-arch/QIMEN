# Schema versioning

`cumcm_lab.schemas.versioning` is the version dispatch and migration entry: existing documents use version `1`; Artifact Index uses `2` (reading v1 and v2, rejecting unknown future versions).

| Document | Version field | Rule |
| --- | --- | --- |
| project state | `state_version` | `1` required |
| result manifest | `manifest_version` | `1` required |
| warning registry/snapshot | `schema_version` | `1` required |
| experiment / domain configs | `schema_version` | `1` (missing = legacy v1) |
| claim ledger | `schema_version` | `1` required |
| artifact index | `artifact_index_version` | `2` default (`1` and `2` readable; see `docs/artifact-index-v2.md`) |

New schemas must register the version, provide a tested migration, keep old fixtures, and fail closed on unknown future versions.
