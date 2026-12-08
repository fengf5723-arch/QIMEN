# Capability providers and the Handoff Contract

QIMEN is a self-sufficient system. Every capability it needs to run the
competition workflow is provided by QIMEN itself, and a provider that is
missing, partial, conflicting or unreviewed is a *reported state*, never a
crash and never a silent substitution. External skill systems — the Nature
Skills family is the first planned example — participate only through the two
contracts described here: the **provider descriptor** (`qimen-provider.json`)
and the **Handoff Contract** (`handoff-manifest.schema.json`).

The executable form of this document is
`<BUNDLE_ROOT>/tests/test_capability_contracts.py` and
`<BUNDLE_ROOT>/tests/test_external_provider_handoff.py`.

## The five abstractions

| Abstraction | Definition | Where it lives |
| --- | --- | --- |
| **Capability** | One named thing a provider can produce, plus the terms attached to it: `name`, `version`, `description`, `produces`, `requires_human_review`, `contract`. A capability is a contract name, not an import. | `cumcm_lab.contracts.capability.Capability` |
| **Capability Provider** | A system that declares capabilities and answers three questions about itself: `describe()`, `availability()`, `capability(name)`. Providers are internal (implemented in QIMEN) or external (discovered from a descriptor directory). | `CapabilityProvider`, `InternalProvider`, `DescriptorProvider`, `ProviderRegistry` |
| **Handoff** | What a producer hands to QIMEN for one capability: producer identity, task, claims, evidence, artifacts, assumptions, uncertainties, the producer's own verification status, and the human-review state. Producer-neutral and identical for internal and external producers. | `<BUNDLE_ROOT>/schemas/handoff-manifest.schema.json`, `cumcm_lab.contracts.handoff` |
| **Evidence** | A reference (`path`, `sha256`, `size_bytes`, optional `role`) to material that supports a claim. Evidence is a pointer with integrity metadata, never a claim of truth. | `verify_handoff` reference validation |
| **Artifact** | A reference of the same shape to something the producer actually produced (a draft, an edit list, a figure, a rendered file). Artifacts are the objects claims are bound to. | same reference validator (`REFERENCE_KEYS`) |

Relationships:

```
Capability ──declared-by──> Capability Provider ──discovered-by──> qimen-provider.json
     │                              │
     │ sets the terms               │ must be a registered producer adapter
     ▼                              ▼
              Handoff (producer-handoff manifest)
                 │                        │
             evidence[]               artifacts[]
                 └──────────┬─────────────┘
                       claims[].evidence_ids / artifact_ids
                            │
                            ▼
        QIMEN gates: evidence → trust → review → approval → delivery
```

A Handoff is the only way a capability result crosses into QIMEN. A capability
declares whether its product `requires_human_review`; the Handoff carries the
actual `human_review` record; the referenced Evidence and Artifacts are what
QIMEN re-checks; and only QIMEN's own gates decide the verdict.

## QIMEN must run completely on its own

`default_registry()` returns the internal providers plus whatever descriptors
are explicitly configured, and it succeeds when nothing external is installed.
The internal providers and their capabilities are:

| Provider | Capability | Status without any external system |
| --- | --- | --- |
| `qimen-fast-draft` | `fast-draft.candidate` | `AVAILABLE` |
| `qimen-experiment` | `experiment.evidence` | `AVAILABLE` |
| `qimen-figure` | `figure.artifact` | `AVAILABLE` |
| `qimen-review` | `review.findings` | `AVAILABLE` |
| `qimen-argument` | `paper.content` | `AVAILABLE` |

Asking about a provider that does not exist is answered, not raised:
`registry.availability("nature-writing")` returns
`ProviderAvailability(status="UNAVAILABLE", reason="PROVIDER_NOT_REGISTERED")`,
and `resolve`, `describe` and `capability` return `None`. QIMEN therefore keeps
producing a complete, submittable result with an empty provider configuration.

**Nature Skills is a first-class capability provider, not a hard dependency.**
When it is installed it is discovered like any other external provider, it is
marked `non_authoritative` because its `kind` is `external`, and it gains no
authority over QIMEN state, trust, review or delivery. When it is absent,
nothing in QIMEN changes except that the affected capabilities are reported as
unavailable.

## What QIMEN may not depend on

QIMEN reads exactly one file from an external provider: a JSON descriptor named
`qimen-provider.json` in a directory the operator configured. It does not:

