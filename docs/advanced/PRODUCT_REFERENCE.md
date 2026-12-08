# 专业参考（保留原首页内容）

以下是技术版说明和能力边界。新手请先走[七步入口](../beginner/02_FIRST_RUN.md)。

# QIMEN · 奇门

**Human insight in. Verified modeling workflow out.**

你负责最重要的建模思想，QIMEN 负责把模型验证、实验、证据和论文做到完整闭环。

Version **1.0.0**, licensed under Apache-2.0 (see the end of this page).

## What is QIMEN?

QIMEN is a human-guided mathematical modeling workflow. The human (optionally with an AI assistant) supplies the mathematical model: variables, transitions, constraints, objective and major algorithm choices. QIMEN validates the handoff, binds data and implementations, executes comparisons, audits evidence and prepares scientific documents. It is not a claim of autonomous modeling from a one-line seed.

## Core workflow

```mermaid
flowchart TD
  H[Human + AI assistant] --> M[Modeling Handoff]
  M --> V[Model Validation] --> D[Data Binding] --> I[Implementation]
  I --> X[Baseline / Experiment] --> A[Ablation / Robustness / Failure Analysis]
  A --> E[Evidence] --> T[Trust]
  T --> P[Figure / Abstract / Paper] --> R[Review] --> Y[Typesetter]
  Y --> O[DOCX / PDF / Supporting Package]
  N[Nature: literature / evidence / citation / reading] --> E
  N -. cannot bypass Trust or self-declare VERIFIED .-> T
  U[RAW_USER_INSIGHT: immutable provenance] --> M
  U --> U1[USER_ORIGINAL]
  U --> U2[USER_CHATGPT_FORMALIZATION]
  U --> U3[AI_SUPPLEMENT]
```

## Why QIMEN?

- Original human insight and provenance stay visible.
- Baselines, ablations, robustness and failures are recorded as executed evidence.
- Geometry certificates, observed results and heuristic rankings have different claim strength.
- Trust and Review reject unsupported promotion; a rendered PDF is not proof of a valid model.
- Reusable contracts and audit trails connect models to scientific delivery.

## Quick Start

Use a new writable directory. QIMEN requires Python 3.10+ and a separate environment. It does not upgrade an existing installation.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[modeling]'
.\.venv\Scripts\qimen.exe --version
.\.venv\Scripts\qimen.exe --help
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project work/inventory-demo --prepare-only
.\.venv\Scripts\qimen.exe solve --profile innovation_structure --project work/inventory-demo --modeling-handoff work/inventory-demo/handoff.yaml --handoff-validate-only
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project work/inventory-demo
```

Outputs are under `work/inventory-demo`: JSON/YAML contracts, three sequential traces, computed results and `artifacts/` with Figure, Abstract, DOCX, PDF and a supporting ZIP. Use a new project directory for another run; completed traces are never overwritten. Unix equivalents use `.venv/bin/python` and `.venv/bin/qimen`.

PDF compilation requires a local XeLaTeX/latexmk/Perl toolchain and the fonts used by the bundled template. The demo fails explicitly if those prerequisites are unavailable; it does not install TeX. Run `qimen doctor --strict` to see what is missing.

## Modeling Handoff

External YAML and JSON normalize to a strict JSON contract. Duplicate keys and malformed/nonfinite input fail closed. Version 2 supports state, observation, action, exogenous input, update, constraints, objective, termination, certificates and data binding. Trusted runtime callbacks bind existing implementations; input documents cannot import arbitrary Python. Structural validation alone does not authorize downstream scientific claims. See the [contract](../../docs/contracts/modeling-handoff.md).

## Example

The [sequential inventory demo](../../examples/sequential_inventory/README.md) is entirely self-created. It compares a fixed stock target with ordering for announced current demand, then removes adaptation as an ablation. Four synthetic periods produce costs 22, 10 and 22. These are fixture calculations, not a research benchmark. The minimal manuscript deliberately fails the long-form Review gate while still exercising the rendering components as a smoke test.

## Verification and evidence

The chain checks action legality before execution, state continuity, costs, data receipts and certified termination. Real scientific acceptance additionally audits implementation equivalence and evidence. Unsupported claims cannot become VERIFIED merely because a tool reports success. Nature is an optional evidence provider; it does not own Trust or paper approval.

## Paper pipeline

Registered facts feed Figure and Abstract Fact Sheet. Paper Strategy owns claims and content; Review checks consistency; Typesetter and Delivery render and package approved content. Human confirmations are never fabricated. One-click orchestration does not remove scientific gates or make an artifact submission-ready.

## Benchmark

In six preregistered authorized offline worlds under one fixed configuration, twelve paired runs reduced total task time from 22749.160398 s to 20403.303854 s (10.312%). This is a finite offline sample, not an official test result or proof that deeper lookahead always wins. [Full scope and limitations](../../docs/benchmarks/b-q3-downstream-acceptance.md).

## Architecture and capabilities

[Architecture](../architecture.md) describes responsibility boundaries. Discovery reads the 13 Skills under `.agents/skills/` rather than guessing a historical count. Existing scientific CLI namespaces remain available through `qimen` and the compatible `cumcm-lab` alias.

## Limitations

`AUTONOMOUS_SEED_TO_MODEL = NOT_PROVEN/FUTURE`; `FULL_COMPETITION_SIMULATION = NOT_PROVEN`; `SUBMISSION_READY = FALSE`. No award, universal applicability, global optimality, population-wide performance or measured token-saving claim is made. Historical problem materials and private acceptance data are not distributed in the runtime candidate; workflows needing those optional assets require an independently authorized project. External Nature, solvers and publishing tools have their own prerequisites.

## Installation and development

The runtime candidate is generated from canonical source, privacy-scanned and tested in a clean environment. See the [changelog](../../CHANGELOG.md). Keep the full bundle because schemas, Skills and templates are runtime resources. Existing stable installations are not automatically replaced.

For development, use a source checkout, install `.[modeling]`, and run `python -m unittest discover -s tests -v` with a short TEMP/TMP directory on Windows. Run contract gates and verify the canonical manifest before release. Private fixture skips must be disclosed.

## Citation and license

Cite QIMEN with the version and exact commit used; no DOI is asserted. QIMEN is licensed under the **Apache License 2.0** (see [LICENSE](../../LICENSE), [NOTICE](../../NOTICE), and [THIRD_PARTY_NOTICE.md](../../THIRD_PARTY_NOTICE.md)). All legacy unlicensed typesetter assets were permanently removed and replaced with clean-room first-party implementations prior to the `1.0.0` public open-source release.
