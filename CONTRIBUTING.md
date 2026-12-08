# Contributing to QIMEN (奇门)

Thank you for your interest in contributing to **QIMEN**! Whether you are fixing a subtle numerical edge case, adding a publication-grade figure template, improving cross-platform LaTeX/Typst support, or tightening documentation, your contributions make reproducible mathematical modeling better for everyone.

By participating in this project, you agree to abide by our [Code of Conduct](CODE_OF_CONDUCT.md). All contributions are submitted under the [Apache License 2.0](LICENSE) (see Section 5 of the license).

---

## 1. QIMEN's 4 Scientific Integrity Baselines

Every feature, solver adapter, skill instruction, and evaluation test in QIMEN must uphold four non-negotiable engineering and scientific baselines:

1. **Complete & Honest Scope**: Every sub-question has an explicit answer backed by artifacts; partial runs clearly state what is covered and what remains unfinished.
2. **Same-Protocol Baseline Discipline**: Complex models must be benchmarked against an interpretable simple baseline under the exact same split, metric, and data protocol—and justify their added complexity.
3. **Zero Number & Figure Drift**: Numbers and charts in papers must trace directly to `outputs/results-manifest.json` and executed experiments. Unrun code is never claimed as run; unverified outputs are never marked verified.
4. **No Exaggerated or Fabricated Claims**: Correlation is never stated as causation; heuristic or time-limited solutions are never claimed as globally optimal; data, citations, expert judgments, and author opinions are never fabricated.

---

## 2. Development Setup (Windows / macOS / Linux)

QIMEN requires **Python 3.10+** (CI tests Python 3.11 and 3.13 across Windows and Ubuntu).

### macOS & Linux

```bash
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[modeling,dev]" pytest
```

### Windows (PowerShell)

```powershell
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -e ".[modeling,dev]" pytest
```

> On Windows with Python 3.13, you can also run `.\install.ps1 -FullStack` for a turnkey `.venv` setup including `.[modeling,solvers,figure-workflow]` and automatic discovery of local XeLaTeX/Perl binaries.

### Optional Extras

- **Optimization solvers** (`ortools`, `PuLP`, `cvxpy`, `highspy`): `pip install -e ".[solvers]"`
- **PDF visual audit & SVG export** (`PyMuPDF`, `cairosvg`): `pip install -e ".[figure-workflow]"`
- **Host typesetting tools** (optional, never installed automatically): TeX Live / MiKTeX (`xelatex`, `pdflatex`, `bibtex`, `latexmk`, `perl`) and `typst`.

---

## 3. Running Tests & Verification Gates

Run checks from the repository root with `PYTHONPATH=src` (or inside the activated editable `.venv`).

### Core Fast Checks (run before every PR)

```bash
python scripts/check_structure.py
python scripts/check_public_release.py
qimen smoke
python scripts/run_evals.py
pytest tests/test_paper_check.py
```

### Targeted & Full Regression Tests

```bash
# Run a specific unittest module
python -m unittest tests/test_v140_cli_qa.py

# Run the full unittest regression suite
python -m unittest discover -s tests

# Run runtime contract gates
python -B scripts/check_contracts.py --output-dir work/contract-checks --summary work/contract-checks/summary.json

# Lint syntax / undefined names with ruff
ruff check src scripts tests
```

> **Note**: Private holdout tests under `work/` are excluded from the public repository and cleanly skip with `PRIVATE_FIXTURE_NOT_INSTALLED`. Never treat skipped optional-tool tests as proof that external binaries (`typst`, `xelatex`, `MATLAB`) passed.

---

## 4. Architecture & Clean-Room Contribution Rules

- **Source of Truth**: Keep scientific algorithms, solvers, auditing logic, and typesetting pipelines inside `src/cumcm_lab/`. Do **not** duplicate computation code into `.agents/skills/` prompt markdown files.
- **Skills (`13` Agent Skills under `.agents/skills/qimen-*`)**: Preserve each skill's valid YAML frontmatter (`name`, `description`), `agents/openai.yaml`, and valid relative links.
- **No Unlicensed or Copyrighted Material**: Never commit official competition PDFs, raw contest datasets, third-party screenshots, personal student papers, or unlicensed external code/images. All test fixtures and showcase assets must be original synthetic data or clearly licensed Apache-2.0 compatible contributions.
- **No Machine-Local Paths or Secrets**: Do not hardcode personal home directories, API keys, `.env` files, or OS-specific absolute paths in code, docs, or tests (`scripts/check_public_release.py` enforces this gate).
- **Deterministic & Reproducible**: Use fixed random seeds in tests and synthetic fixtures, avoid network calls in unit tests, and ensure Windows GBK console safety when printing Unicode output.

---

## 5. Pull Request Guidelines

1. Fork the repository and create a focused branch (`feat/...`, `fix/...`, `docs/...`).
2. Keep PRs scoped to one cohesive change; add or update unit tests covering new behavior or bug fixes.
3. Update `docs/` or skill references when CLI flags, schemas, or contracts change (and verify no broken relative links or count drift).
4. Fill out `.github/PULL_REQUEST_TEMPLATE.md` honestly—report what you actually ran and what was not verified (for example, if you did not test on Windows or without LaTeX).
5. Disclose significant AI-assisted code generation in the PR description and confirm you personally reviewed and tested every line.

---

## 中文快速贡献指南

欢迎参与 **QIMEN（奇门）** 开源协作！提交 Issue 或 PR 前请留意以下核心约定：

1. **守住四条科学底线**：小问闭环、同口径简单基线对照、论文数字与 `outputs/results-manifest.json` 零漂移、绝不夸大或编造数据/文献/最优性结论。
2. **洁净室与隐私红线**：严禁提交带版权的官方赛题 PDF、原始竞赛附件、个人在赛论文、队号隐私、第三方未授权截图或本机绝对路径；所有示例与测试必须使用自建合成数据。
3. **源码边界**：科学算法与确定性校验逻辑统一放在 `src/cumcm_lab/`，不向 `.agents/skills/` 复制代码；改动前请确保通过 `scripts/check_structure.py`、`scripts/check_public_release.py`、`qimen smoke`、`scripts/run_evals.py` 及相关 `unittest` / `pytest` 回归。
4. **诚实汇报**：PR 描述中如实列出已运行与未验证项，如使用 AI 辅助编程请如实说明并亲自复核验证结果。