- walk or assume another system's directory layout (`skills/`, `scripts/`,
  release folders, monorepo paths, naming conventions);
- import another system's Python modules, call its internal functions, or
  depend on any specific script file name such as `polish.py`;
- depend on another system's version numbering or release cadence beyond the
  optional `version` string it reports;
- rely on a provider being present, current, or mutually consistent.

Everything an external provider wants QIMEN to consume must be expressed as a
Handoff manifest. Any behaviour not expressible in that manifest is, by
construction, not something QIMEN can act on.

## Availability and verification semantics

Provider availability (`ProviderAvailability.status`, declared by
`PROVIDER_STATUS`) and handoff verification (`verify_handoff`, re-run by QIMEN)
share one vocabulary. Only `AVAILABLE` and `PARTIAL` are *usable*; the rest are
first-class outcomes that QIMEN must report.

| Status | Meaning | QIMEN's response |
| --- | --- | --- |
| `AVAILABLE` | The provider is present and its declared requirements are met. | QIMEN may invoke it. Its products still pass every gate below. |
| `PARTIAL` | The provider is present but something it declared is missing (`missing` lists the declared paths that do not exist, e.g. an `entrypoint`). | QIMEN keeps all internal capabilities, uses the provider only for what is genuinely available, and reports the missing entries explicitly. Partial availability never raises the trust of a product. |
| `UNAVAILABLE` | The provider is not registered, not reachable, or its handoff cannot be consumed. | QIMEN continues to run independently and reports the capability as unavailable. `verify_handoff` refuses the handoff and records nothing as verified. |
| `CONFLICT` | Two sources disagree, or required state cannot be read (`KeyError`/`OSError` during verification). | QIMEN stops the affected consumption, keeps the conflicting material out of the formal result, and reports the conflict instead of choosing a winner. |
| `NEEDS_HUMAN` | Human authority is required and the required `human_review` record is absent or empty. | QIMEN refuses delivery and returns `NEEDS_HUMAN`; the product stays provisional until a human act is recorded. |
| `INVALID_EVIDENCE` | Evidence or artifacts fail re-verification (hash, binding, declared inputs), or a gate's `revalidate` raises `ValueError` with a stable code. | QIMEN refuses the handoff, records `INVALID_EVIDENCE`, and does not let the producer's own `verification_status` stand in for the failed check. |
| `NOT_EVALUATED` | No adapter exists, or no gate has run yet. | The handoff is refused (`passed=False`) with the reason in `findings`. |

Two rules follow, and they are the point of the layer:

1. **No silent degradation.** A missing, partial, conflicting or unverified
   provider is always surfaced in `findings` and in the verification record.
   QIMEN never swaps in a weaker substitute and never reports a degraded run as
   a clean one. Note that this cuts both ways: a *malformed* descriptor in a
   configured directory makes `default_registry()` raise
   `ProviderContractError` rather than quietly dropping the provider.
2. **No self-certification.** `manifest["verification_status"]` is the
   producer's own claim. `verify_handoff` recomputes the verdict from the
   QIMEN gate that owns the requested purpose, so a manifest that writes
   `VERIFIED` neither satisfies a refusing gate nor satisfies the delivery
   gate while human review is outstanding.

## External products must never enter the formal paper directly

Consumption is purpose-bound. `verify_handoff(project, manifest_path,
purpose=...)` maps the purpose to the gate that owns it:

| Purpose | Gate owner |
| --- | --- |
| `review` | `qimen-review` |
| `approval` | `qimen-paper-strategy` |
| `delivery` | `qimen-delivery` |

An external provider's output reaches a formal paper only by this path:

1. the provider is discovered from its descriptor and marked
   `non_authoritative` (`kind="external"`);
2. an adapter registered with `register_producer(HandoffProducer(...))` exists
   for it — the descriptor alone is *not* enough, and without the adapter
   `verify_handoff` returns `passed=False` with
   `PRODUCER_ADAPTER_MISSING`;
3. the manifest references evidence and artifacts that QIMEN can locate and
   hash inside the project;
4. the adapter re-runs the gate that owns the purpose
   (`adapter.revalidate(project, manifest, purpose, actual_inputs)`), and any
   refusal (`ValueError` with a stable code) becomes `INVALID_EVIDENCE`;
5. for `delivery`, when the manifest sets `human_review_required=true`, a
   non-empty `human_review` record is mandatory, otherwise the result is
   `NEEDS_HUMAN` / `passed=False`;
