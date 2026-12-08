# Competition Paper to IEEE English Conference Paper (`cumcm_lab.conference`)

`cumcm_lab.conference` is a parallel export subsystem (mirroring the isolation pattern of `cumcm_lab.thesis`) that restructures a QIMEN competition project or standalone Markdown paper into an evidence-grounded IEEE conference LaTeX package.

## Design Principles

1. **Strict Separation**: Writes exclusively to a fresh external output directory outside the QIMEN repository root. Existing non-empty directories are never overwritten unless `--overwrite` is explicitly passed. Re-running with `--overwrite` updates figure files in place under deterministic target filenames and cleans stale leftover files from `figures/`.
2. **Evidence Grounding & Cross-Verification**:
   - Metrics backed by `outputs/results-manifest.json` (both proposed model metrics and baseline metrics) and optional `outputs/claim-ledger.json` retain traceable source paths (`results-manifest.json#...`) and evidence tiers (`TIER_1_HEADLINE`, `TIER_2_BOUNDED_BODY`).
   - Prose metrics—including natural comparative expressions (`AUC 0.92 vs 0.84`, `improved from 0.84 to 0.92`, `RMSE of 4.12`)—are checked against both proposed and baseline values in `results-manifest.json`; unmatched claims are flagged as `manuscript_only_unreproduced` (`UNVERIFIED`, `downgraded`).
   - Copied figures with a companion `<stem>.manifest.json` (containing `metrics` or `provenance`) are cross-checked against `results-manifest.json`. Conflicting numbers emit an explicit `FIGURE_MANIFEST_MISMATCH` warning and mark `all_claims_verified = false`.
   - `data_nature` defaults strictly to `"unverified"` unless explicitly declared in the source manifest or project metadata.
3. **Zero Fabrication**: Author names, institutional affiliations, email addresses, funding grants, keywords, references, DOIs, and conference acceptance / EI indexing claims are never fabricated. Missing or non-English keywords emit `[KEYWORDS_TODO]` (with an audit warning and submission TODO) instead of generic filler words.
4. **IEEE Two-Column Typesetting & Cleanup**:
   - Strips competition-only boilerplate ("Problem Restatement" / "问题重述", raw code appendices, contest slogans, internal workflow tags) and maps technical content into standard IEEE sections (`Abstract`, `Index Terms`, `I. Introduction` through `VI. Conclusion`, `References`).
   - Uses `\usepackage{flafter}` and `[htbp]` / `[tbp]` placement (never `[!t]` above Abstract), keeping Page 1 in strict `Title -> Abstract -> Index Terms -> Section I` order. Wide or composite multi-panel figures automatically use `\begin{figure*}[tbp]` (`width=0.92\textwidth`).
   - Normalizes `Policy Memo` / `Management Recommendations` sections by stripping `To:` / `From:` / `Date:` / `Subject:` headers into clean conclusion prose or `itemize` lists.
   - Formats result tables with human-readable column headers (`Task`, `Metric`, `Proposed`, `Baseline`, `Improvement`), readable metric labels (e.g., `ROC-AUC`, `RMSE`, `$R^2$`), and specific academic captions rather than raw internal keys (`Q1`, `EXP-001`, `roc_auc`, `delta_pct`).
   - Supports citation ranges such as `[1-3]` -> `\cite{ref1,ref2,ref3}` and preserves sentence-case transitions (mid-sentence `"for Problem 2"` -> `"in Stage 2"`).
5. **Synced Bibliography (`main.tex` + `references.bib`)**: Always writes a valid BibTeX database `<output_dir>/references.bib` with citation keys matching `main.tex` 1-to-1 (or a valid comment placeholder plus audit warning when no references exist). `main.tex` embeds a matching inline `thebibliography` environment so standalone `pdflatex` compiles with zero `[?]` unresolved citations, while `references.bib` is ready for IEEE BibTeX workflows.

## CLI Usage

Run from the repository root with `PYTHONPATH=src`:

### Convert a QIMEN Competition Project

```powershell
python -m cumcm_lab.conference convert --source <project_dir> --output <conference_dir>
```

Auto-detects:
- `outputs/results-manifest.json`
- `inputs/project-pack.json` or `materials.json`
- `outputs/claim-ledger.json`
- Candidate Markdown manuscript (`paper/candidate.md`, `paper/paper.md`, `outputs/paper.md`, etc.)
- `figures/` assets and companion `<stem>.manifest.json` files

### Convert a Standalone Markdown Paper

```powershell
python -m cumcm_lab.conference convert --source <paper.md> --out <conference_dir> --manifest <results-manifest.json> --figures-dir <figures_dir>
```

Optional flags:
- `--output` / `--out` / `-o`: fresh external output directory (defaults to `<source_parent>/conference_ieee`)
- `--results` / `--manifest`: optional `results-manifest.json` path
- `--figures-dir`: optional figures directory
- `--title "<Title>"`: override paper title
- `--compile`: compile `main.tex` if `latexmk`, `pdflatex`, or `xelatex` is installed (cleanly reports `COMPILE_SKIPPED` or `COMPILER_UNAVAILABLE` otherwise)
- `--overwrite`: allow writing into an existing non-empty output directory (cleans stale figure leftovers)
- `--json`: emit structured JSON summary

### Re-Audit a Generated Conference Package

```powershell
python -m cumcm_lab.conference audit --dir <conference_dir> --json
```

Re-verifies:
- `tex_file_synced`: `main.tex` SHA-256 hash matches `conversion-audit.json` (legacy alias `manifest_in_sync` is retained with an explicit deprecation note)
- `all_claims_verified`: whether every quantitative claim in `claim_evidence` is manifest-backed and zero `FIGURE_MANIFEST_MISMATCH` warnings exist
- `references_bib_present` / `references_bib_synced` and `unresolved_citations`
- CJK character leaks (`cjk_count`, `cjk_snippets`), unresolved template tokens (`{{...}}`), remaining author TODO placeholders, and ungrounded slogans
- Figure link existence and SHA-256 consistency against `conversion-audit.json`

## Output Artifacts

| File | Purpose |
| --- | --- |
| `main.tex` | Clean-room IEEEtran (`\documentclass[conference]{IEEEtran}`) manuscript using standard packages (`amsmath`, `amssymb`, `booktabs`, `graphicx`, `flafter`, `cite`, `hyperref`) with inline `thebibliography` matching `references.bib` |
| `references.bib` | Valid BibTeX database synced 1-to-1 with citation keys in `main.tex` (or honest comment placeholder when no references exist) |
| `figures/*` | Verified figures copied with deterministic LaTeX-safe names, recorded SHA-256 digests, and single/double-column layout metadata |
| `conversion-audit.json` | Machine-readable Evidence & Conversion Audit Ledger (`section_map`, `claim_evidence`, `figure_ledger`, `warnings`, `all_claims_verified`, `language_audit`, `submission_todos`, `compilation`) |
| `conversion-audit.md` | Human-readable review ledger summarizing mappings, evidence tiers, warnings/mismatches, figure checksums, language check, and mandatory submission TODOs |
| `main.pdf` / `main.log` | Generated only when `--compile` is enabled and a LaTeX toolchain is available |

## Honest Scope Notice

Converting a competition draft into an IEEE LaTeX package does **not** translate non-English prose automatically, does **not** fabricate keywords, literature reviews, or citations, and makes **no** claim regarding peer-review acceptance or EI/Scopus indexing. Authors must complete all items in `submission_todos`, resolve any `FIGURE_MANIFEST_MISMATCH` or unverified claim warnings, verify target venue guidelines and page limits, and review every quantitative claim before submission.
