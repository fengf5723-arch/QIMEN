# Modeling handoff and internal seed derivation

The current product target accepts a byte-preserved HUMAN_SEED through existing
Insight/Modeling. Authors own the seed, immutable meaning, and genuinely
incompatible core model choices; ordinary equations and mathematical closure
must not be returned as a user form. The internal derivation implementation is
`<BUNDLE_ROOT>/src/cumcm_lab/innovation_structure/derivation.py`.
It records evidence-bound candidates, dimensional checks, contradictions,
dependency invalidation and bounded retries. Unsupported derivation remains a
system capability failure, not HUMAN_REQUIRED. A source quotation is not proof
that a proposed mathematical model is correct.

The existing solve entry accepts `--derive-from-seed` with problem/insight files.
It writes an internal Structure Card and trace. Current built-in source-span
extraction alone cannot complete arbitrary mathematics; the internal callable
proposer/checker interface does not imply an installed autonomous LLM provider.
No unvalidated card is sent to downstream experiments or paper stages.

Generic dynamic numerical replay is implemented in
`<BUNDLE_ROOT>/src/cumcm_lab/innovation_structure/dynamic_execution.py`.
Version 2 definitions use named coordinates for vector state, bounded continuous
action schedules, explicit exogenous series and prehistory, causal delay kernels,
safe min/max, simultaneous transitions, constraints, accumulated and terminal
objectives. There is no Python eval or generated-code execution. This numerical
primitive neither certifies source grounding nor proves full real-task delivery.
It does not silently upgrade a v1 handoff; real dynamic handoff integration is
still required before claiming the seed-to-execution product is ready.

New derived fields retain AI_FORMALIZATION/AI_SUPPLEMENT/DATA_DERIVED or
LITERATURE_SUPPORTED provenance. USER_TRANSFERRED_PRINCIPLE is immutable and
is never relabelled USER_ORIGINAL. The legacy v1 parser below retains its
original compatibility rules; incompatible origins fail rather than being
silently rewritten.

## Legacy v1 compatibility scope

This is the formal interface for a mathematical model supplied by the user and
ChatGPT. It is not an autonomous free-form modeling interface.

In the legacy explicit-input path, the user and ChatGPT supplied problem interpretation, original innovation,
mathematical definitions, states, decisions, transitions, constraints,
objectives and major algorithm choices. QIMEN owns normalization, completeness
checks, data binding, implementation, baseline and experimental execution, and
the existing Evidence/Trust, writing, rendering and delivery checks. A role
assignment is not a claim that an untested full chain already works.

## Input and provenance

Use `<BUNDLE_ROOT>/templates/QIMEN_MODELING_HANDOFF.json` and
`<BUNDLE_ROOT>/schemas/modeling-handoff.schema.json`. The blank template is intentionally
invalid until completed. JSON and YAML are accepted by the strict serialization boundary and canonicalized to the same JSON-compatible object. Duplicate keys, aliases, non-finite values and malformed structure are rejected; syntax repairs require a separate preserved original and explicit diff.

Every scientific field is an envelope with `value` and `provenance`. Each item
inside a list is also an envelope, so mixed origins are not collapsed. Scalar
members inside an item inherit that item's provenance. Schema version and
purpose are protocol metadata, not scientific claims.

An envelope looks like:

```json
{
  "value": "exact supplied text",
  "provenance": {
    "origin": "USER_CHATGPT_FORMALIZATION",
    "source": "conversation-reference:message-and-section"
  }
}
```

Allowed origins: `USER_ORIGINAL`, `USER_CHATGPT_FORMALIZATION`, `AI_SUPPLEMENT`,
`OFFICIAL_PROBLEM`, `OFFICIAL_DATA`. A ChatGPT mathematical formalization is
not raw user innovation. `raw_user_insight` requires `USER_ORIGINAL` and a
`content_sha256` of its exact UTF-8 text, without trimming or newline changes.
It may contain an explicitly transferred general principle; provenance does
not assert that it is new to the particular task. Identity requires
`OFFICIAL_PROBLEM`; data binding rows require `OFFICIAL_DATA`; supplements
require `AI_SUPPLEMENT`. Sources must be named; empty/TODO sources block entry.

These declarations preserve attribution; they do not independently authenticate
authorship, official identity or mathematical correctness. Test fixtures carry
`purpose: TEST_FIXTURE` and must never count as real handoff acceptance.

The required fields are problem_identity, raw_user_insight, objects,
state_variables, decision_variables, observations, exogenous_inputs,
transition_equations, constraints, objectives, termination_conditions,
data_bindings, baseline_definition, innovation_claims, ai_supplements,
uncertainties and open_questions. The schema defines every row shape.

## Validation and supported execution

v1 binds the existing **finite-action, one-step evaluator**, not a newly added
solver. State variables have a name, object reference, unit and numeric initial
value. Decisions explicitly declare controllability and finite numeric values;
the Cartesian action set is limited to 1000 candidates. Exogenous inputs are
separate names, each with exactly one literal value or data binding.

Each state has exactly one simultaneous next-state expression. Only numeric
constants, declared names, +, -, *, /, unary signs and single comparisons are
supported. Calls, arbitrary Python, undefined variables, non-finite values and
multi-objective weights are rejected. One declared objective is evaluated after
the transition. Constraints are explicitly pre-action or state constraints;
state constraints are checked both initially and after transition. At least one
legal action and the declared legal baseline must exist.

