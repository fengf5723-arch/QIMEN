# Architecture (QIMEN 2.0.0)

QIMEN 2.0.0 condenses the engine into an AI-readable, `<= 14,500`-line Python core (`src/cumcm_lab/`, ~10× smaller than `v1.4.4`'s 142,896 lines) with **100% verified internal imports and zero module-level dependency cycles** enforced by `scripts/check_repo.py`.

## Layered Dependency Direction

```text
core (zero-dependency IO, SHA-256 hashing, atomic JSON, PEP 562 lazy exports)
        ↓
runtime (bundle / wheel resource discovery, origin contamination guard, TeX/Perl probing)
        ↓
contest_profiles & schemas (6 built-in profiles + dynamic contest-profile.json overrides)
        ↓
experiments & audit (append-only SHA-256 sidecar manifest: outputs/results-manifest.json)
        ↓
prediction | optimization | evaluation | statistics | mechanistic | figures (25 templates)
        ↓
paper_strategy | paper_agent | paper_check | paper_visual_audit | conference | thesis | delivery_pack
        ↓
Unified CLI (qimen / cumcm-lab, thesis, conference) + 13 Skills (.agents/skills/) + 4 Reference Cards
```

## Core Subsystems

### 1. Foundation, Runtime & Dynamic Contest Rules (`core/`, `runtime/`, `contest_profiles.py`)

- **`cumcm_lab.core`**: Zero-dependency file hashing, atomic JSON persistence, optional-dependency guards, and PEP 562 `make_lazy_getattr` so lightweight commands start fast without importing solver or plotting stacks.
- **`cumcm_lab.runtime`**: Resolves `BUNDLE_ROOT` across source checkouts, portable bundles, and wheel installs (`setup.py` + `MANIFEST.in`), probes local TeX/Perl/Typst binaries without mutating global `PATH`, and blocks cross-bundle `PYTHONPATH` contamination.
- **`cumcm_lab.contest_profiles`**: Centralizes built-in defaults (`cumcm`, `mcm-icm`, `apmcm`, `mathorcup`, `huaweibei`, `huashubei`) and merges dynamic per-project overrides from `contest-profile.json` (at project root or `outputs/`) or `--contest-config <path>`.

### 2. Five Domain Engines, Sidecar Manifest & 25 Figure Templates

- **Domain Engines (`prediction/`, `optimization/`, `evaluation/`, `statistics/`, `mechanistic/`)**: Enforce same-protocol simple baselines, strictly in-fold preprocessing (`TimeSeriesSplit` / `GroupKFold` / `StratifiedKFold`), independent constraint/optimality-gap recomputation, exact rational (`Fraction`/`Decimal`) discrete tie-breaking, 1D FVM PDE grid-convergence checks, verified ODEs, Owen Sobol sensitivity, and antithetic Monte Carlo.
- **Sidecar Manifest (`experiments/sidecar_manifest.py`)**: `qimen manifest collect --verify` hashes custom Python/MATLAB tables, figures, and scripts into `outputs/results-manifest.json` (`schemas/result-manifest.schema.json`).
- **Scientific Visualization (`figures/`)**: 25 clean-room Matplotlib templates (19 core + 6 composite) via `qimen figure list` / `qimen figure render`, paired with `qimen figure audit` (`>= 300 DPI`, ITU-R BT.601 grayscale contrast, blank/flat-plot detection, and English-contest zero-CJK checks).

### 3. Anti-AI-ese Gate, Quad-Target Typesetting & Anti-Drift Delivery

- **Anti-AI-ese & Claim Linting (`paper_strategy/`)**: `qimen paper lint` checks number provenance and claim calibration; `qimen paper deai` audits `.tex`/`.md`/`.docx` under `--profile competition|thesis`, emits `LOCKED` surgical briefs, and enforces 5 hard post-rewrite locks (`numbers`, `formulas`, `citations`, `crossrefs`, `claims`) via `--verify-against --strict`.
- **Typesetting & Export (`paper_agent/`, `conference/`, `thesis/`)**: Clean-room XeLaTeX (`export-latex`), 6 modular Typst contest templates (`export-typst`), Word (`export-docx`), evidence-audited two-column IEEE `IEEEtran` export (`conference convert|audit`, `paper to-conference`), and the strictly isolated graduate thesis track (`thesis init|derive|build|status`).
- **3-Stage Paper QA, Packaging & Dashboard (`paper_check.py`, `paper_visual_audit.py`, `delivery_pack.py`, `html_report.py`, `qimen_timeline.py`)**: Combines LaTeX/citation checks, language lint, and 2×2 PDF contact-sheet rendering (`qimen paper qa`), fail-closed official contest packaging (`qimen delivery pack`), single-file offline HTML reporting (`qimen report`), and zero-JS 8-stage progress timelines (`qimen timeline` / `qimen trace`).

### 4. Repository Gate (`scripts/check_repo.py`)

A single `<= 150`-line script verifies: (1) full `src/` AST syntax, 100% valid `cumcm_lab.*` internal imports, and zero module dependency cycles; (2) `src/cumcm_lab/` line budget `<= 14,500` lines; (3) `AGENTS.md < 1024` bytes, all 13 skills + `openai.yaml`, `references/routing-index.yaml`, and valid Markdown relative paths & `qimen`/`thesis` CLI subcommands; and (4) zero personal machine paths or `__pycache__` residue.
