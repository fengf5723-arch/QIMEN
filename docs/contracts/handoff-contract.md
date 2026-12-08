# QIMEN Handoff Contract

Status: **1.1**. Schema: `<BUNDLE_ROOT>/schemas/handoff-manifest.schema.json`.
Code: `<BUNDLE_ROOT>/src/cumcm_lab/contracts/handoff.py`. Enforced by
`<BUNDLE_ROOT>/scripts/check_handoff_contract.py`.

A **handoff** is what one producer gives QIMEN: a producer identity, a
capability, the claims it supports, the evidence and artifacts behind those
claims, the assumptions and uncertainties it carries, its own verification
status, and whether a human must still decide something.

A handoff is **never** scientific authority. It is an input that QIMEN
re-validates before anything is consumed.

## Producers

`qimen-fast-draft` is the first producer. The contract is producer-neutral:

| Producer | Capability | Status |
| --- | --- | --- |
| `qimen-fast-draft` | `fast-draft.candidate` | implemented |
| `qimen-experiment` | `experiment.evidence` | declared |
| `qimen-figure` | `figure.artifact` | declared |
| `qimen-review` | `review.findings` | declared |
| `qimen-argument` | `paper.content` | declared |
| `nature-literature` | `literature.search`, `literature.verify-citation` | external provider |
| `nature-writing` | `writing.polish`, `writing.response-to-reviewers` | external provider |

Internal producers are registered in
`<BUNDLE_ROOT>/src/cumcm_lab/contracts/producers.py`.
External producers are discovered from `qimen-provider.json` descriptors
(`QIMEN_PROVIDER_DIRS`), so QIMEN never imports another system's modules and
keeps working when none of them is installed.

## Manifest

Every producer emits the same document. Required fields:

| Field | Meaning |
| --- | --- |
| `producer` | Provider id, e.g. `qimen-fast-draft` |
| `capability` | Capability the producer was exercising |
| `handoff_id`, `task_id` | Handoff identity and the producer's own task identity |
| `claims` | Claims the producer asserts, each bound to evidence and artifact ids |
| `evidence` | Project-relative references (`path`, `sha256`, `size_bytes`) |
| `artifacts` | Products the consumer may read |
| `assumptions` | What the producer assumed |
| `uncertainties` | What the producer does **not** know |
| `verification_status` | The producer's own status: `VERIFIED`, `PARTIAL`, `NEEDS_HUMAN`, `CONFLICT`, `UNAVAILABLE`, `INVALID_EVIDENCE`, `NOT_EVALUATED` |
| `human_review_required` / `human_review` | Whether a human decision is still needed, and its record |
| `producer_payload` | Producer-owned fields (QIMEN treats them as data, never authority) |
| `generation_record` | When and by which interface the manifest was produced |

`manifest_kind` is always `producer-handoff`.

## Verification

One generic entry point serves every producer:

```python
verify_handoff(project, manifest_path, purpose="delivery", actual_inputs=[...])
```

It performs, in order:

1. schema validation of the manifest;
2. `manifest_kind` and location checks (a producer declares the only folder its
   manifest may live in);
3. producer registration and capability declaration checks, plus provider
   availability (an unavailable provider yields `UNAVAILABLE`, not a crash);
4. structural checks: every claim binds evidence and artifact ids, every
   reference is project-relative and hash-shaped;
5. human-authority check for purposes that need it (`NEEDS_HUMAN` when
   `human_review_required` is true and no human record exists);
6. **authoritative re-validation**: the producer's adapter re-runs the QIMEN
   gates that own the requested purpose;
7. an append-only verification record under `verifications/`.

`purpose` is one of `review`, `approval`, `delivery`, and each maps to a gate
owner (`PURPOSE_GATE_OWNER`): `qimen-review`, `qimen-paper-strategy`,
`qimen-delivery`. A failure is recorded with a stable code; the record is never
overwritten and never deleted.

### No bypass

- A producer adapter cannot skip gate re-validation: `verify_handoff` always
  calls it before reporting `VERIFIED`.
- A manifest that claims `verification_status: VERIFIED` is still re-verified;
  QIMEN recomputes the verdict.
- An external provider with a valid descriptor but no registered adapter fails
  with `PRODUCER_ADAPTER_MISSING`. Descriptors alone cannot enter the pipeline.
- External output never reaches a formal paper directly: it must pass QIMEN
  evidence, trust, review and delivery gates.

## Naming: upstream handoff vs delivery manifest

These are two different artifacts with two different owners. They were
previously easy to confuse because both were called "handoff manifest".

| | Upstream producer handoff | Delivery staging manifest |
| --- | --- | --- |
| Written by | the producer (`qimen-fast-draft`, an external provider, ...) | QIMEN `qimen-delivery` |
| Location | `paper/candidates/<task>/handoffs/<handoff_id>/handoff-manifest.json` | `delivery/handoff-manifest.json` |
| `manifest_kind` | `producer-handoff` | `delivery-staging` |
| `adapter` | absent | `qimen-delivery` |
| Describes | what a producer hands to QIMEN, before QIMEN judgement | frozen inputs staged for the typesetter, after QIMEN judgement |
| Read by | `verify_handoff` consumers | `authority.validate_delivery_candidate`, `run_stage_gate.py` |
| Authority | none — an input to be verified | QIMEN-owned staging contract |

The delivery manifest path and its existing fields are **frozen 1.0.1
behaviour** and are not renamed. Delivery *additionally* records the verified
upstream handoff inside `delivery/integrity-proof.json`, and when a fast-draft
candidate exists a verified upstream handoff becomes mandatory.

## Files

| Artifact | Purpose |
| --- | --- |
| `handoff-manifest.json` | the contract document |
| `candidate-check-report.json` | the producer's own candidate report (producer-owned) |
| `creation-verification-record.json` | immutable record of creation-time checks |
| `verifications/<verification_id>.json` | one immutable record per consumption attempt, including failures |
