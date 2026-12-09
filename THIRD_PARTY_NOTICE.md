# Third-Party Notices and Asset Provenance

QIMEN (`https://github.com/fengf5723-arch/QIMEN`) is distributed under the **Apache License, Version 2.0** (see [LICENSE](LICENSE) and [NOTICE](NOTICE)).

Prior to the public `v1.0.0` release, all legacy unlicensed third-party demonstration images, reference screenshots, and external plotting/check scripts were permanently removed from the repository, and the typesetting skill (`.agents/skills/qimen-typesetter/`) was rebuilt as a clean-room first-party implementation under Apache-2.0.

## 1. Repository Asset Provenance

| Asset | Origin | License | Redistribution Scope |
| --- | --- | --- | --- |
| `src/cumcm_lab/` core engine (`424` Python modules) | QIMEN Contributors | Apache-2.0 | Included in public source & release packages |
| `.agents/skills/qimen-*` (`13` Agent Skills, including clean-room `qimen-typesetter`) | QIMEN Contributors | Apache-2.0 | Included; legacy third-party reference images and demo scripts removed |
| `docs/assets/showcase/` visual showcase PNGs | QIMEN Contributors (generated synthetically by QIMEN) | Apache-2.0 | Included; 100% original synthetic outputs |
| `schemas/`, `templates/`, `config/`, `references/`, `scripts/`, `tests/` | QIMEN Contributors | Apache-2.0 | Included in public source & release packages |
| `benchmarks/`, `evals/`, `examples/` | QIMEN Contributors | Apache-2.0 | Synthetic fixtures and structural rubrics only; private holdout suites excluded |
| `knowledge/cumcm-history/` | Structured historical metadata index (`problems.jsonl`, year CSVs, and derived `problem-metadata.json` files) | Metadata index: Apache-2.0; underlying contest problem statements remain property of their respective organizers | Metadata & structural taxonomy only; official contest PDFs and raw problem attachments are **not** bundled |

## 2. Python Dependencies (PyPI — Not Vendored)

Python dependencies are declared in [pyproject.toml](pyproject.toml) and installed directly from PyPI by the user's package manager. They are **not** vendored in the QIMEN source tree and remain governed by their respective upstream licenses:

### Core Runtime Dependencies
- **jsonschema** — MIT License
- **PyYAML** — MIT License
- **tomli** (Python `< 3.11`) — MIT License

### Optional Modeling Stack (`pip install -e ".[modeling]"`)
- **NumPy** — BSD-3-Clause License
- **pandas** — BSD-3-Clause License
- **SciPy** — BSD-3-Clause License
- **Matplotlib** — Matplotlib License (PSF-based)
- **SymPy** — BSD-3-Clause License
- **NetworkX** — BSD-3-Clause License
- **openpyxl** — MIT License
- **scikit-learn** — BSD-3-Clause License
- **statsmodels** — BSD-3-Clause License
- **python-docx** — MIT License
- **Pillow** — MIT-CMU License

### Optional Solvers (`pip install -e ".[solvers]"`)
- **OR-Tools** — Apache License 2.0
- **PuLP** — MIT License
- **CVXPY** — Apache License 2.0
- **highspy (HiGHS)** — MIT License

### Optional Visual QA & Host Bridges (`figure-workflow`, `origin`, `dev`)
- **PyMuPDF** (`figure-workflow`) — GNU AGPL-3.0 / commercial license (optional, user-installed only for PDF page rendering and visual audit)
- **CairoSVG** (`figure-workflow`) — GNU LGPL-3.0 (optional, user-installed only for SVG conversion)
- **originpro** (`origin`, Windows only) — Proprietary OriginLab client library (optional)
- **Ruff** (`dev`) — MIT License

> Users redistributing bundled environments that include optional `figure-workflow` packages (`PyMuPDF`, `CairoSVG`) are responsible for complying with their respective copyleft or commercial license terms.

## 3. External Host Tools (Not Bundled)

QIMEN discovers external typesetting and scientific tools on the host system at runtime without bundling or silently installing them. Each host tool remains governed by its own license:

- **TeX distributions** (`XeLaTeX`, `pdfLaTeX`, `BibTeX`, `latexmk` via TeX Live or MiKTeX) — LaTeX Project Public License (LPPL) and component licenses
- **Typst** — Apache License 2.0
- **Perl** (required by `latexmk`, e.g., system Perl, Git Perl, or Strawberry Perl) — Artistic License / GNU GPL
- **LibreOffice** (optional DOCX-to-PDF preview) — Mozilla Public License 2.0 (MPL-2.0)
- **Draw.io (diagrams.net)** (optional architecture diagram export) — Apache License 2.0
- **MATLAB** (optional external numerical backend) — Proprietary MathWorks license
- **OriginPro** (optional external plotting bridge) — Proprietary OriginLab license

## 4. Historical Contest Attribution & Scope

`knowledge/cumcm-history/` contains curated, structured metadata indices (`129` problem metadata records across historical China Undergraduate Mathematical Contest in Modeling years) used solely for structural taxonomy, topic-selection routing, and modeling-family reference. Official competition statements, official datasets, and copyrighted attachments are owned by their respective organizing committees (such as CSIAM / CUMCM, COMAP / MCM-ICM, APMCM, MathorCup, and China Postgraduate Mathematical Contest in Modeling) and are **not** distributed with QIMEN.
