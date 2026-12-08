# HuashuCup 2026 A Reviewer-First Figure Benchmark

This benchmark consumes a private, read-only source archive and produces a new local workspace under ignored `work/`. It never invokes the HuashuCup compute platform, Monte Carlo runners, search, optimization, or model validation.

Tracked files define:

- the exact source allowlist and expected SHA-256 values
- the reviewer-first figure plan and evidence boundaries
- deterministic staging, panel-data extraction, rendering and QA code
- PDF assembly, paper-scale QA and blinded old/new review code

The generated source snapshot, figures, PDF and review packets stay local because active competition artifacts are private and generated binaries are excluded by repository policy.

Run the figure build with a new empty workspace:

```powershell
python benchmarks/huashucup-2026-A/reviewer-first-figures/build_benchmark.py `
  --source-root <private-archive-root> `
  --workspace work/huashu-2026a-reviewer-first-r1
```

Every copied source is verified before and after staging. Any hash mismatch fails before rendering.

The later stages are intentionally separate so that rejected candidates remain immutable:

```powershell
python benchmarks/huashucup-2026-A/reviewer-first-figures/build_benchmark_pdf.py `
  --workspace <frozen-figure-workspace> `
  --output <new-pdf-path> `
  --review-adjudication <completed-adjudication.json>

python benchmarks/huashucup-2026-A/reviewer-first-figures/check_benchmark_pdf.py `
  --pdf <pdf> --rendered-pages <poppler-pages> `
  --visual-review <visual-review.json> --output <new-qa-report.json>
```

`build_blind_review_packet.py` randomizes old/new identities; `adjudicate_blind_review.py` reveals them only after an independent review file exists. `build_backend_comparison.py` and `build_backend_blind_packet.py` perform the same-data Python/MATLAB comparison. Candidate images must be copied byte-for-byte into a backend blind packet; resampling or post-render editing invalidates the comparison.

The frozen r5 outcome, exact artifact hashes, score interpretation, plan deviations, and stop criteria are documented in `docs/research-log/FIGURE-BENCHMARK-HUASHUCUP2026A.md`.
