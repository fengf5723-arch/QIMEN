# Changelog

All notable public changes to **QIMEN (奇门)** are documented in this file.

## 2.0.0 - 2026-12-15

- **AI-Minimal Lite Core (~10x Smaller Codebase)**: Streamline `src/cumcm_lab/` to a zero-cycle, `<= 14,500`-line scientific verification and publication core while removing heavyweight legacy state machines and redundant handoff Ceremonies.
- **Dynamic Contest Governance (`contest-profile.json` / `--contest-config`)**: Allow per-project JSON/YAML rule injection (`contest_id`, `display_name`, `language`, `english_only`, `default_max_body_pages`, `default_max_total_pages`, `recommends_toc`, `placeholder_team_tokens`, `book_page_policy`, `ai_declaration_policy`, `paper_pdf_template`) across QA, typesetting, and official packaging.
- **Unified `qimen` 2.0 CLI**: Consolidate `doctor`, `smoke`, the 5-step audit/delivery gates (`manifest collect`, `figure list|render|audit`, `paper deai|check|lint|visual-audit|qa|export-typst|export-docx|export-latex|to-conference`, `delivery pack`, `report`, `timeline`/`trace`), `conference convert|audit`, standalone `thesis init|derive|build|status`, and all 5 domain engines (`prediction`, `optimization`, `evaluation`, `statistics`, `mechanistic`).
- **Distilled Agent Skills, Reference Cards & Repo Gate**: Condense all 13 `.agents/skills/qimen-*/SKILL.md` guides (25–45 lines each), replace scattered references with 4 sub-100-line core cards under `references/`, and add the single-command repository gate `scripts/check_repo.py`.

## 1.4.4 - 2026-12-14

- Separate file/format compliance from substantive scientific content verification in submission readiness reporting to prevent empty-shell green lights.
- Expand `qimen paper deai` semantic preservation locks for model names, domain-specific metrics, dataset splits, comparisons, and directional polarity, and modularize the anti-AI-ese audit implementation.
- Centralize six-contest governance rules, page limits, language requirements, and packaging conventions into a unified `contest_profiles` registry.
- Streamline the default free-form code + 5-step audit main workflow, group CLI help subcommands, and detect paused/waiting session states in `qimen timeline`.

## 1.4.3 - 2026-12-11

- Align forecast dates and training windows, reject target leakage and keep separate validation files for each experiment.
- Reject missing class labels and undefined selection AUC. Account for tied winners in ranking stability.
- Preserve model and metric assignments in manuscript checks, exclude unsuccessful experiments and check for changes to units, claims, equations and citations.
- Export 300 DPI prediction plots with localized labels and separate forecast leads.
- Check current paper QA, supporting files and packed attachments before marking a submission ready.

## 1.4.2 - 2026-12-11

- Require matching audited and packaged PDF files before reporting submission readiness.
- Reject empty or unreadable PDF documents during packaging, including optional PDF attachments.
- Check for added numbers and swapped values tied to explicit model names and table rows.

## 1.0.0 - 2026-12-08

First public **Apache-2.0** open-source release (`v1.0.0`) of **QIMEN (奇门)** — an evidence-driven mathematical modeling, scientific verification, publication visualization, and multi-engine typesetting engine for AI coding agents (**Codex · Claude Code · Antigravity · DeepSeek Harness**) and human researchers.

### Core Engine, Modeling & Verification

- **421 Python modules & 256 test files (253 `test_*.py` suites, 2,300+ automated tests)** with zero module-level import cycles and strict `core → runtime → contracts` foundation DAG (`tests/test_architecture_modularity.py`).
- **Multi-solver optimization & exact verification (`optimization/`, `mechanistic/`)**: SciPy HiGHS (default), OR-Tools (`pywraplp` + CP-SAT), PuLP, CVXPY, and native HiGHSpy with independent constraint/objective recomputation, honest optimality-gap status, and exact rational (`Fraction`/`Decimal`/`int`) discrete tie-breaking; 1D FVM MOL PDE solver with grid-convergence checks, verified ODE (`RK45`/`Radau`), Owen-perturbed Sobol sensitivity, and antithetic Monte Carlo.
- **Zero-leakage ML, statistics & multi-criteria evaluation (`prediction/`, `statistics/`, `evaluation/`)**: In-fold preprocessing across `StratifiedKFold` / `GroupKFold` / `TimeSeriesSplit`, mandatory same-protocol simple baselines (`naive`, `equal_weight`, `majority_class`, `logistic_l2`, zero-feature templates), and Entropy Weight / CRITIC / TOPSIS / AHP (fail-closed without explicit source matrix) / DEA CCR.
- **Sidecar manifest & anti-drift verification (`qimen manifest collect --verify`)**: Captures custom-script outputs (`outputs/tables/*.csv`, figures, scripts) into schema-validated `sidecar_artifacts` (`schemas/result-manifest.schema.json`) with SHA-256 drift verification.

