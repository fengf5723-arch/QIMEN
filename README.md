<div align="center">

<img src="docs/assets/showcase/qimen-banner.png" alt="QIMEN — Evidence-Driven Mathematical Modeling & Publication Engine for AI Agents" width="100%" />

# QIMEN · 奇门 `2.0.0`

### **Turn bold intuition into falsifiable models, verifiable numbers, and publication-ready papers.**

*An open-source, AI-minimal, evidence-gated mathematical modeling, five-engine verification, publication visualization, and quad-target typesetting harness for AI coding agents (**Codex · Claude Code · Antigravity · DeepSeek Harness**) and human researchers.*

<p>
  <strong>English</strong> &nbsp;|&nbsp;
  <a href="README_ZH.md"><strong>简体中文</strong></a> &nbsp;|&nbsp;
  <a href="#live-end-to-end-demo">Live Demo</a> &nbsp;|&nbsp;
  <a href="#dynamic-contest-governance-contest-profilejson">Dynamic Rules</a> &nbsp;|&nbsp;
  <a href="#quick-start">Quick Start</a> &nbsp;|&nbsp;
  <a href="#unified-200-cli-cheatsheet">CLI Reference</a> &nbsp;|&nbsp;
  <a href="#13-concise-agent-skills">13 Skills</a> &nbsp;|&nbsp;
  <a href="docs/CONFERENCE_EXPORT.md">IEEE Export</a>
</p>

<p>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-v2.0.0-0EA5E9?style=flat-square" alt="Version v2.0.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-10B981?style=flat-square" alt="License Apache-2.0" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/fengf5723-arch/QIMEN/ci.yml?branch=main&style=flat-square&label=CI" alt="CI Status" /></a>
  <a href="#13-concise-agent-skills"><img src="https://img.shields.io/badge/agent%20skills-13%20Skills-6366F1?style=flat-square" alt="13 Skills" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/stargazers"><img src="https://img.shields.io/github/stars/fengf5723-arch/QIMEN?style=flat-square&logo=github&color=F59E0B" alt="GitHub Stars" /></a>
</p>

<p>
  <code>&lt;= 14,500 LOC Core (~10× Leaner)</code> &nbsp;·&nbsp;
  <code>13 Skills + 4 Core Cards</code> &nbsp;·&nbsp;
  <code>5 Domain Engines</code> &nbsp;·&nbsp;
  <code>25 Figure Templates</code> &nbsp;·&nbsp;
  <code>6 Typst + LaTeX Templates</code> &nbsp;·&nbsp;
  <code>Dynamic Contest Profiles</code>
</p>

</div>

---

## Live End-to-End Demo

Deterministic 5-gate CLI loop — **`doctor`** → **`manifest collect --verify`** → **`figure audit`** → **`paper deai` & `paper qa`** → **`delivery pack` & `report`**:

<p align="center">
  <img src="docs/assets/showcase/qimen-demo-flow.gif" alt="QIMEN 5-Step End-to-End Terminal Demo" width="100%" />
</p>

<p align="center">
  <sub><em>1. Toolchain check (<code>qimen doctor</code>) &nbsp;·&nbsp; 2. SHA-256 manifest lock (<code>qimen manifest collect --verify</code>) &nbsp;·&nbsp; 3. 300-DPI / grayscale / zero-CJK figure audit (<code>qimen figure audit --strict</code>) &nbsp;·&nbsp; 4. Zero-drift Anti-AI-ese &amp; 3-stage PDF/LaTeX QA (<code>qimen paper deai</code> + <code>qimen paper qa</code>) &nbsp;·&nbsp; 5. Official anti-drift archive &amp; cockpit (<code>qimen delivery pack</code> + <code>qimen report</code>)</em></sub>
</p>

---

## Why QIMEN 2.0.0?

Generic "write my modeling paper" prompts fail where judges and peer reviewers look first: **drifted numbers after late-night code reruns, silent data leakage, complex models that lose to a naive baseline, robotic AI-ese prose, unreadable B&W print plots, and broken or over-limit PDFs.**

**QIMEN 2.0.0** eliminates heavyweight state-machine ceremony—distilling `src/cumcm_lab/` down ~10× to **`<= 14,500` zero-cycle lines**, a `< 1 KB` **[AGENTS.md](AGENTS.md)**, **13 sub-45-line Agent Skills**, and **4 sub-100-line reference cards**—while keeping every executable verification gate and adding live dynamic contest-rule injection:

