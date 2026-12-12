# QIMEN Release Status (`v1.4.3`)

The local release checks the full paper QA decision, source hashes, packaged files and current results before reporting readiness. Forecasts use date-aligned features and matching training windows. Manuscript checks preserve model and metric assignments.

## Historical public release and verification results

First public **Apache-2.0** release (`1.0.0`, `https://github.com/fengf5723-arch/QIMEN`): full evidence-driven mathematical modeling, multi-solver verification, 25 publication-grade Matplotlib figure templates + BT.601 grayscale QA, deterministic zero-drift `qimen paper deai` across `.tex`/`.md`/`.docx` (with `--profile competition|thesis`, table-cell scanning, author-year citation locks & paragraph `LOCKED` briefs), unified 3-stage `qimen paper qa`, `qimen manifest collect --verify`, `qimen figure audit`, `qimen delivery pack`, clean-room XeLaTeX / 6 Typst contest templates / DOCX / IEEE `IEEEtran` export, standalone wheel packaging, PEP 562 lazy loading, and dual-OS CI/Release workflows.

```
VERSION = 1.0.0
LICENSE = Apache-2.0
COMPETITION_READY = TRUE
PUBLIC_RELEASE_READY = TRUE
CLEAN_ROOM_TYPESETTER = PASS
PERL = PASS
LATEXMK = PASS
XELATEX = PASS
DOCX = PASS
PDF = PASS
GBK_DOCTOR_JSON = PASS
QIMEN_RUNTIME_ORIGIN = PASS
```

## Public Open-Source Redistribution & Licensing Status

- **Project License**: Licensed under the **Apache License, Version 2.0** (see [LICENSE](../LICENSE) and [NOTICE](../NOTICE), `Copyright 2026 QIMEN Contributors`).
- **Clean-Room Typesetter Completion**: All legacy unlicensed third-party demonstration images, reference screenshots, and external plotting/check scripts have been permanently removed from `.agents/skills/qimen-typesetter/` and `docs/assets/`. The remaining templates (`qimen-cumcm.cls`, `qimen-paper.sty`, `apmcm.tex`, `mathorcup.tex`, clean-room `main.tex`, and 6 Typst contest templates), cross-platform XeLaTeX runtime discovery (`latex_runtime.py`), and frozen-delivery gate (`run_stage_gate.py`) are first-party clean-room Apache-2.0 implementations.
- **Original Visual Showcase**: All showcase images under `docs/assets/showcase/` are original synthetic outputs generated reproducibly by QIMEN itself.
- **Third-Party Dependencies & Host Tools**: Python packages are installed from PyPI (not vendored) and external host toolchains (`XeLaTeX`/`pdfLaTeX`/`latexmk`, `Typst`, `Perl`, `LibreOffice`, `Draw.io`, `MATLAB`, `OriginPro`) are discovered on demand without bundling; full provenance and license scope are documented in [THIRD_PARTY_NOTICE.md](../THIRD_PARTY_NOTICE.md).

## Tested Entrypoints and Verified Artifacts (1.0.0)

Instead of a single blanket end-to-end badge, each tested entrypoint and its verified artifacts are broken out below:

| Tested Entrypoint | Verification Scope | Verified Artifacts & Outcome |
| --- | --- | --- |
| `1.0.0` CLI, sidecar, APMCM, timeline, lint, de-AI-ese, Typst & contract unit suites | `test_v140_cli_qa`, `test_v140_sidecar_and_delivery`, `test_apmcm_english_pipeline`, `test_apmcm_memo_and_actionability`, `test_paper_visual_audit`, `test_paper_language_lint`, `test_paper_number_lint`, `test_paper_deai`, `test_paper_deai_docx_anchors`, `test_qimen_timeline`, `test_v130_cli_integration`, `test_typst_typesetter`, `test_release_check`, `test_state_writeability_contract`, `test_gate_scripts`, `test_strategy_and_doctor_fixes` | All verified passing after post-audit fixes (0 failed, 0 errors), including `Draft202012Validator` validation of `sidecar_artifacts` against `schemas/result-manifest.schema.json`, `--verify` drift checks, clean support ZIP exclusion, `--max-body-pages`, and zero-drift anti-AI-ese lock verification (`numbers`, `formulas`, `citations` including author-year, `crossrefs`, `claims`) |
| `pytest tests/test_paper_check.py` | Official `<Problem>apmcm<Team>.tex` & `apmcmthesis`/`\baominghao` detection, `\ContinuedFloat`, `chktex` W36 demotion, APMCM `[M]` book page checks, 25-page body limit with multi-page TOC and unlimited appendices, `sidecar_artifacts` Policy Memo isolation, `run_paper_check` & CLI flags, GBK stdout fallback | `44/44` PASS |
| Repository contracts, agent-text lint & static release gate (`scripts/check_contracts.py`, `scripts/check_agent_text.py --strict` & `scripts/release_check.py --fast`) | Structure (`scripts/check_structure.py`), 12-rule agent-text mechanical lint (`scripts/check_agent_text.py --strict`), cross-skill policy consistency (`scripts/check_policy_consistency.py`), resource contract (`scripts/check_resource_contract.py`), eval contracts (`scripts/run_evals.py`), version alignment (`1.0.0`), syntax, hygiene, path residue, dependencies, artifact v2, complexity | All contract checks, agent-text checks, and static release gate stages PASS |
| Full repository pytest, `ruff` (py310), lazy-startup & standalone wheel E2E | All `253/253` `tests/test_*.py` suites, `ruff check src scripts tests` (`target-version = "py310"`), PEP 562 lazy loading (`thesis --help` `93 ms`, `conference --help` `130 ms`, `import cumcm_lab.prediction` `102 ms`), `core → runtime → contracts` DAG gate, and isolated `qimen-1.0.0-py3-none-any.whl` + external venv E2E (`qimen doctor`, `qimen smoke`, `qimen manifest --help`, `qimen paper export-typst`) | `253/253` suites PASS, `ruff` 0 errors, `11/11` standalone wheel + external venv checks PASS |
| Real 48-page 2026 APMCM regression QA (`Bapmcm26311360.pdf`) | End-to-end check on a real 48-page APMCM English paper via `paper_visual_audit`, `language_lint`, `paper_check`, and `qimen figure audit` | `visual_audit` accurately detected `front_matter_pages=2`, `appendix_start_page=27`, `body_page_count=24 <= 25` (0 errors); `language_lint` emitted 0 `H1`–`H5` false positives; `paper_check` emitted 0 `\ContinuedFloat` / `chktex` W36 blocking errors; `qimen figure audit` passed on `outputs/figures` |