### Publication Figures, Anti-AI-ese Gate, Typesetting & Delivery

- **25 publication-grade Matplotlib figure templates & `qimen figure audit`**: 19 core + 6 multi-panel composite templates (`paired-raincloud`, `cv-roc-ci`, `taylor-diagram`, `prediction-marginal-grid`, `corr-split-violin`, `shap-summary-combo`) with deterministic `figure.autolayout=False`, 300+ DPI checks, ITU-R BT.601 colormap + pairwise line-series grayscale readability QA, and English-contest zero-CJK enforcement.
- **Zero-drift Anti-AI-ese academic style gate (`qimen paper deai`)**: Deterministic EN/ZH audit across `.tex` / `.md` / `.docx` (skipping hidden/deleted Word runs and scanning long table-cell prose) under `--profile competition|thesis`, flagging AI cliches, bureaucratic enumeration skeletons, translationese, dense semicolons, uniform sentence-length cadence (`burstiness_cv`), and `language_lint` overclaims, emitting paragraph-level `LOCKED` surgical briefs and enforcing **5 hard scientific preservation locks** (`numbers`, `formulas`, `citations` including author-year locks, `crossrefs`, `claims`) via `--verify-against --strict` — transparent style indicator only, never fabricating commercial AIGC percentages or claiming detector bypass.
- **Quad-target clean-room typesetting & export**: XeLaTeX + **6 clean-room Typst contest templates** (`cumcm`, `mcm-icm`, `apmcm`, `mathorcup`, `huaweibei`, `huashubei`, 76/76 math formulas verified across Typst `0.13.7` & `0.15.2`) + DOCX + standalone competition-to-IEEE (`IEEEtran`) two-column conference converter (`qimen conference convert` / `audit`) with synced `references.bib`, plus 2026 APMCM 25-page body-limit, Page 2 contents, and framed `Policy Memo` support.
- **3-stage paper QA, fail-closed delivery & zero-JS timeline**: `qimen paper qa` (`paper_check` + `language_lint` + `paper_visual_audit` 2×2 labeled PDF contact sheets), `qimen delivery pack` (official naming, clean support ZIP filtering, PDF freshness check, `--overwrite` protection, `--emit-ai-tex` anonymous AI disclosure template), and `qimen timeline` (zero-JS/zero-CDN offline 8-stage × `Q1..Qn` HTML dashboard).

### Packaging, Performance, Agent Skills & Cross-Platform CI

- **13 coordinated Agent Skills (`.agents/skills/qimen-*`)** with `<1 KB` root `AGENTS.md`, 12-rule mechanical agent-text linter (`scripts/check_agent_text.py --strict`), and isolated `thesis` graduate-thesis track (`THESIS.md`).
- **Standalone `pip install` wheel & fast startup**: Embedded runtime schemas, figure patterns, and contest templates (`setup.py` + `MANIFEST.in`) with built-in `qimen doctor` (concurrent probes) & `qimen smoke`, cross-platform origin guard, PEP 562 lazy loading (15×–35× faster CLI/subpackage startup), and `install.sh` (macOS/Linux) + `install.ps1` (Windows).
- **Dual-OS CI & Release automation**: `.github/workflows/ci.yml` (`ubuntu-latest` Python `3.10`/`3.11`/`3.13` + `windows-latest` Python `3.11`/`3.13` with `ruff` py310 check and standalone wheel isolation test) and `.github/workflows/release.yml`, plus `CITATION.cff` and original synthetic showcase assets (`docs/assets/showcase/`).