| Dimension | Typical AI Prompt Wrappers | QIMEN `2.0.0` (AI-Minimal · Dynamic Contest Rules) |
| --- | --- | --- |
| **Dynamic Contest Rules** | Hardcoded stale page caps and filenames | Verify latest official rules via user docs + web search, then drop a 10-line `contest-profile.json` or pass `--contest-config` to override language, page caps, TOC, AI declaration, and official naming |
| **Number Traceability** | Copies numbers from chat memory; silent drift after reruns | Locks tables, figures & scripts in `outputs/results-manifest.json` with SHA-256 (`qimen manifest collect --verify`) and lints model-metric bindings (`qimen paper lint`) |
| **Baseline & Leakage Discipline** | Fits scalers on full datasets; calls heuristics "globally optimal" | Same-protocol simple baselines + 5-minute discriminative checks; in-fold preprocessing; independent constraint/gap checks, exact rational (`Fraction`/`Decimal`) tie-breaking & PDE `N` vs `2N` grid convergence |
| **Visual & Print QA** | Default plots collapse in B&W print; uninspected PDFs | **25 clean-room Matplotlib templates** (`qimen figure list/render`) + ITU-R BT.601 grayscale, 300-DPI & zero-CJK checks (`qimen figure audit`) + 2×2 PDF contact sheets (`qimen paper visual-audit`) |
| **Zero-Drift Anti-AI-ese Gate** | Paraphrasers mutate metrics, break math, or boast fake detector scores | `qimen paper deai` across `.tex`/`.md`/`.docx` (`--profile competition\|thesis`) emits `LOCKED` briefs and enforces **5 hard locks** (`numbers`, `formulas`, `citations`, `crossrefs`, `claims`) via `--verify-against --strict` |
| **Quad-Target Typesetting & Packaging** | Fragile `.tex` snippets and messy manual ZIPs | **XeLaTeX** + **6 Typst contest templates** + **DOCX** + two-column **IEEE `IEEEtran`** converter; `qimen delivery pack --strict` filters raw data/caches into clean official archives |

---

## Dynamic Contest Governance (`contest-profile.json`)

Alongside built-in profiles for `cumcm`, `mcm-icm`, `apmcm`, `mathorcup`, `huaweibei`, and `huashubei`, any annual rule change or new contest can be injected without touching Python source code—place `contest-profile.json` at project root or `outputs/` (or pass `--contest-config <path>`):

```json
{
  "contest_id": "apmcm",
  "display_name": "2026 APMCM",
  "language": "en",
  "english_only": true,
  "default_max_body_pages": 25,
  "default_max_total_pages": null,
  "recommends_toc": true,
  "placeholder_team_tokens": ["APMCM0000"],
  "book_page_policy": "apmcm_m_marker",
  "ai_declaration_policy": "placeholder_warning",
  "paper_pdf_template": "{problem}apmcm{team}.pdf"
}
```

---

## Visual Showcase

Every image below is generated directly by QIMEN's clean-room Python engine on synthetic data:

<p align="center">
  <img src="docs/assets/showcase/showcase-workflow-pipeline.png" alt="QIMEN End-to-End Mathematical Modeling and Publication Pipeline" width="100%" />
</p>

### 1. 25 Publication-Grade Figure Templates (19 Base + 6 Multi-Panel Composite)

Includes `paired-raincloud`, `cv-roc-ci`, `taylor-diagram`, `prediction-marginal-grid`, `corr-split-violin`, and `shap-summary-combo` via `qimen figure list` and `qimen figure render`:

<p align="center">
  <img src="docs/assets/showcase/showcase-figures-gallery.png" alt="QIMEN 25-Template Composite Scientific Figure Gallery" width="100%" />
</p>

### 2. Zero-Drift Anti-AI-ese Academic Style Gate (`qimen paper deai`)

<p align="center">
  <img src="docs/assets/showcase/showcase-deai-gate.png" alt="QIMEN Zero-Drift Anti-AI-ese Academic Style Gate" width="100%" />
</p>