`termination_conditions.value.steps` must equal 1 in this adapter. Longer
horizons, PDEs, symbolic solvers, stochastic policies or other unsupported
definitions return HANDOFF_READY=FALSE; they are never shortened or translated
into a different mathematical problem. Units are recorded, not dimensionally
proved. Observation descriptions do not create controllable sensing or implicit
numeric values; observations used in equations need an explicit supported
state/exogenous binding.

Data paths are relative to the supplied project root and cannot escape it,
including via symlinks. Bindings identify an exogenous parameter, SHA-256, CSV
field, explicit encoding, row limit and sum/mean transform. The parameter must
actually occur in the equations or checks. A read-only computability probe
checks the file, numeric data and legal baseline. This probe creates no output
and is not a scientific experiment. DATA_USED differs from merely opening a
file. Models without data can be structurally valid but cannot satisfy final
real-data acceptance.

Baseline references all the **same** model objective and constraint IDs and
declares its action. The adapter computes it through the same transition,
inputs, constraints and objective; independent baseline equations are not
allowed. Unresolved blocking open questions or uncertainties reject the handoff;
explicit nonblocking unresolved items remain warnings. Claims start UNTESTED.
No missing mathematical definition is guessed.

## Entry and gating

```text
qimen solve --project <PROJECT_ROOT> --modeling-handoff <HANDOFF.json> --handoff-validate-only
qimen solve --project <PROJECT_ROOT> --modeling-handoff <HANDOFF.json> --run-id supplied-model-001
```

The validation command is read-only and returns nonzero when not ready. The run
command revalidates the original handoff and current data; a saved PASS report
is never an authorization token. Inline problem/insight arguments cannot be
mixed with the handoff. Existing run directories are not overwritten.

`require_handoff(..., stage=...)` is the formal-route entry guard for
implementation, baseline, experiment, ablation, robustness, failure_case,
Nature, Evidence, Trust, Figure, Abstract, Paper, Review, Typesetter, DOCX, PDF
and supporting_package. It checks the handoff again. This gate is necessary,
not sufficient: existing stage-specific scientific and publication gates still
apply. Legacy domain commands and frozen installations are unchanged; this
interface does not claim to retrofit every unrelated workflow entry point.

The current run binding writes the exact handoff, validation, normalized model,
exact raw insight and one-step evaluations. It does not automatically launch
the unverified long-form paper/rendering chain. Downstream stages are explicitly
NOT_RUN; a complete real handoff and its scientific experiment design are still
needed to accept the full existing chain. No new paper, Figure or Abstract
implementation is introduced here.

## Acceptance boundary

Interface tests may establish QIMEN_MODELING_HANDOFF_READY for this declared v1
scope. They do not establish QIMEN_DOWNSTREAM_PIPELINE_READY or
QIMEN_READY_FOR_FREEZE. Real acceptance requires a real user/ChatGPT handoff,
actual data consumption, baseline and experiment, justified ablation/robustness
or explicit N/A, failure-boundary analysis, Evidence/Trust, Figure, Abstract,
long-form paper, Review, Typesetter, DOCX/PDF and supporting package.

Until that evidence exists, keep `QIMEN_READY_FOR_FREEZE = FALSE`
(`modeling_handoff.py`). Do not manufacture a model to clear the gate.


## Sequential handoff v2 (explicit supplied model)

Version `2.0`, kind `SEQUENTIAL_DECISION_PROCESS`, extends the existing handoff
entry. The original scientific document is retained without field rewriting in
`source_document` and bound by canonical JSON hash. Original input bytes and a
syntax-only repair diff are separately registered in provenance. YAML and JSON
round-trip into the same contract; unknown versions remain rejected. No external
input imports Python, selects a solver or derives mathematical definitions.

`<BUNDLE_ROOT>/schemas/sequential-modeling-handoff.schema.json` declares state, observation,
action, exogenous_input, update, constraints, objective, termination, certificate
and data_binding. Each role names hashed project-local implementation/evidence
bindings. The host passes a trusted `SequentialRuntime` object to
`execute_handoff(..., runtime=...)`; absent runtime fails closed. CLI validation
can inspect the contract but CLI execution never imports an input-specified
module. Structural readiness is not a scientific-equivalence or runtime PASS.

The existing runtime initializes from hash-checked bound data; repeatedly
requests an action, validates its domain BEFORE observe, updates state/belief,
computes finite nonnegative cost, independently checks the bound certificate,
and writes an append-only trace. A policy finish is accepted only when the
runtime certifies termination without an offline truth-count input. Step budget,
provider errors, illegal actions and certificate failures remain failed runs.
Actual data receipts refer to registered bytes consumed by the trusted runtime;
a receipt is not itself a proof of a domain-specific data-use claim. Application
acceptance must audit the actual data-to-observation/transition dependency.

Measurement adapters separate physical error from provider quantization. For
nearest rounding of step q, the reported conservative bound is physical_error
+q/2 by the circular triangle inequality. This bound belongs to the declared
provider; it never replaces an official physical constant. Generic ball,
interval and enum action constraints apply equally to roots and primitives;
application bindings must route internally generated candidates through the
same validator, and invalid actions cannot be projected silently.

Downstream Evidence/Trust, Figure, Paper, human-authority and delivery gates
remain unchanged. A completed sequential episode authorizes no paper by itself.

Sequential downstream entry requires an explicit completed execution_record bound to the same current handoff. Trace continuity, action legality, costs and data receipts are rechecked; this is a prerequisite only and does not replace scientific Trust/Review or Paper Strategy approval.
