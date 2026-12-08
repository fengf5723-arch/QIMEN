# QIMEN · 奇门

Human-guided mathematical modeling: analysis, reasoning, experiments, validation,
figures, evidence-grounded papers, review and delivery.

Version: **1.0.1 local patch release**. **Public release blocked** pending the checks and
decisions in [release status](docs/RELEASE_STATUS.md). No performance or paper-quality
improvement over the predecessor is claimed.

## Windows quick start

1. Download and extract the QIMEN source ZIP into a writable directory.
2. Double-click `install.cmd`. It creates a local `.venv` and installs QIMEN and modeling
   dependencies. The Windows installer uses Python 3.13 and the checked dependency constraints;
   if unavailable, it attempts a per-user Python 3.13 installation through Windows Package Manager. Internet access is required.
3. Double-click `start.cmd` for a terminal with `qimen` available, or run:

```powershell
.\qimen.cmd --help
.\qimen.cmd doctor
.\qimen.cmd smoke
.\qimen.cmd doctor --strict
```

The standard installation does not modify the global Python environment or require
activation scripts. Re-run install.cmd to repair dependency installation. After moving
an installed folder, recreate its local `.venv`; virtual environments are not relocatable.
If Windows Package Manager is unavailable, install Python 3.13 from python.org and retry.
A pre-existing virtual environment from another Python version must be recreated.

## Other platforms / existing Python

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[modeling]'
.venv/bin/qimen --help
.venv/bin/qimen doctor
.venv/bin/qimen smoke
```

Keep the entire extracted source tree: Skills, schemas, templates and references are
runtime resources. Open its root in your Skill-capable agent and begin with `qimen-router`.
This is a project-level Skill package, not a standalone language model or universal agent installer.
See [AGENTS.md](AGENTS.md) for routing and quality rules.

## Capabilities and tools

All 13 `qimen-*` Skills are included. The scientific CLI retains prediction, optimization,
evaluation, statistics, paper and competition workflows. Existing mathematical and evidence
gates are preserved. Human scientific decisions and approvals are never fabricated.

Python modeling, PNG/SVG/PDF figures and DOCX use the modeling dependencies. Final Chinese
LaTeX publication additionally requires **XeLaTeX, latexmk, Perl and suitable Chinese fonts**.
Install a supported TeX distribution separately; `doctor --strict` fails if the complete
publication toolchain is missing. MATLAB, commercial solvers and external Skills remain optional.
`smoke` tests synthetic computations, validation rejection, figure export and DOCX; it also
compiles a Chinese PDF when the complete TeX toolchain is present. It reports missing TeX explicitly.

## Capability assets and repository hygiene

PURE = REMOVE DEAD DATA, KEEP CAPABILITY ASSETS. Historical indexes, benchmark contracts,
test fixtures, figures and competition experience are retained when used for routing,
modeling, retrieval or quality control.
Some original historical attachments and private replay fixtures were absent from the
supplied archive; their absence must not be represented as successful validation.

`.venv`, caches, private workspaces, local reports and release outputs are ignored and
excluded from release builds. The source ZIP contains no Python runtime or installed dependencies.
The internal `cumcm_lab` namespace and `cumcm-lab` command are compatibility interfaces.
`QIMEN_BUNDLE_ROOT` is preferred; `CUMCM_BUNDLE_ROOT` remains a compatibility fallback.
The term CUMCM still identifies the actual competition domain, not an obsolete brand.

## Validation and release

```sh
python scripts/check_public_release.py
python -m unittest discover -s tests
python scripts/build_release.py --profile public
```

CI runs cross-platform checks and uploads downloadable candidate artifacts; tagged `v*.*.*` pushes build wheel, sdist, and portable ZIP release assets. A candidate build is not proof of regression-free quality.
See [release workflow](release/README.md), [LICENSE](LICENSE), and [third-party notice](THIRD_PARTY_NOTICE.md).
Licensed under **Apache-2.0** (`Copyright 2026 QIMEN Contributors`).