## Remaining Uncovered Scenarios & What This Release Does Not Certify

- **System-level `typst` CLI installation on local host PATH**: The local verification workstation did not have the standalone `typst` executable installed on global PATH (`optional_tools.typst=false`, install hint `winget install Typst.Typst` or `brew install typst`); Typst formula/template compilation tests (`76/76` formulas across Typst `0.13.7` & `0.15.2`) were verified separately with pinned Typst binaries.
- **Unseen live blind contest A/B pairings from raw attachments**: Paired blind trials comparing a full QIMEN-mounted agent against an unassisted host agent from raw, unformatted contest attachments have not yet been executed in this release cycle.
- **Autonomous end-to-end solving without author confirmation**: Scientific assumptions, model trade-offs, and contest-specific judgment calls still require explicit author review; QIMEN does not guarantee competition awards or peer-review acceptance.
- **Commercial AIGC detector certification**: `qimen paper deai` (`src/cumcm_lab/paper_strategy/deai_audit.py`) provides a deterministic lexical, structural, and sentence-length rhythm (`burstiness_cv`) indicator plus hard scientific preservation locks only; it never fabricates external commercial AIGC detector percentages or claims to bypass third-party screening tools.
- **Private holdout worktrees (`work/`)**: Excluded from public source and release packages; corresponding tests skip cleanly with `PRIVATE_FIXTURE_NOT_INSTALLED`.
- **Hosted GitHub Actions / non-Windows OS runs**: Dual-OS GitHub Actions CI (`.github/workflows/ci.yml`: `ubuntu-latest` Python `3.10`/`3.11`/`3.13` + `windows-latest` Python `3.11`/`3.13`, including standalone wheel isolation and portable release candidate builds) is live and passing on `main`; optional external host toolchains (MiKTeX `xelatex`/`pdflatex`/`bibtex`, Git Perl, MATLAB) remain locally verified on Windows CPython `3.13`.

## Available Paper, Modeling & Visualization CLI Capabilities (1.0.0)