```bash
qimen paper deai paper/draft.tex --profile competition --emit-brief outputs/deai-brief.md --language auto
qimen paper deai paper/polished.tex --profile competition --verify-against paper/draft.tex --output outputs/deai-report.json --strict
```

### 3. Grayscale Print QA, 2×2 PDF Visual Audit & Zero-JS Timeline Dashboard

<table>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>Color vs. ITU-R BT.601 Grayscale Readability QA</strong></p>
      <img src="docs/assets/showcase/showcase-grayscale-qa.png" alt="QIMEN ITU-R BT.601 Grayscale Readability QA" width="100%" />
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>2×2 Labeled PDF Visual Audit Contact Sheet</strong></p>
      <img src="docs/assets/showcase/showcase-visual-audit.png" alt="QIMEN 2x2 Labeled PDF Visual Audit Contact Sheet" width="100%" />
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/showcase/showcase-timeline.png" alt="QIMEN Zero-JS 8-Stage Timeline Dashboard" width="100%" />
</p>

---

## Quick Start

### Option A — macOS / Linux / Cross-Platform (Python 3.10+)

```bash
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
./install.sh --full-stack     # Or manual venv: python -m venv .venv && source .venv/bin/activate && pip install -e ".[modeling]"
source .venv/bin/activate
qimen doctor
qimen smoke
```

### Option B — Windows One-Command Full-Stack Setup (PowerShell)

```powershell
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
.\install.ps1 -FullStack
.\qimen-local.cmd doctor --strict
.\qimen-local.cmd smoke
```

### Run the Minimal Smoke Example & Repository Gate

```bash
python -B examples/minimal/run_smoke.py
python -B scripts/check_repo.py
```

### Plug & Play with AI Coding Agents

Open the repository in **Codex**, **Claude Code**, **Antigravity**, or **DeepSeek Harness**—each host auto-discovers `< 1 KB` **[AGENTS.md](AGENTS.md)** (and **[CLAUDE.md](CLAUDE.md)**), all **13 Skills** under `.agents/skills/qimen-*`, and the **4 Reference Cards** under `references/`.

---

## Unified 2.0.0 CLI Cheatsheet

All capabilities are exposed through `qimen` (alias `cumcm-lab`), `thesis`, and `conference`:

| Category | Command (`v2.0.0`) |
| --- | --- |
| **Readiness & Smoke** | `qimen doctor [--strict] [--json]` &nbsp;·&nbsp; `qimen smoke` |
| **Gate 1 — Lock SHA-256 Manifest** | `qimen manifest collect --project <dir>` &nbsp;·&nbsp; `qimen manifest collect --project <dir> --verify` |
| **Gate 2 — 25 Figure Templates & Audit** | `qimen figure list` &nbsp;·&nbsp; `qimen figure render --template <id> --data <a.json> --out <fig>` &nbsp;·&nbsp; `qimen figure audit <dir>/figures --min-dpi 300 [--english-only] --strict` |
| **Gate 3 — 5-Lock Anti-AI-ese Polish** | `qimen paper deai <draft> --profile competition\|thesis --emit-brief <brief.md>` &nbsp;·&nbsp; `qimen paper deai <new> --verify-against <draft> --strict` |
| **Gate 4 — 3-Stage Paper QA** | `qimen paper qa --project <dir> --tex <main.tex> --pdf <main.pdf> [--contest <id>] [--contest-config <json>] --strict` *(also individual `paper check` / `paper lint` / `paper visual-audit`)* |
| **Gate 5 — Official Archive & Cockpit** | `qimen delivery pack --project <dir> --contest <id> --problem-code <P> --team-number <T> --strict` &nbsp;·&nbsp; `qimen report --project <dir> --run` |
| **Typesetting & IEEE Export** | `qimen paper export-typst` / `export-latex` / `export-docx` / `to-conference` &nbsp;·&nbsp; `qimen conference convert` / `audit` |
| **5 Domain Compute Engines** | `qimen prediction run` &nbsp;·&nbsp; `qimen optimization run` &nbsp;·&nbsp; `qimen evaluation run` &nbsp;·&nbsp; `qimen statistics run` &nbsp;·&nbsp; `qimen mechanistic run` *(all support `--help`)* |
| **Offline Timeline & Trace** | `qimen timeline <dir> [--session auto]` &nbsp;·&nbsp; `qimen trace <dir> --skill <name> --event start\|end` |
| **Graduate Thesis CLI (`thesis`)** | `thesis init --project <dir> --type engineering\|mathematics` &nbsp;·&nbsp; `thesis derive --expression <expr>` &nbsp;·&nbsp; `thesis build --project <dir>` &nbsp;·&nbsp; `thesis status --project <dir>` |