6. the outcome is written to `verifications/<verification_id>.json` inside the
   project, so the decision is auditable after the fact.

A handoff that passes `review` is *not* thereby deliverable: delivery re-runs
its own gate, and passing one purpose never implies passing another.

## Descriptor reference

Minimal `qimen-provider.json` for a future external provider:

```json
{
  "provider_id": "nature-writing",
  "kind": "external",
  "version": "1",
  "optional": true,
  "capabilities": ["writing.polish"],
  "capability_details": [
    {
      "name": "writing.polish",
      "version": "1",
      "description": "propose language edits inside frozen claim strength",
      "produces": ["polished-draft"],
      "requires_human_review": true,
      "contract": "handoff-manifest.schema.json"
    }
  ],
  "entrypoint": "<provider-root>/polish.py"
}
```

| Field | Required | Meaning |
| --- | --- | --- |
| `provider_id` | yes | Stable lowercase identifier, matching `^[a-z][a-z0-9-]*$` so it can be used as a manifest `producer`. |
| `kind` | no (default `external`) | Only the literal `external` marks a provider non-authoritative, so an external provider must declare `kind: "external"` or omit the field. |
| `version` | no (default `"1"`) | The provider's own version string; QIMEN records it and does not interpret it. |
| `optional` | no (default `true`) | Whether QIMEN may run without this provider. External providers are optional by definition. |
| `capabilities` | yes | Non-empty array of capability names QIMEN may request. A handoff claiming anything else is refused with `CAPABILITY_NOT_DECLARED`. |
| `capability_details` | no | Per-capability terms: `version`, `description`, `produces`, `requires_human_review`, `contract`. |
| `entrypoint` | no | A path resolved against the descriptor directory that must exist for the provider to be `AVAILABLE`. If it is declared but missing, the provider reports `PARTIAL` with `missing=["<entrypoint>"]`. QIMEN only checks that the file exists; it never executes or imports it. |

Descriptor failures are reported with stable codes and never guessed at:
`PROVIDER_DESCRIPTOR_MISSING`, `PROVIDER_DESCRIPTOR_NOT_OBJECT`,
`PROVIDER_ID_REQUIRED`, `PROVIDER_CAPABILITIES_REQUIRED`. QIMEN's own
capability names are a separate namespace from the documented external
vocabulary (`literature.search`, `literature.verify-citation`,
`writing.polish`, `writing.response-to-reviewers`, `figure.style-transfer`,
`data.reproduce`).

## Configuring discovery with `QIMEN_PROVIDER_DIRS`

Discovery is explicit. A provider is discovered only when its directory is
listed in `QIMEN_PROVIDER_DIRS`, a `os.pathsep`-separated list of directories,
each of which must itself contain `qimen-provider.json`:

```bash
# POSIX: provider directories separated by ':'
export QIMEN_PROVIDER_DIRS="$HOME/nature-providers/writing:$HOME/nature-providers/literature"

# Windows PowerShell: the same list separated by ';'
$env:QIMEN_PROVIDER_DIRS = "$env:USERPROFILE\nature-providers\writing;$env:USERPROFILE\nature-providers\literature"
```

Substitute your own provider directories; the value is a plain list of
directories on the machine running QIMEN, never a path inside the bundle.

Rules:

- empty entries and directories without a descriptor are ignored silently
  (they are not *configured providers*, so there is nothing to report);
- entries that do not exist are ignored, so a stale configuration cannot stop
  QIMEN from running;
- the variable may also be bypassed entirely by passing `directories=[...]` to
  `default_registry()` / `discover_descriptor_providers()`, which is how the
  tests stay independent of the host machine;
- installing a provider is an operator action. QIMEN ships with none, and this
  revision installs and depends on no Nature skill package.

## Known limits of the current revision

Observed while writing the tests above; recorded here rather than worked
around, because the contract layer is frozen for this task.

- A descriptor that is present but malformed raises `ProviderContractError`
  out of `default_registry()` instead of degrading to a reported status.
  Callers that treat provider configuration as untrusted operator input must
  handle this exception.
- `verify_handoff` validates the manifest against the JSON Schema, and a schema
  violation raises `jsonschema.exceptions.ValidationError` out of the function
  instead of returning `passed=False`. A manifest outside the project is
  refused with `HANDOFF_OUTSIDE_PROJECT`, but with `record=True` the
  verification record is written next to the manifest and the relative record
  path then fails; pass `record=False` when probing paths outside a project.
