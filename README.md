<div align="center">

<img src="docs/assets/showcase/qimen-banner.png" alt="QIMEN — Evidence-Driven Mathematical Modeling & Publication Engine for AI Agents" width="100%" />

# QIMEN · 奇门

### **Turn bold intuition into falsifiable models, verifiable numbers, and publication-ready papers.**

*An open-source, evidence-gated mathematical modeling, multi-solver verification, publication visualization, and multi-engine typesetting harness for AI coding agents (**Codex · Claude Code · Antigravity · DeepSeek Harness**) and human researchers.*

<p>
  <strong>English</strong> &nbsp;|&nbsp;
  <a href="README_ZH.md"><strong>简体中文</strong></a> &nbsp;|&nbsp;
  <a href="#live-end-to-end-demo">Live Demo</a> &nbsp;|&nbsp;
  <a href="#quick-start">Quick Start</a> &nbsp;|&nbsp;
  <a href="#visual-showcase">Showcase</a> &nbsp;|&nbsp;
  <a href="#flagship-cli-cheatsheet">CLI Reference</a> &nbsp;|&nbsp;
  <a href="#13-coordinated-agent-skills">13 Skills</a> &nbsp;|&nbsp;
  <a href="docs/CONFERENCE_EXPORT.md">IEEE Export</a>
</p>

<p>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-v1.4.4-0EA5E9?style=flat-square" alt="Version v1.4.4" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-10B981?style=flat-square" alt="License Apache-2.0" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/fengf5723-arch/QIMEN/ci.yml?branch=main&style=flat-square&label=CI" alt="CI Status" /></a>
  <a href="#13-coordinated-agent-skills"><img src="https://img.shields.io/badge/agent%20skills-13%20Skills-6366F1?style=flat-square" alt="13 Skills" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/stargazers"><img src="https://img.shields.io/github/stars/fengf5723-arch/QIMEN?style=flat-square&logo=github&color=F59E0B" alt="GitHub Stars" /></a>
</p>

<p>
  <code>421 Python Modules</code> &nbsp;·&nbsp;
  <code>13 Skills</code> &nbsp;·&nbsp;
  <code>25 Figure Templates</code> &nbsp;·&nbsp;
  <code>6 Typst Contest Templates</code> &nbsp;·&nbsp;
  <code>30 JSON Schemas</code> &nbsp;·&nbsp;
  <code>2,300+ Automated Tests</code>
</p>

</div>

---

## Live End-to-End Demo

Illustrative 5-gate CLI walkthrough — watch **`doctor`** → **`manifest collect --verify`** → **`paper deai`** → **`paper qa`** → **`delivery pack`** turn green end to end:

<p align="center">
  <img src="docs/assets/showcase/qimen-demo-flow.gif" alt="QIMEN v1.4.4 Animated 5-Step End-to-End Terminal Demo" width="100%" />
</p>

<p align="center">
  <sub><em>1. Toolchain check (<code>qimen doctor</code>) &nbsp;·&nbsp; 2. SHA-256 manifest freeze (<code>qimen manifest collect --verify</code>) &nbsp;·&nbsp; 3. Zero-drift Anti-AI-ese gate (<code>qimen paper deai --verify-against --strict</code>) &nbsp;·&nbsp; 4. 3-stage PDF/LaTeX QA (<code>qimen paper qa</code>) &nbsp;·&nbsp; 5. Official anti-drift delivery pack (<code>qimen delivery pack</code>)</em></sub>
</p>

---

## Why QIMEN?

Generic "write my modeling paper" prompts fail where real judges and peer reviewers actually look: **drifted numbers between code and prose, silent data leakage, complex models that never beat a naive baseline, robotic AI-ese prose, unreadable grayscale figures, and broken LaTeX pages.**

**QIMEN (奇门)** is not a prompt template—it is a deterministic scientific engineering harness. Your intuition stays yours; QIMEN forces every claim, solver output, figure, prose polish, and final PDF through executable verification gates before delivery.

