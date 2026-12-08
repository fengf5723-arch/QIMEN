# Architecture

## Layered Dependency Direction

```text
core (zero-dependency IO, SHA-256, PEP 562 lazy exports)
        ↓
runtime (bundle / packaged wheel resource discovery, origin guard, tool probing)
        ↓
contracts & schemas (versioned JSON Schema dispatch, handoff & state contracts)
        ↓
workflows / experiments / audit / semantics (immutable runs, sidecar manifest, evidence)
        ↓
prediction | optimization | evaluation | statistics | mechanistic | figures
        ↓
reporting / reasoning / research_agent / innovation_structure
        ↓
paper_strategy | paper_agent | paper_check | paper_visual_audit | conference | thesis | delivery_pack
        ↓
CLI entrypoints (qimen, thesis, conference) & 13 Agent Skills (.agents/skills/)
```

The foundation tiers (`core → runtime → contracts`) enforce a strict acyclic dependency DAG verified automatically in `tests/test_architecture_modularity.py`, alongside a whole-package zero module-cycle check across all Python modules under `src/cumcm_lab/`.

## Core Subsystems

### Foundation & Packaging (`core/`, `runtime/`, `contracts/`, `schemas/`)

- `cumcm_lab.core` holds zero-dependency helpers (`utc_now`, `sha256_file`, `digest`, `read_json`, `write_json`, `atomic_write_json`, and PEP 562 `make_lazy_getattr`) so lower tiers never import domain packages.
- `cumcm_lab.runtime` resolves `BUNDLE_ROOT` for source checkouts and portable bundles, falls back safely to wheel-embedded `_bundled_data` for standalone `pip install` distributions (built via `setup.py` + `MANIFEST.in` without duplicating files in Git), and detects cross-bundle environment contamination via `inspect_runtime_origin`.
- Root `schemas/` stores 30 JSON Schema documents; `cumcm_lab.schemas.versioning` dispatches supported versions and rejects unknown future documents.

### Scientific & Modeling Engines

- **Domain pipelines**: `prediction`, `optimization`, `evaluation`, `statistics`, and `mechanistic` (1D FVM PDE, verified ODE, Owen Sobol sensitivity, antithetic Monte Carlo) enforce same-protocol simple baselines, leak-free splits, independent feasibility/constraint verification, and exact rational discrete tie-breaking.
- **Visualization (`figures/`, `visual_evidence/`)**: 25 clean-room Matplotlib templates (19 core + 6 multi-panel composite), deterministic `figure.autolayout=False`, and `qimen figure audit` (DPI >= 300, blank/flat checks, ITU-R BT.601 grayscale contrast, and English-contest zero-CJK enforcement).
- **Experiments & Sidecar Manifest (`experiments/`, `workflows/`)**: Append-only experiment registry, Artifact Index v2, and `qimen manifest collect --verify` for custom-script projects writing SHA-256 `sidecar_artifacts` into `outputs/results-manifest.json`.

### Paper Quality, Typesetting, Export & Delivery

- **Strategy & Anti-AI-ese Gate (`paper_strategy/`)**: Claim Ledger, number/language anti-overclaim linting (`language_lint`, `number_lint`), and `qimen paper deai` (`deai_audit.py` + `_deai_docx_and_anchors.py`) across `.tex`/`.md`/`.docx` with `--profile competition|thesis`, paragraph `LOCKED` briefs, and 5 hard post-rewrite locks (`numbers`, `formulas`, `citations`, `crossrefs`, `claims`).
- **Typesetting & Multi-Target Export (`paper_agent/`, `conference/`, `thesis/`)**: Clean-room XeLaTeX, 6 modular Typst contest templates (`_typeset_typst.py`), DOCX (`_typeset_docx.py`), IEEE `IEEEtran` two-column conference export (`conference/converter.py`), and strictly isolated graduate thesis track (`thesis/`).
- **3-Stage Paper QA & Delivery (`paper_check.py`, `paper_visual_audit.py`, `delivery_pack.py`)**: Combines static LaTeX/citation/template checks, anti-overclaim linting, PyMuPDF page rendering (2×2 labeled contact sheets, margin/font/body-page limits), and fail-closed official contest packaging (`qimen delivery pack`).

### CLI, Startup Performance & Skills

- Public entrypoints: `qimen` (`qimen_cli.py`, including built-in `qimen_doctor.py`, `qimen_smoke.py`, and zero-JS `qimen_timeline.py`), `thesis` (`thesis/cli.py`), and `conference` (`conference/cli.py`).
- Heavyweight packages (`paper_agent`, `prediction`, `statistics`, `evaluation`, `experiments`, `agent`, `conference`) use PEP 562 lazy `__getattr__` exports so CLI help and lightweight submodule imports stay around ~100 ms.
- `.agents/skills/` hosts 13 narrow-scope Agent Skills governed by `<1 KB` root `AGENTS.md` and enforced mechanically by `scripts/check_agent_text.py --strict`.

### Workspace Boundary

- `tests/` contains 256 test files (253 `test_*.py` suites, 2,300+ tests); `evals/` validates structural rule contracts.
- `workspace/*/`, `work/`, and sibling `../work/` hold private runs and generated outputs excluded from Git and public releases.
