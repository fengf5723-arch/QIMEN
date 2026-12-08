# Workflow contracts

All four domains follow the same lifecycle without sharing mathematical rules.

| Stage | Common contract | Domain-owned evidence |
| --- | --- | --- |
| configuration | parse, version-check, canonical hash | semantic config checks |
| data registration | project-relative path, SHA-256, immutable source claim | time/variable/indicator/problem rules |
| experiment identity | append-only `EXP-<Q>-<NNN>` | domain model name |
| pending | record before reading model inputs | planned baseline and candidates |
| audit | preserve findings and source evidence | temporal, feasibility, ranking, or sample audit |
| baseline | require a real simple comparator | naive forecast, feasible plan, equal weight, zero/mean baseline |
| main method | preserve actual runtime status | fit, solve, rank, or test |
| validation | common file/hash/status gates | backtest, feasibility, stability, diagnostics |
| warnings | freeze a per-experiment Schema-v1 snapshot | domain warning categories and remedies |
| artifact snapshot | atomically freeze referenced shared terminal files | declare domain output roles |
| manifest | update one question without cross-type overwrite | type-specific result payload |
| paper | render only manifest-backed claims; preserve source experiment | domain interpretation and confirmed author judgment |
| state | advance with real evidence and no unresolved high warning | domain completion gates |
| failure | preserve error/evidence, no successful manifest claim | diagnostic and next action |
| rollback | restore shared state/manifest/publication bytes | domain temporary outputs remain historical evidence |

## Invariants

1. A configuration failure before pending registration returns exit code 2 and
   may have no experiment.
2. Once pending exists, failure must remain registered.
3. A failed or rejected experiment cannot enter the successful result manifest.
4. Unknown future document versions are rejected.
5. Shared workflow code does not choose models or interpret results.
6. Existing public domain entry points and historical experiment documents stay
   readable.
7. New experiments write Artifact Index v2. Experiment-scoped outputs are
   strictly hash-checked. Referenced shared targets are copied below the
   experiment's `snapshots/` tree and the snapshot is strictly hash-checked;
   later source changes do not weaken historical verification.
8. Historical Artifact Index v1 remains read-only. Missing historical bytes
   are never fabricated, and old experiments are not automatically rewritten.
9. Snapshot creation failure prevents terminal success. A failed experiment
   records only evidence that actually exists and never fabricates a successful
   result-manifest, state, paper, or review snapshot.
10. Formal Paper Strategy remains downstream of `VALIDATED`. Explicit Fast Draft
    preparation may create non-authoritative candidates earlier without changing
    project state, result consumability, Claim authority or author approval. Technical generation may run
    with missing author input, but `PAPER_DRAFTED` requires H1/H3/H4/H5/H6,
    zero unsupported claims, zero untraced numbers, model/innovation/limitation
    evidence, and a non-rejected Nature status.
11. Nature revisions are untrusted external inputs until audited. They cannot
    overwrite Author content or silently change numbers, experiment IDs,
    citations, limitations, author views, causality, or optimality strength.
