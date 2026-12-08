# QIMEN State Contract

Status: **1.0.1**. Enforced automatically by
`<BUNDLE_ROOT>/scripts/check_state_writeability.py` (runner:
`<BUNDLE_ROOT>/scripts/check_contracts.py`). Registry:
`<BUNDLE_ROOT>/src/cumcm_lab/contracts/state_fields.py`.

A Skill text may only ask an agent to produce a state or field name that QIMEN
can actually write. When the system has no legal writer, the instruction is
impossible to follow and the agent has to invent the value — that is the defect
this contract closes.

## The rule

> **A Skill must not require an agent to set a state or field that QIMEN has no
> legal writer for.**

Three consequences follow, and they are not negotiable:

1. **A derived field is never assigned.** It is computed by a named QIMEN
   function from other state. A document must describe the derivation, not the
   assignment.
2. **A state is entered, not set.** The legal path is the transition function,
   which checks the preconditions; a document may route to the state, never bolt
   a raw setter onto it.
3. **A read-only name is reported, never written.** Constants, vocabulary and
   documentation labels may be quoted by a document; nothing may require an
   agent to store them in state.

## Where names come from

Every state name, field name and verdict token a document may use is registered
once in `<BUNDLE_ROOT>/src/cumcm_lab/contracts/state_fields.py`. The registry is
data, not authority: it never redefines a state machine, it only records what
already exists.

| Field | Meaning |
| --- | --- |
| `name` | The upper-snake token exactly as it appears in a document |
| `owner` | The bundle-relative file that owns the name |
| `kind` | `derived` \| `writable` \| `readonly` |
| `writer` | `<path>::<symbol>` of the code that writes it (`""` for `readonly`) |
| `definition` | `<path>::<symbol>` where the name is declared |
| `attribute` | Optional snake_case field, used for the strict assignment check |
| `doc` | One-line semantics, including why there is no writer when there is none |

| Kind | Who may write it | How a document must phrase it |
| --- | --- | --- |
| `derived` | The named writer, from other state | "由 `<writer>` 派生" / "进入 `<state>` 后自动为 true" |
| `writable` | The named API, which validates its preconditions | "推进到 `<state>`" / "调用 `<api>`" |
| `readonly` | Nobody | "报告/记录 `<label>`"; never "设置 `<name>`" |

## How a derived field is produced

`STOP_USER_REASONING_PATH` is the reference case.

* **Definition** —
  `<BUNDLE_ROOT>/src/cumcm_lab/research_agent/types.py::StateSnapshot` owns the
  boolean field `stop_user_reasoning_path`.
* **Derivation** — `ResearchStateMachine.transition`
  (`<BUNDLE_ROOT>/src/cumcm_lab/research_agent/state_machine.py`) writes
  `stop_user_reasoning_path = (target is USER_INSIGHT_REQUIRED)` on every
  accepted transition. There is no other writer in the tree.
* **Legal write path** — the only way to make it true is to enter
  `USER_INSIGHT_REQUIRED`. In teaching mode that happens through
  `expose_thinking_opportunity`, which decides the pause from the mode, the
  trigger and the question quality.
* **Validation** — the checker fails any document that assigns the field, and
  `<BUNDLE_ROOT>/tests/test_state_writeability_contract.py` asserts both the
  derivation and the absence of a setter.

A raw setter was deliberately **not** added. Adding one would let a caller stop
the innovation fork without entering the state that owns the pause, which would
break the 1.0.1 state policy.

## Enforcement

`<BUNDLE_ROOT>/scripts/check_state_writeability.py --output <path>` scans

* `.agents/skills/*/SKILL.md`, and
* `references/**/*.md`

and reports a machine-readable JSON report plus a human table. Detection is a
closed set of patterns:

| Pattern | Example | Requirement kind |
| --- | --- | --- |
| Assignment with an obligation cue | 必须令 `X=true` | `assign` |
| Assignment without a cue | `MAX_VISUAL_REPAIR_ROUNDS = 3` | `reference` |
| Enum field declaration | `` `PAPER_VALUE`: HIGH\|MEDIUM\|LOW `` | `declaration` |
| Production verb in front of the token | 记录 `X` / report `X` | `production` |
| Anything else | 模型状态为 `X` | `mention` |

Tokens followed by a file extension (`X.md`) are file names, not state names. A
window carrying the `contract-example` marker is treated as a deliberate
quotation of a forbidden form, matching the resource contract.

Both assignment kinds (`assign`, `reference`) fail for a `derived` name: the
field is not assignable by anyone, so even a cue-less `NAME = true` states the
mechanism wrongly. Only the obligation-cued form fails for a read-only name,
because restating a constant's own value (`MAX_VISUAL_REPAIR_ROUNDS = 3`) adds
no false state.

| Code | Fails | Meaning |
| --- | --- | --- |
| `DERIVED_FIELD_DIRECT_ASSIGNMENT` | yes | a document assigns a derived field (with or without an obligation cue) |
| `READONLY_FIELD_DIRECT_ASSIGNMENT` | yes | a document assigns a read-only name under an obligation cue |
| `UNKNOWN_STATE_NAME` | yes | a name required by a document is not registered |
| `REGISTRY_*_UNVERIFIED` | yes | the registry claims a definition or writer that does not exist |
| `UNREGISTERED_MENTION` | no | a name is mentioned without a write instruction; reported for review |
| `READONLY_LABEL` | no | a document reports a read-only label; recorded as a label row |

`--allow-unknown` downgrades `UNKNOWN_STATE_NAME` to a warning and prints an
explicit `ALLOW_UNKNOWN` line. It never downgrades an assignment failure.

A single-word token (`VALIDATED`, `REVIEWED`) is judged only when the registry
knows it, so acronyms in prose do not create noise.

## Adding a name

1. Add the `StateField` entry with `owner`, `kind`, `writer`, `definition` and a
   `doc` line that says who writes it and when.
2. Implement the legal writer first if it does not exist. Never register a
   `writable` name whose only "writer" is the agent's own prose.
3. Run `python <BUNDLE_ROOT>/scripts/check_state_writeability.py`; the registry
   claims are verified against the real source tree by AST inspection.
4. Prefer extending an existing state machine over adding a parallel flag.

## Change history

- **1.0.1**: contract introduced. `STOP_USER_REASONING_PATH` registered as
  derived; `qimen-router` wording changed from "必须令
  `STOP_USER_REASONING_PATH=true`" to the derivation statement. Registry holds
  the research states, the project states, the insight states, the verdict
  vocabulary and every document-level label found in the scanned corpus.
