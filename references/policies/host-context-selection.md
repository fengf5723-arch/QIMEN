# Host task-guided context selection

This is retrieval policy, not a new Agent, model, or control of Transformer attention.
The host selects task-relevant materials first; the model reasons over the resulting
small packet using its own attention. No complete chat history or repository dump
is a default context source.

Before a distinct execution task, record CURRENT_GOAL, CURRENT_BLOCKER,
CHANGED_FILES, RELEVANT_DOMAIN, REQUIRED_EVIDENCE, FORBIDDEN_AREAS. Reuse that
short state until the goal/blocker/changes change; do not reload policy on every
tool call. Start from the repository map and a bounded metadata catalog of source
fragments; index construction costs must be recorded separately from retrieval.

`cumcm_lab.agent.context_selection.ContextSelection` ranks explicit candidates
using goal/concept-term relevance, blocker relevance, graph relations, changes,
recency, verified metadata, active module/domain, and history penalty. The term
and concept-label score is a semantic proxy; no embedding or neural ranking is
claimed. Metadata is not a scientific verification certificate.

Call `initial(limit=3..8)`. The host must read the packet, then call
`verdict(sufficient=..., missing=[...], reason=...)`. TRUE stops further loading
only when declared evidence and transitive upstream dependencies are present
and source hashes remain unchanged. Pass a task-owned independent source-contract
map as `critical_dependencies`; an edge missing from the catalog produces
`UNDECLARED_CRITICAL_DEPENDENCY` and blocks TRUE. Root CONTEXT_INDEX carries the
audited maps. This does not discover arbitrary dependencies outside that oracle;
an unregistered task needs its own source-contract audit before claiming coverage.
FALSE requires named missing items such as `official stage-2 rule` or
`experiment provenance`; `expand()` retrieves only candidates providing those
items or the exact missing dependency IDs. If none is in the allowed catalog,
report the gap rather than widen to the entire repository or old P2/P3 reports.

Forbidden paths apply even to required evidence. Source mismatch, context budget
overflow or missing critical dependencies block execution; never truncate essential
constraints, erase RAW_USER_INSIGHT, downgrade Evidence, or bypass Trust/Review.
Historical material is loaded only for a named current need/dependency.
SUPERSEDED entries are excluded; a SUPERSEDED source banner blocks even when
the catalog forgot the label. Ambiguous tasks without required evidence request
module, metric, experiment and version without a blind search. Read actual source
text before declaring sufficiency: a fragment label does not prove that its line
range includes the required rule or value. Name and retrieve truncated gaps.

Measure files/fragments actually read, cumulative serialized packet bytes, catalog
search calls, retrieval/validation time, and full-file hash-validation I/O bytes.
Report catalog-build cost separately. Exact request Token usage is recorded only
if a real provider returns it; host engineering usage is not a controlled A/B
denominator. Broad-context benchmarks use a bounded same-task candidate set,
not a whole repository. Correctness requires independent evidence/dependency
coverage checks plus host semantic judgment, not just equal hashes or fewer bytes.
