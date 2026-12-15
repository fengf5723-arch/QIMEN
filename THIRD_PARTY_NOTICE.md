# Third-Party Notices and Asset Provenance

QIMEN (`https://github.com/fengf5723-arch/QIMEN`) is distributed under the **Apache License, Version 2.0** (see [LICENSE](LICENSE) and [NOTICE](NOTICE)).

All legacy unlicensed third-party demonstration images, reference screenshots, and external plotting/check scripts were permanently removed from the repository, and the typesetting skill (`.agents/skills/qimen-typesetter/`) is a clean-room first-party implementation under Apache-2.0.

## 1. Repository Asset Provenance (`v2.0.0`)

| Asset | Origin | License | Redistribution Scope |
| --- | --- | --- | --- |
| `src/cumcm_lab/` core runtime (`<= 14,500`-line Python engine) | QIMEN Contributors | Apache-2.0 | Included in public source & release packages |
| `.agents/skills/qimen-*` (`13` Agent Skills + clean-room LaTeX & `6` Typst contest templates under `.agents/skills/qimen-typesetter/assets/templates/`) | QIMEN Contributors | Apache-2.0 | Included in public source & wheel packages |
| `docs/assets/showcase/` visual showcase PNGs & GIF | QIMEN Contributors (generated synthetically by QIMEN) | Apache-2.0 | Included; 100% original synthetic outputs |
| `schemas/`, `references/` (`routing-index.yaml` + `4` core reference cards), `scripts/`, `tests/` | QIMEN Contributors | Apache-2.0 | Included in public source & release packages |
| `examples/minimal/` | QIMEN Contributors | Apache-2.0 | Synthetic detached smoke fixture only; zero contest or personal data |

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

### Optional Visual QA & Dev Tooling (`figure-workflow`, `origin`, `dev`)
- **PyMuPDF** (`figure-workflow`) — GNU AGPL-3.0 / commercial license (optional, user-installed only for PDF page rendering and visual audit)
- **CairoSVG** (`figure-workflow`) — GNU LGPL-3.0 (optional, user-installed only for SVG conversion)
- **originpro** (`origin`, Windows only) — Proprietary OriginLab client library (optional)
- **pytest** (`dev`) — MIT License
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

## 4. Contest Attribution & Dynamic Governance Scope

QIMEN distributes **zero** official competition problem PDFs, raw contest datasets, or copyrighted attachments. Built-in contest defaults (`cumcm`, `mcm-icm`, `apmcm`, `mathorcup`, `huaweibei`, `huashubei`) and user-provided `contest-profile.json` overrides encode declarative formatting, page-limit, and filename rules only; contest names, official problem statements, and competition trademarks remain the property of their respective organizing committees.