- `qimen paper check --tex <paper.tex> [--pdf <paper.pdf>] [--contest <name>] [--strict]`, `qimen paper lint --file <paper.tex> [--strict]`, and unified `qimen paper qa --tex <paper.tex> [--pdf <paper.pdf>] [--contest <name>] [--max-pages N] [--max-body-pages N] [--skip-visual] [--html [PATH]] [--strict]`: One-shot 3-stage QA gate combining LaTeX/template/citation checks (`paper_check`), scientific language linting (`language_lint`), and PDF page/body-limit/layout auditing (`paper_visual_audit`), with optional single-file HTML dashboard export.
- `qimen report --project <dir> [--run] [--out <html_path>] [--pdf <paper.pdf>] [--strict] [--json]`: Zero-CDN single-file offline interactive HTML audit dashboard uniting PDF page previews with live SVG margin-intrusion / clipped-edge overlays, font embedding tables, searchable SHA-256 sidecar manifest ledger, figure audit findings, and delivery pack readiness.
- `qimen paper deai <FILE> [--profile competition|thesis] [--verify-against <ORIGINAL>] [--language auto|zh|en|mixed] [--max-risk N] [--emit-brief <MD>] [--output <JSON>] [--strict]`: Deterministic bilingual (EN/ZH) academic naturalness & anti-AI-ese style audit (`deai_audit.py` + `_deai_docx_and_anchors.py`) across `.tex`/`.md`/`.docx` (skipping hidden/deleted Word runs and scanning long table prose) flagging bureaucratic enumeration, prepositional parallels, macro hooks/puffery, AI cliches, translationese, dense semicolons, uniform sentence-length cadence (`burstiness_cv`), and overclaims (`language_lint`), emitting paragraph-level `LOCKED` surgical briefs paired with 5 post-rewrite hard scientific preservation locks (`numbers`, `formulas`, `citations` including author-year, `crossrefs`, `claims`). Transparent style indicator only — never fabricates commercial AIGC percentages or claims to bypass external detectors.
- `qimen manifest collect --project <dir> [--tables-dir ...] [--figures-dir ...] [--scripts-dir ...] [--output ...] [--verify] [--json]`: Custom-script sidecar manifest collector and SHA-256 freeze drift verifier writing schema-valid `sidecar_artifacts` into `outputs/results-manifest.json`.
- `qimen figure audit <dir> [--min-dpi 300] [--english-only] [--no-grayscale] [--output <json>] [--strict]`: Deterministic QA for custom Matplotlib/PNG/JPG/WEBP/PDF/SVG figures verifying DPI >= 300, blank/flat risk, BT.601 grayscale readability, and zero CJK residue.
- `qimen delivery pack --project <dir> --contest <apmcm|cumcm|mcm-icm|mathorcup> --problem-code <P> --team-number <Team> [--paper-pdf ...] [--paper-tex ...] [--ai-pdf ...] [--control-sheet ...] [--output-dir ...] [--emit-ai-tex <path>] [--strict]`: Official contest packaging with clean support ZIP filtering, PDF freshness anti-drift check, standalone anonymous AI declaration template generation, and auto-refreshed `DELIVERY_MANIFEST.md` / `delivery-manifest.json`.
- `qimen timeline <project> [--session auto] [--watch [sec]] [--text] [--open]` & `qimen trace <project> --skill <name> ...`: Real-time 8-stage timeline & per-question (`Q1..Qn`) checkpoint dashboard (`timeline.html`, zero JS/CDN), recognizing `outputs/tables/*.csv` and `outputs/*.csv` sidecar outputs.
- `qimen paper model-strategy`, `init-pack`, `summary-table`, `residual-diagnosis`, `realize-sections`, `build`: Full source-bound competition paper generation supporting Chinese CUMCM/MathorCup and English APMCM/MCM, including framed `Policy Memo` across XeLaTeX PDF and DOCX.
- `qimen paper visual-audit <pdf> --out <dir> [--grid 2x2] [--max-pages N] [--max-body-pages N] [--min-margin-mm 12] [--require-embedded-fonts] [--workers N] [--html [PATH]] [--strict]` (also accepts `--pdf` / `--output-dir`): Page-by-page PDF rendering, text-layer markup/ref debris checks, font-embedding & Standard-14 audits, margin-intrusion checks, blocking total/body page-limit enforcement, labeled contact sheets, and optional single-file HTML report.
- `qimen paper export-typst <paper.md> --out <dir> [--contest cumcm|huaweibei|huashubei|mathorcup|mcm-icm|apmcm] [--engine typst|latex] [--compile | --no-compile]` (also accepts `--markdown` / `--output-dir`): Clean-room modular Typst typesetting backend with 6 contest templates (including 2026 APMCM Page 2 `#outline(...)`) and honest missing-binary fallback.
- `qimen paper to-conference <paper.md> --out <dir> [--manifest results-manifest.json] [--figures-dir <dir>] [--compile]` / `qimen conference convert ...` / `qimen conference audit ...` / `conference ...` (also accepts `--source` / `--output` / `--results` / `--dir`): Standalone competition-to-IEEE English conference paper scaffold with GB/T-aware `references.bib`, `figure*`/`flafter` layout, and figure/result reconciliation (see [CONFERENCE_EXPORT.md](CONFERENCE_EXPORT.md)).
- 25 publication-grade Matplotlib figure templates (including 6 composite multi-panel templates) with BT.601 colormap + pairwise line-series grayscale readability QA (`grayscale_preview=True`) and deterministic `figure.autolayout=False`.
- Cross-platform `pip install -e ".[modeling]"` & standalone wheel (`setup.py` + `MANIFEST.in` packaging runtime schemas & templates), macOS/Linux turnkey script (`install.sh`), plus Windows turnkey installer (`install.ps1 -FullStack`) wiring local `latex_bin` & `perl_bin` into `runtime-local.json` and `qimen-local.cmd` / `thesis-local.cmd`.

## Historical Problem Metadata

`knowledge/cumcm-history/problems/**/problem-metadata.json` (`129` files) is materialized from the packaged `problems.jsonl` and year CSV tables. Official PDFs and private attachments are not bundled. Absence of that directory is `HISTORY_DATASET_NOT_INSTALLED`.
