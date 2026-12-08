# Third-Party Notices and Asset Provenance

QIMEN (`https://github.com/fengf5723-arch/QIMEN`) is distributed under the **Apache License, Version 2.0** (see `LICENSE` and `NOTICE`).

All legacy unlicensed third-party demonstration images, reference screenshots, and external plotting/check scripts were permanently removed prior to the public `v1.4.0` release. The `.agents/skills/qimen-typesetter/` skill and its templates, runtime discovery helpers, and delivery gate are clean-room first-party code licensed under Apache-2.0.

## Asset Scope

- **Core engine, skills, templates, schemas, and showcase figures** (`src/cumcm_lab/`, `.agents/skills/`, `docs/assets/showcase/`, `schemas/`, `templates/`, `scripts/`, `tests/`): First-party QIMEN code and synthetic assets licensed under Apache-2.0.
- **Historical contest metadata** (`knowledge/cumcm-history/`): Structured taxonomy and metadata index records only (`problems.jsonl`, year CSVs, and derived `problem-metadata.json`). Official contest PDFs and third-party raw attachments are not bundled and remain the property of their respective competition organizers.
- **Benchmarks, evals, and examples** (`benchmarks/`, `evals/`, `examples/`): Synthetic verification fixtures and rubrics under Apache-2.0. Private holdout worktrees are excluded from public distributions.

## Python Dependencies (Not Vendored)

All required and optional Python packages declared in `pyproject.toml` are installed separately from PyPI under their respective licenses (primarily MIT, BSD-3-Clause, Apache-2.0, and PSF-based licenses; optional `figure-workflow` extras include `PyMuPDF` under AGPL-3.0/commercial and `CairoSVG` under LGPL-3.0, installed only when explicitly requested by the user).

## External Host Toolchains (Not Bundled)

External host applications discovered at runtime — including TeX distributions (`XeLaTeX`, `pdfLaTeX`, `BibTeX`, `latexmk` via TeX Live or MiKTeX), `Typst`, `Perl`, `LibreOffice`, `Draw.io`, `MATLAB`, and `OriginPro` — are not bundled with QIMEN and remain governed by their own license terms.