---

## 13 Concise Agent Skills

Every `.agents/skills/qimen-*/SKILL.md` is distilled to **25–45 lines** backed by deterministic Python verification in `src/cumcm_lab/`:

| # | Skill | Title | Core Responsibility |
| :-: | --- | --- | --- |
| 1 | `qimen-router` | 奇门·门枢 | Task routing, dynamic contest-rule setup, 5-gate main loop & bounded parallelism |
| 2 | `qimen-selection` | 奇门·择势 | Web-verified contest rules + team-capability comparison across candidate problems |
| 3 | `qimen-analysis` | 奇门·观象 | Per-question hard-constraint decomposition & 5 physical/industrial data trap checks |
| 4 | `qimen-insight` | 奇门·悟理 | Literature-inspired structural ideation turning raw human intuition into falsifiable claims |
| 5 | `qimen-modeling` | 奇门·立模 | Enforces same-protocol simple baselines, 5-minute discriminative checks & leak-free splits |
| 6 | `qimen-experiment` | 奇门·推演 | Free-form or 5-engine execution, independent constraint/PDE verification & SHA-256 lock |
| 7 | `qimen-figure` | 奇门·绘象 | 25 Matplotlib templates plus 300-DPI, BT.601 grayscale & zero-CJK visual audit |
| 8 | `qimen-argument` | 奇门·立论 | Evidence-bound drafting across sub-questions, reviewer-first abstract & actionable Policy Memo |
| 9 | `qimen-trust` | 奇门·显证 | Sharpens wording and runs 5-lock zero-drift `qimen paper deai` passes |
| 10 | `qimen-typesetter` | 奇门·成章 | Compiles XeLaTeX, 6 clean-room Typst contest templates & DOCX with visual preflight |
| 11 | `qimen-review` | 奇门·验章 | Combines 3-stage `qimen paper qa` with independent read-only adversarial scientific review |
| 12 | `qimen-delivery` | 奇门·封卷 | Anti-drift official contest packaging, clean support ZIPs, HTML cockpit & IEEE conversion |
| 13 | `qimen-coach` | 奇门·传习 | Teaches modeling formulation, baseline discipline, validation & post-contest debriefs |

---

## Documentation Hub

| Category | Guides & Reference Cards |
| --- | --- |
| **Rules & Dual Tracks** | [AGENTS.md](AGENTS.md) · [Graduate Thesis Guide (THESIS.md)](THESIS.md) · [Dual Systems (`qimen` & `thesis`)](docs/TWO_SYSTEMS.md) · [IEEE Conference Export](docs/CONFERENCE_EXPORT.md) |
| **4 Core Reference Cards** | [Modeling & Baselines](references/modeling-and-baselines.md) · [Figures & Visual Rules](references/figure-and-visual-rules.md) · [Writing & 5-Lock Anti-AI-ese](references/writing-and-deai.md) · [Typesetting & Dynamic Delivery](references/typesetting-and-delivery.md) · [Skill Routing Index](references/routing-index.yaml) |
| **Engineering & Governance** | [Architecture (2.0.0)](docs/architecture.md) · [Result Manifest Schema](schemas/result-manifest.schema.json) · [Repository Gate (`scripts/check_repo.py`)](scripts/check_repo.py) · [Contributing](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) |

---

## Citation

```bibtex
@software{qimen2026,
  title   = {QIMEN: Evidence-Driven Mathematical Modeling, Verification, and Publication Engine for AI Agents},
  author  = {QIMEN Contributors},
  year    = {2026},
  version = {2.0.0},
  license = {Apache-2.0},
  url     = {https://github.com/fengf5723-arch/QIMEN}
}
```

---

## License

Licensed under the **Apache License, Version 2.0**. See **[LICENSE](LICENSE)**, **[NOTICE](NOTICE)**, and **[THIRD_PARTY_NOTICE.md](THIRD_PARTY_NOTICE.md)** for full details.
