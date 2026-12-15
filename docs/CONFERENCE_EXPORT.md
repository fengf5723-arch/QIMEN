# Competition Paper to IEEE English Conference Paper (`cumcm_lab.conference`)

`cumcm_lab.conference` restructures a verified QIMEN competition project or standalone Markdown manuscript into an evidence-grounded, two-column IEEE `IEEEtran` LaTeX package in an isolated external directory.

## Design Principles

1. **Strict External Output**: Writes exclusively to a fresh directory outside the QIMEN source repository. Existing non-empty directories are rejected unless `--overwrite` is explicitly passed (which updates deterministic figure filenames in place and removes stale leftovers).
2. **Manifest Evidence Grounding**:
   - Quantitative claims and comparative metrics (`AUC 0.92 vs 0.84`, `RMSE of 4.12`, improvement percentages) are cross-checked against both proposed and baseline records in `outputs/results-manifest.json`; unmatched numbers are flagged as `UNVERIFIED` (`manuscript_only_unreproduced`) in the conversion audit ledger.
   - Companion `<stem>.manifest.json` figure sidecars are cross-verified against `results-manifest.json`, emitting `FIGURE_MANIFEST_MISMATCH` and marking `all_claims_verified = false` on conflict.
   - `data_nature` defaults strictly to `"unverified"` unless explicitly declared in project metadata.
3. **Zero Fabrication**: Author names, affiliations, emails, grant numbers, missing English keywords (`[KEYWORDS_TODO]`), references, DOIs, and peer-review / EI indexing claims are never invented.
4. **IEEE Two-Column Typesetting & Cleanup**:
   - Strips contest-only boilerplate ("Problem Restatement", raw code appendices, contest slogans, `Policy Memo` `To:/From:/Date:/Subject:` headers) into standard IEEE sections (`Abstract`, `Index Terms`, `I. Introduction` – `VI. Conclusion`, `References`).
   - Uses `\documentclass[conference]{IEEEtran}` with `\usepackage{flafter}` and `[htbp]` / `[tbp]` float placement (`figure*` for wide multi-panel figures) so Page 1 stays in strict `Title -> Abstract -> Index Terms -> Section I` order.
   - Syncs `<output_dir>/references.bib` 1-to-1 with citation keys in `main.tex` alongside an inline `thebibliography` block so standalone LaTeX builds compile cleanly without `[?]` placeholders.

## CLI Usage (QIMEN 2.0.0)

Invoke via `qimen conference` (or standalone `conference` / `qimen paper to-conference`):

```bash
# 1) Convert a QIMEN project directory
qimen conference convert --source <project_dir> --output <external_ieee_dir> [--compile] [--json]

# 2) Convert a standalone Markdown paper with explicit manifest & figures
qimen conference convert --source <paper.md> --out <external_ieee_dir> --manifest <results-manifest.json> --figures-dir <figures_dir> [--title "<Title>"]

# 3) Re-audit an exported IEEE conference directory after manual edits
qimen conference audit --dir <external_ieee_dir> --json
```

Equivalent shortcut from `qimen paper`:

```bash
qimen paper to-conference --source <project_dir_or_md> --out <external_ieee_dir>
```

## Output Artifacts

| File | Purpose |
| --- | --- |
| `main.tex` | Clean-room two-column `IEEEtran` manuscript (`amsmath`, `amssymb`, `booktabs`, `graphicx`, `flafter`, `cite`, `hyperref`) |
| `references.bib` | BibTeX database synced 1-to-1 with `main.tex` citation keys (or honest placeholder comment when no references exist) |
| `figures/*` | Copied figures with deterministic LaTeX-safe names, recorded SHA-256 digests, and single/double-column width metadata |
| `conversion-audit.json` & `.md` | Machine- and human-readable audit ledger (`section_map`, `claim_evidence`, `figure_ledger`, `warnings`, `all_claims_verified`, `language_audit`, `submission_todos`, `compilation`) |
| `main.pdf` / `main.log` | Produced when `--compile` is passed and a local LaTeX compiler (`latexmk`, `pdflatex`, or `xelatex`) is available |

## Honest Scope Notice

Converting a competition manuscript into an IEEE `IEEEtran` package does **not** automatically translate Chinese prose into academic English, fabricate missing citations or keywords, or guarantee conference acceptance / EI indexing. Complete every item in `submission_todos`, verify zero CJK residue (`cjk_count == 0`), resolve any unverified claim warnings, and check target venue page limits before submission.
