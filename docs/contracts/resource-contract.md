# QIMEN Resource Contract

Status: **1.1**. Enforced automatically by
`<BUNDLE_ROOT>/scripts/check_resource_contract.py` (runner:
`<BUNDLE_ROOT>/scripts/check_contracts.py`).

A Skill, script or document never guesses where a file lives. Every location is
named with an explicit root, every root has exactly one definition, and the
resolution rules below are the only ones QIMEN recognises.

## Roots

| Placeholder | Meaning | Optional | May be written to |
| --- | --- | --- | --- |
| `<REPO_ROOT>` | Development repository root (the git work tree). | **Yes** — absent in a portable install | Only by repository maintenance |
| `<BUNDLE_ROOT>` | Resolved resource root holding `scripts/`, `schemas/`, `references/`, `templates/`, `config/`, `docs/`. | No | No (resources are input) |
| `<SKILL_ROOT>` | Directory of the Skill currently executing. | **Yes** — absent for a bare script run | No (Skill text is input) |
| `<PACKAGE_ROOT>` | Installed `cumcm_lab` package directory. | No | No |
| `<PROJECT_ROOT>` | The user's task project; owns scientific inputs, evidence and products. | Yes — required for project work | Yes |
| `<WORKSPACE_ROOT>` | Scratch and diagnostics. Never a source of truth. | Yes | Yes |
| `<OUTPUT_ROOT>` | Write target for task products; defaults to `<PROJECT_ROOT>`, else `<WORKSPACE_ROOT>`. | Yes | Yes |

Roots are defined once in `<BUNDLE_ROOT>/src/cumcm_lab/runtime/resources.py`
(`RuntimeRoots`) and re-exported with their semantics from
`<BUNDLE_ROOT>/src/cumcm_lab/contracts/roots.py` (`ROOT_SEMANTICS`). Documents
and scripts must not redefine them.

## Resolution rules

1. `BUNDLE_ROOT` is resolved by a **bundle marker**: a directory containing
   both `pyproject.toml` and `.agents/skills/qimen-router/SKILL.md`. Resolution
   order is: explicit argument, then a bounded ancestor walk from the imported
   package and caller, then `QIMEN_BUNDLE_ROOT` or `CUMCM_BUNDLE_ROOT` as a
   fallback. Direct scripts first use the bundle containing the script.
2. Resolution **never** uses the process working directory as a base and
   **never** counts parent directories. `../../bundle` is forbidden, including
   in installer-generated text.
3. `REPO_ROOT` is resolved by the repository marker (`.git`). A portable
   install has no repository: nothing may require `REPO_ROOT` in order to run.
4. `OUTPUT_ROOT` must never be `BUNDLE_ROOT` or one of its ancestors. Products
   belong to the project, not to the installation.

## Reference rules

1. A shared resource is written `<ROOT>/relative/path`, for example
   `<BUNDLE_ROOT>/scripts/validate_state.py`.
2. A bare path such as `scripts/plan_figures.py` is legal **only** when the file <!-- contract-example -->
   actually lives inside `<SKILL_ROOT>`. Otherwise it is ambiguous — it could
   mean `SKILL_ROOT`, `BUNDLE_ROOT` or the working directory — and the checker
   rejects it.
3. A bare shared script name such as `validate_state.py` is rejected whenever <!-- contract-example -->
   the file resolves inside `<BUNDLE_ROOT>/scripts` but not inside the Skill.
4. Machine-specific absolute paths (`C:\Users\...`, `F:\...`, `/home/...`) are <!-- contract-example -->
   rejected outside explicit negative examples.
5. Every `<ROOT>/...` reference must point at a file that exists in that root;
   a typo fails the check instead of silently resolving elsewhere.

## Skill-local resources

Some Skills ship their own `scripts/`, `references/` or `agents/`
directories. Those files are referenced relative to the Skill, and the rule is
explicit: a bare relative path means `<SKILL_ROOT>/...`, never
`<BUNDLE_ROOT>/...`. When a file lives in the bundle, write the bundle root.
The distinction is mechanical: the checker resolves the token inside the Skill
directory first and only then decides whether the reference is ambiguous.

## Write rules

- Products, evidence and logs are written under `<PROJECT_ROOT>` /
  `<OUTPUT_ROOT>`.
- Nothing writes into `<BUNDLE_ROOT>` resource directories (`scripts/`,
  `schemas/`, `references/`, `templates/`, `config/`, `.agents/`) as part of a
  task. Repository maintenance is the only exception and happens outside a
  task run.
- Temporary rendering goes to `<WORKSPACE_ROOT>`.

## Enforcement

`<BUNDLE_ROOT>/scripts/check_resource_contract.py` scans every Skill document and
`<BUNDLE_ROOT>/docs/contracts/*.md` and reports:

| Code | Meaning |
| --- | --- |
| `AMBIGUOUS_BARE_PATH` | bare path that does not resolve inside the Skill |
| `PARENT_DIRECTORY_GUESS` | `../`-style root guessing |
| `MACHINE_ABSOLUTE_PATH` | machine-specific absolute path |
| `MISSING_RESOURCE` | `<ROOT>/...` reference to a file that does not exist |
| `UNKNOWN_ROOT_PLACEHOLDER` | placeholder that is not part of this contract |

A finding fails the gate. Text that documents a rule as a negative example is
recognised by the words immediately preceding or following the token, and a
line carrying the `contract-example` marker is treated as a deliberate
quotation of a forbidden form.

## Change history

- **1.1**: installer locator no longer injects parent-directory guessing; the
  locator now points at the marker resolver and this document. `qimen-figure`
  script and template references gained explicit `<BUNDLE_ROOT>` roots;
  `qimen-argument` gained the explicit root for the Fast Draft CLI.
- **1.0.1 and earlier**: the release build injected a locator that told the
  agent to resolve `BUNDLE_ROOT` as `../../bundle` relative to the SKILL.md <!-- contract-example -->
  directory, which contradicted the rule that roots must not be inferred from
  parent-directory depth.