| Dimension | Typical AI Prompt Wrappers | QIMEN Engine (`v1.4.4`) |
| --- | --- | --- |
| **Number Traceability** | Copies numbers from chat memory; silent drift after late-night reruns | Freezes script tables, figures & metrics into `results-manifest.json` with SHA-256 hashes (`qimen manifest collect --verify`) and lints manuscript numbers against manifest records |
| **Baseline Discipline** | Jumps straight to flashy deep/ensemble models without honest comparison | Enforces same-protocol simple baselines (naive, equal-weight, majority-class, zero-feature template), `min_margin_over_baseline` retention gates, and residual attribution for negative results |
| **Data Leakage & Solver Verification** | Fits scalers on full datasets; labels heuristic or time-limited runs "globally optimal" | In-fold `StratifiedKFold`/`GroupKFold`/`TimeSeriesSplit` preprocessing; independent constraint, optimality-gap, PDE grid-convergence & exact rational (`Fraction`/`Decimal`) discrete tie-breaking checks |
| **Publication Typesetting** | Fragile single-file `.tex` snippets with missing fonts, broken citations & contest boilerplate | Quad-target output: **XeLaTeX** + **6 clean-room Typst contest templates** + **DOCX** + evidence-audited two-column **IEEE `IEEEtran`** conference converter, plus framed anonymous `Policy Memo` |
| **Visual & Print QA** | Default Matplotlib plots that collapse in B&W print; uninspected clipped PDFs | **25 publication-grade figure templates** + ITU-R BT.601 grayscale contrast & 300-DPI audit (`qimen figure audit`) + 2×2 labeled PDF visual QA contact sheets (`qimen paper visual-audit`) |
| **Human Ownership** | Generic boilerplate prose that overwrites your original ideas | Freezes raw user intuitions verbatim in `idea_argument_trace`; separates **adoption**, **evidence**, and **wording** while leaving scientific judgment strictly in human hands |
| **Anti-AI-ese Naturalness & Zero-Drift Lock** | "Paraphrase / humanize" prompts that silently mutate metrics, break LaTeX math, or boast fake AI-detector bypass percentages | Deterministic `qimen paper deai` (`--profile competition|thesis`) across `.tex` / `.md` / `.docx` (plus table-cell prose & hidden-run filtering) strips EN/ZH AI cliches, translationese, bureaucratic skeletons, dense semicolon chains & uniform cadence (`burstiness_cv`), emits paragraph-level `LOCKED` surgical briefs, and hard-locks `numbers`, `formulas`, `citations` (including author-year locks), `crossrefs`, and `claims` (`--verify-against --strict`) — transparent style indicator only, zero fabricated detector scores |

---

## End-to-End Architecture

From raw problem statement and human intuition to verified solvers, publication figures, zero-drift prose polishing, quad-target typesetting, and anti-drift delivery:

<p align="center">
  <img src="docs/assets/showcase/showcase-workflow-pipeline.png" alt="QIMEN 8-Stage End-to-End Mathematical Modeling and Publication Pipeline" width="100%" />
</p>

<details>
<summary><strong>View text-based Mermaid diagram</strong></summary>

```mermaid
flowchart LR
    U["Raw Problem & Human Intuition"] --> S1["1-2. Analysis & Insight\nqimen-selection · analysis · insight"]
    S1 --> S2["3-4. Modeling & Verified Runs\nMulti-Solver · PDE/ODE · Zero-Leakage ML"]
    S2 --> S3["5. Figures & Manifest Freeze\n25 Templates · BT.601 QA · SHA-256"]
    S3 --> S4["6. Argument, Trust & De-AI-ese\nEvidence Ledger · Zero-Drift Style Gate"]
    S4 --> S5["7. Quad-Target Typesetting\nXeLaTeX · 6 Typst · DOCX · IEEEtran"]
    S5 --> S6["8. 3-Stage QA & Delivery\nVisual Audit · Clean ZIP · Anti-Drift Pack"]
    S6 -. "Failures route back to source" .-> S2
    S6 -. "Wording / layout fixes" .-> S4
```

