## Summary

<!-- Briefly explain what this PR changes and why. -->

- **Related Issue**: Closes #<!-- issue number, if applicable -->

## Type of Change

- [ ] Bug fix (non-breaking change fixing a reproducible issue)
- [ ] New feature (non-breaking change adding modeling, visualization, typesetting, or QA capability)
- [ ] Refactoring / performance improvement (no behavior change)
- [ ] Documentation / skill reference update
- [ ] CI / build / packaging update

## Verification Performed

<!-- List only commands you actually ran and observed passing. Note any unverified environments honestly. -->

- [ ] `python scripts/check_structure.py`
- [ ] `python scripts/check_public_release.py`
- [ ] `qimen smoke`
- [ ] `python scripts/run_evals.py`
- [ ] `pytest tests/test_paper_check.py`
- [ ] Targeted `python -m unittest ...` suites (list below):
  - `...`
- [ ] `python -B scripts/check_contracts.py` (if touching skills, schemas, or docs)
- **Not verified in this PR** (e.g., Windows/Ubuntu/XeLaTeX/Typst): `...`

## Scientific Integrity & Clean-Room Checklist

- [ ] Upholds QIMEN's 4 Scientific Integrity Baselines (complete scope, same-protocol baseline, zero number/figure drift, no exaggerated or fabricated claims).
- [ ] Contains **zero** copyrighted contest PDFs, unlicensed third-party images/code, personal papers, credentials, or machine-local user paths.
- [ ] Keeps scientific computation in `src/cumcm_lab/` rather than duplicating code into `.agents/skills/`.
- [ ] Contributed under the **Apache License 2.0**.

## AI-Assisted Development Disclosure

<!-- Briefly note whether AI coding assistants were used and confirm you reviewed and verified the diff. -->

- [ ] No AI coding tools were used, OR AI assistance was used and all generated code/tests/docs have been personally reviewed and verified.