</details>

---

## Visual Showcase

Every image below is **100% original and generated directly by QIMEN's own Python engine** on clean synthetic data—zero third-party screenshots, zero manual Illustrator touch-ups.

### 1. Publication-Grade Composite Figures (`25` Matplotlib Templates)
19 core scientific templates plus 6 multi-panel composite templates (`paired-raincloud`, `cv-roc-ci`, `taylor-diagram`, `prediction-marginal-grid`, `corr-split-violin`, `shap-summary-combo`) with deterministic `figure.autolayout=False`, explicit SI/font sizing, and bilingual (`zh`/`en`) styling.

<p align="center">
  <img src="docs/assets/showcase/showcase-figures-gallery.png" alt="QIMEN 25-Template Composite Scientific Figure Gallery" width="100%" />
</p>

### 2. Zero-Drift Anti-AI-ese Academic Style Gate (`qimen paper deai`)
Powered by `src/cumcm_lab/paper_strategy/deai_audit.py` and `_deai_docx_and_anchors.py`, `qimen paper deai` audits Chinese and English `.tex` / `.md` / `.docx` manuscripts (including long table prose while skipping hidden/deleted Word runs) under `--profile competition|thesis` for AI cliches, bureaucratic enumeration skeletons, translationese, dense semicolon chains, uniform sentence-length rhythm (`burstiness_cv`), and overclaims (`language_lint`), emits paragraph-level `LOCKED` surgical rewrite briefs, and enforces **5 hard scientific preservation locks** (`numbers`, `formulas`, `citations` including author-year locks, `crossrefs`, `claims`) across rewrites.

<p align="center">
  <img src="docs/assets/showcase/showcase-deai-gate.png" alt="QIMEN Zero-Drift Anti-AI-ese Academic Style Gate Before and After Showcase" width="100%" />
</p>

```bash
# 1) Diagnose AI-style cliches & sentence rhythm and emit a paragraph-locked surgical brief
qimen paper deai paper/draft.tex --profile competition --emit-brief outputs/deai-brief.md --language auto

# 2) Verify the rewritten manuscript (.tex/.md/.docx) against the untouched original (enforces all 5 hard locks)
qimen paper deai paper/polished.tex --profile competition --verify-against paper/draft.tex --output outputs/deai-report.json --strict
```

> **Honest Scope:** `style_risk_score` is a deterministic lexical, structural, and sentence-rhythm (`burstiness_cv`) indicator only. It **never** fabricates commercial AIGC detector percentages and **never** claims to bypass external screening tools.

### 3. Side-by-Side Print & PDF Visual QA

<table>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>Color vs. ITU-R BT.601 Grayscale Readability QA</strong></p>
      <img src="docs/assets/showcase/showcase-grayscale-qa.png" alt="QIMEN ITU-R BT.601 Grayscale Readability QA" width="100%" />
      <p><code>export_figure(..., grayscale_preview=True)</code> and <code>qimen figure audit</code> check 300+ DPI resolution, blank/flat-plot risk, colormap & pairwise line-series luminance separation in B&W print, and zero CJK residue for English contests.</p>
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>2×2 Labeled PDF Visual Audit Contact Sheet</strong></p>
      <img src="docs/assets/showcase/showcase-visual-audit.png" alt="QIMEN 2x2 Labeled PDF Visual Audit Contact Sheet" width="100%" />
      <p><code>qimen paper visual-audit</code> and <code>qimen paper qa</code> render every PDF page with <code>[OK]</code>/<code>[WARN]</code>/<code>[FAIL]</code> tags—catching unrendered markup (<code>??</code>, <code>[?]</code>, <code>\ref{</code>), margin intrusion, unembedded Standard-14 fonts, and main-body page limits.</p>
    </td>
  </tr>
</table>

### 4. Zero-JS 8-Stage × Per-Question Progress Dashboard (`qimen timeline`)
Tracks all 8 workflow stages alongside a per-question checkpoint matrix (`Q1..Qn`: Baseline · Result · Verified · Figure · In-Paper) directly from CLI auto-traces, project artifacts, and **Codex / Antigravity / DeepSeek Harness** session logs—exported as a single offline HTML file with **zero JavaScript and zero external CDNs**.

<p align="center">
  <img src="docs/assets/showcase/showcase-timeline.png" alt="QIMEN Zero-JS 8-Stage Timeline Dashboard" width="100%" />
</p>

---

## Quick Start

### Option A — macOS / Linux / Cross-Platform (Python 3.10+)

```bash
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
./install.sh --full-stack                 # Or manual venv: python -m venv .venv && source .venv/bin/activate && pip install -e ".[modeling]"
source .venv/bin/activate
qimen doctor
```

### Option B — Windows One-Command Full-Stack Setup (PowerShell)

Automatically sets up a clean `.venv`, installs `.[modeling,solvers,figure-workflow]`, verifies `pip check`, and wires local MiKTeX / TeX Live and Git Perl into process-scoped launchers without mutating your global `PATH`:

```powershell
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
.\install.ps1 -FullStack
.\qimen-local.cmd doctor --strict
```

### Run the Zero-TeX Synthetic Demo

Test the full handoff validation, baseline vs. candidate comparison, and ablation pipeline on a self-contained 4-day deterministic inventory replenishment example (no TeX or external data required):

```bash
# Replace /tmp/qimen-demo with any writable directory outside the QIMEN repo
python examples/sequential_inventory/run_demo.py --project /tmp/qimen-demo --prepare-only
qimen solve --profile innovation_structure --project /tmp/qimen-demo --modeling-handoff /tmp/qimen-demo/handoff.yaml --handoff-validate-only
python examples/sequential_inventory/run_demo.py --project /tmp/qimen-demo --results-only
```

<details>
<summary>Windows PowerShell copy-paste commands for the synthetic demo</summary>

```powershell
$demoProject = Join-Path $env:TEMP 'qimen-demo'
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project $demoProject --prepare-only
.\.venv\Scripts\qimen.exe solve --profile innovation_structure --project $demoProject --modeling-handoff (Join-Path $demoProject 'handoff.yaml') --handoff-validate-only
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project $demoProject --results-only
Get-Content -Encoding UTF8 (Join-Path $demoProject 'summary.md')
```

</details>

Expected deterministic output in `summary.md`: fixed-target baseline total cost **`22`**, demand-following candidate **`10`**, no-adaptation ablation **`22`** (explicitly scoped to those 4 synthetic days, with honest warnings on unrun robustness checks).

### Plug & Play with AI Coding Agents

QIMEN ships native agent instructions at repository root (**[AGENTS.md](AGENTS.md)**, **[CLAUDE.md](CLAUDE.md)**) and **13 Skills** under `.agents/skills/`:

| AI Agent Host | Integration Path | Session Replay in `qimen timeline` |
| --- | --- | --- |
| **Codex** | Auto-loads `AGENTS.md` + `.agents/skills/qimen-*` | `--session auto` supported |
| **Claude Code** | Auto-loads `CLAUDE.md` -> `AGENTS.md` + `.agents/skills/qimen-*` | CLI auto-trace (`qimen-trace.jsonl`) |
| **Antigravity** | Auto-discovers `.agents/skills/qimen-*` + `AGENTS.md` | `--session auto` supported |
| **DeepSeek Harness (`dsh`)** | Loads `AGENTS.md` + `.agents/skills/qimen-*` | `--session auto` supported |

> **Starter Prompt:** *"Read `AGENTS.md` and route via `qimen-router`. Here is our problem statement, dataset, and initial intuition—preserve my original hypothesis, audit data traps first, establish a simple same-protocol baseline before testing our model, and keep every manuscript number tied to `outputs/results-manifest.json`."*

---

## Flagship CLI Cheatsheet

QIMEN organizes contest work around **one default primary trunk** and **opt-in domain accelerators**, so teams never stall deciding which command set to start with:

- **1. Default Primary Path (Free-Form Code + 5-Step Audit & Packaging Gates — works for every contest problem)**: Write custom Python or MATLAB solvers freely to produce CSV tables and figures, then lock quality with five deterministic commands: `qimen doctor` (toolchain check) -> `qimen manifest collect --verify` (register artifacts and lock SHA-256 hashes) -> `qimen figure audit` (verify 300 DPI, B&W grayscale contrast, and zero CJK residue) -> `qimen paper deai` & `qimen paper qa` (anti-drift prose lock and 3-stage PDF/LaTeX QA) -> `qimen delivery pack` & `qimen report` (official contest naming archive and offline HTML audit cockpit).
- **2. Standard Domain Accelerators (Opt-In)**: When a sub-question fits standard time-series forecasting, LP/MILP optimization, multi-criteria evaluation, or statistical testing, invoke `qimen prediction run`, `qimen optimization run`, `qimen evaluation run`, or `qimen statistics run` for built-in same-protocol baselines and leakage-free validation splits; graduate theses run separately via the `thesis` CLI entrypoint.

| Task | Command (`v1.4.4`) |
| --- | --- |
| **1. Environment & toolchain check** | `qimen doctor` *(or `qimen doctor --strict --json`)* |
| **2. Custom-script manifest freeze & drift check** | `qimen manifest collect --project ./my-project` &nbsp;/&nbsp; `qimen manifest collect --project ./my-project --verify` |
| **3. Figure DPI, grayscale & zero-CJK audit** | `qimen figure audit outputs/figures --min-dpi 300 --english-only --strict` |
| **4a. Zero-drift anti-AI-ese style audit & lock check** | `qimen paper deai paper/draft.tex --profile competition --emit-brief outputs/deai-brief.md` &nbsp;/&nbsp; `qimen paper deai paper/polished.tex --verify-against paper/draft.tex --strict` |
| **4b. One-shot 3-stage paper QA** *(LaTeX/template + language lint + PDF visual audit)* | `qimen paper qa --tex paper/main.tex --pdf paper/main.pdf --contest apmcm --max-body-pages 25 --strict` |
| **5a. Official contest delivery pack & AI declaration** | `qimen delivery pack --project ./my-project --contest apmcm --problem-code B --team-number 260001 --emit-ai-tex paper/ai_declaration.tex --strict` |
| **5b. Offline interactive HTML audit dashboard** | `qimen report --project ./my-project --run` *(single-file `outputs/qimen-report.html` with live SVG margin/bleed overlays & SHA-256 ledger)* |
| **Opt-in: 4 standard domain accelerators** | `qimen prediction run` / `qimen optimization run` / `qimen evaluation run` / `qimen statistics run` *(with `--project ./my-project --config ...`)* |
| **Ext: PDF 2×2 contact sheet & layout/font audit** | `qimen paper visual-audit paper/main.pdf --out outputs/visual-audit --grid 2x2 --max-body-pages 25 --require-embedded-fonts --html` |
| **Ext: Clean-room modular Typst export** *(6 contest templates)* | `qimen paper export-typst paper/draft.md --out outputs/typst-paper --contest apmcm --problem-code B --team-number 260001` |
| **Ext: Offline 8-stage × per-question dashboard** | `qimen timeline ./my-project --session auto --watch 5` |
| **Ext: Competition paper -> IEEE `IEEEtran` conference** | `qimen conference convert --source ./my-project --output ./ieee-paper` &nbsp;/&nbsp; `qimen conference audit --dir ./ieee-paper --json` |

---

## 13 Coordinated Agent Skills

Every skill under `.agents/skills/` has a narrow job boundary, deterministic Python backing in `src/cumcm_lab/`, and zero duplicated scientific math:

| # | Skill | Title | Stage | Core Responsibility |
| :-: | --- | --- | --- | --- |
| 1 | `qimen-router` | 奇门·门枢 | Orchestration | Routes tasks to the right specialist, paces 72-hour contests, manages bounded parallelism |
| 2 | `qimen-selection` | 奇门·择势 | Intake | Compares candidate contest problems (A/B/C) against team skills and verifiable risk |
| 3 | `qimen-analysis` | 奇门·观象 | Decomposition | Decomposes sub-questions, audits 5 physical/industrial data traps, separates facts from assumptions |
| 4 | `qimen-insight` | 奇门·悟理 | Ideation | Turns raw human intuition into falsifiable hypotheses & discriminative verification criteria |
| 5 | `qimen-modeling` | 奇门·立模 | Modeling | Literature-informed model design, zero-feature template baselines, 5-minute discriminative gates |
| 6 | `qimen-experiment` | 奇门·推演 | Computation | Multi-solver runs, reproducible logging, feasibility/optimality/rational tie-breaking checks |
| 7 | `qimen-figure` | 奇门·绘象 | Visualization | 25 publication-grade figure templates, BT.601 grayscale QA, English-contest zero-CJK enforcement |
| 8 | `qimen-argument` | 奇门·立论 | Writing | Evidence-bound full-paper drafting with pain-point -> mechanism -> formula -> gain -> boundary spine |
| 9 | `qimen-trust` | 奇门·显证 | Refinement | Sharpens abstracts, findings & policy memos and runs zero-drift anti-AI-ese naturalness passes (`qimen paper deai`) without altering numbers, formulas, citations, cross-refs, or claim strength |
| 10 | `qimen-review` | 奇门·验章 | Verification | Splits deterministic QA (`qimen paper qa`) from independent adversarial scientific review |
| 11 | `qimen-typesetter` | 奇门·成章 | Typesetting | Formula, table, figure & layout compilation across XeLaTeX, Typst (6 templates) & DOCX |
| 12 | `qimen-delivery` | 奇门·封卷 | Packaging | Official contest packaging, clean support ZIP filtering, anti-drift manifest freeze & IEEE export |
| 13 | `qimen-coach` | 奇门·传习 | Training | Teaches modeling methods, baseline design, validation logic & post-contest debriefs |

<details>
<summary><strong>Explore the Scientific Solver Stack, 25 Figure Templates & 7 MATLAB Reference Workflows</strong></summary>

- **Optimization & Exact Verification (`src/cumcm_lab/optimization/`, `mechanistic/`)**:
  - LP / MILP / CP-SAT / Convex solvers: SciPy HiGHS (default), OR-Tools (`pywraplp` GLOP/SCIP/CBC + `solve_cpsat_model`), PuLP (HiGHS/CBC), CVXPY (QP/SOCP/convex), native HiGHSpy.
  - Independent constraint & objective recomputation, honest optimality-gap status (`OPTIMAL` vs. `FEASIBLE`), and exact rational (`Fraction`/`Decimal`/`int`) discrete tie-breaking (`select_discrete_optimum`) to eliminate IEEE-754 summation drift.
- **Mechanistic Simulation & Uncertainty (`src/cumcm_lab/mechanistic/`)**:
  - 1D advection-diffusion-reaction finite-volume MOL PDE solver (Dirichlet / Neumann / Robin boundaries, `N` vs. `2N` grid convergence & conservation residual check), verified ODE solving (`RK45`/`Radau`) & SVD parameter identifiability calibration, Owen-perturbed Sobol (`S1`/`ST`) global sensitivity, and antithetic Monte Carlo with Student-t & Wilson intervals.
- **Zero-Leakage ML, Statistics & Multi-Criteria Evaluation (`src/cumcm_lab/statistics/`, `evaluation/`, `prediction/`)**:
  - Strict in-fold imputation, encoding & scaling across `StratifiedKFold`, `GroupKFold`, `StratifiedGroupKFold`, and `TimeSeriesSplit`; automatic comparison against `majority_class` and `logistic_l2`; Bootstrap ARI clustering stability; Entropy Weight, CRITIC, TOPSIS, AHP (fail-closed without explicit source matrix), and DEA CCR with equal-weight baselines.
- **25 Publication-Grade Matplotlib Templates (`src/cumcm_lab/figures/`)**:
  - **19 Core Templates**: `trend-uncertainty`, `model-comparison`, `residual-diagnostic`, `sensitivity-robustness`, `pareto-feasible-region`, `heatmap-ranking-stability`, `structure-path-2d3d`, `mechanism-strategy`, `threshold-phase`, `search-space-compression`, `distribution`, `parameter-contour`, `scatter-fit`, `bar-chart`, `boxplot`, `trajectory`, `coverage-region`, `surface-3d`, `convergence`.
  - **6 Multi-Panel Composite Templates**: `paired-raincloud`, `cv-roc-ci`, `taylor-diagram`, `prediction-marginal-grid`, `corr-split-violin`, `shap-summary-combo`.
- **7 Self-Contained Synthetic MATLAB Workflows (`examples/matlab/`)**: Capacitated facility location, job-shop scheduling, Newton cooling ODE, OLS regression, queue staffing simulation, time-series forecasting, and TOPSIS evaluation.

</details>

---

## Dual-System Architecture: Competitions (`qimen`) + Graduate Thesis (`thesis`)

QIMEN shares one verified evidence core across two strictly isolated project tracks—neither track ever contaminates the other's state, templates, or review standards (see **[THESIS.md](THESIS.md)** and **[docs/TWO_SYSTEMS.md](docs/TWO_SYSTEMS.md)**):

| Track | Entrypoint | Target Use Cases | Native Output Targets & Governance |
| --- | --- | --- | --- |
| **Competition Track** | `qimen` | **CUMCM**, **MCM/ICM**, **APMCM**, **MathorCup**, **Huawei Cup (`huaweibei`)**, **Huashu Cup (`huashubei`)** | XeLaTeX + **6 clean-room Typst templates** + DOCX + **IEEE `IEEEtran`** converter; official naming (`<Problem>apmcm<Team>.pdf`, `fj.zip`, `ai.pdf`), body-page caps, framed `Policy Memo`, and `129` structured CUMCM historical problem indices |
| **Thesis Track** | `thesis` | Engineering & Mathematics undergraduate / graduate theses (`--type mathematics` or `--type engineering`) | SymPy routine derivation (`thesis derive`), `HUMAN_PROOF_REVIEW` & `HUMAN_REWRITE_REVIEW` records, custom university LaTeX/DOCX template binding, run-versioned revisions, and optional external skill handoff—never injects contest timers or sub-question templates |

---

## The 4 Scientific Integrity Baselines

Every QIMEN workflow enforces four non-negotiable engineering baselines from **[AGENTS.md](AGENTS.md)**:

1. **Complete Per-Question Answers** — Every sub-question receives an explicit, computed answer; partial scopes openly declare what remains unfinished.
2. **Mandatory Baseline Discipline** — Every complex model is benchmarked against a same-protocol simple baseline (naive, equal-weight, majority-class, or zero-feature template) and must justify its added complexity.
3. **Zero-Drift Number & Artifact Traceability** — Manuscript numbers and figures trace directly to `outputs/results-manifest.json` and logged runs; unrun is never labeled run, and unverified is never labeled verified.
4. **Calibrated Claims, Zero Fabrication** — Correlation is never upgraded to causation; heuristic or time-limited solutions are never called globally optimal; datasets, citations, expert matrices, and author opinions are never fabricated.

> **Honest Scope Notice:** QIMEN is a scientific rigor harness, not an autonomous award machine. It does **not** replace human modeling judgment, certify non-trivial mathematical proofs without human review, or guarantee peer-review / EI acceptance. External tools (`xelatex`, `typst`, `MATLAB`, `OriginPro`) are detected honestly and never silently installed. Historical contest support ships `129` structured metadata indices only—zero bundled third-party PDFs.

---

## Documentation Hub

| Audience | Guides & References |
| --- | --- |
| **First-Time Users** | [Start Here](docs/beginner/00_START_HERE.md) · [First Run](docs/beginner/02_FIRST_RUN.md) · [Read Results](docs/beginner/05_READ_RESULTS.md) · [Build Paper](docs/beginner/06_BUILD_PAPER.md) · [Common Errors & FAQ](docs/beginner/07_COMMON_ERRORS.md) |
| **Modeling & Paper Workflows** | [Dual Systems (`qimen` & `thesis`)](docs/TWO_SYSTEMS.md) · [IEEE Conference Export](docs/CONFERENCE_EXPORT.md) · [ChatGPT + QIMEN](docs/CHATGPT_WITH_QIMEN.md) · [Refine Mode](docs/refine-mode.md) · [Modeling Handoff Template (ZH)](templates/建模交接单.md) |
| **Engineering & Governance** | [Architecture](docs/architecture.md) · [Release Status](docs/RELEASE_STATUS.md) · [Product Reference](docs/advanced/PRODUCT_REFERENCE.md) · [Developer Guide](docs/developer/README.md) · [Changelog](CHANGELOG.md) |

---

## Roadmap

- [ ] **PyPI Release (`pip install qimen`)** — Publish signed wheel and sdist packages alongside GitHub Releases.
- [ ] **Paired Blind Contest Benchmark Suite** — Publish reproducible A/B benchmarks on unseen synthetic & public modeling tasks comparing unassisted vs. QIMEN-gated agents.
- [ ] **Expanded Academic Export Targets** — Add Springer LNCS and Elsevier templates alongside the existing IEEE `IEEEtran` evidence-audited converter.
- [ ] **Cross-Host MCP & Harness Connectors** — First-class MCP inspection tools for `results-manifest.json`, visual audit sheets, and live timeline streaming.

---

## Contributing

Contributions—from new clean-room scientific figure templates and solver adapters to contest templates, documentation, and bug reports—are warmly welcome!

- Read **[CONTRIBUTING.md](CONTRIBUTING.md)** for cross-platform dev setup, test suites, and PR checklists.
- Review our **[Code of Conduct](CODE_OF_CONDUCT.md)** and **[Security & Contest Privacy Policy](SECURITY.md)**.
- Found a bug or want to propose a template? Open a [GitHub Issue](https://github.com/fengf5723-arch/QIMEN/issues).

---

## Citation

If QIMEN helps your modeling workflow, reproducible research, or academic tooling, click **"Cite this repository"** on GitHub (via **[CITATION.cff](CITATION.cff)**) or cite:

```bibtex
@software{qimen2026,
  title   = {QIMEN: Evidence-Driven Mathematical Modeling, Verification, and Publication Engine for AI Agents},
  author  = {QIMEN Contributors},
  year    = {2026},
  version = {1.4.4},
  license = {Apache-2.0},
  url     = {https://github.com/fengf5723-arch/QIMEN}
}
```

---

## Star History

<a href="https://star-history.com/#fengf5723-arch/QIMEN&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=fengf5723-arch/QIMEN&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=fengf5723-arch/QIMEN&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=fengf5723-arch/QIMEN&type=Date" width="100%" />
  </picture>
</a>

---

## License

Licensed under the **Apache License, Version 2.0**. See **[LICENSE](LICENSE)**, **[NOTICE](NOTICE)**, and **[THIRD_PARTY_NOTICE.md](THIRD_PARTY_NOTICE.md)** for full details.
