# Module ownership

| Module | Owns | Must not own | Public entry |
| --- | --- | --- | --- |
| `io` | atomic JSON, robust CSV/tabular reads, provenance | domain validation | `atomic_write_json`, `read_csv_robust` |
| `schemas` | version dispatch & compatibility boundary | domain defaults, CLI | `assert_supported_version` |
| `workflows` | run context, hashing, Artifact Index v1/v2, gates, errors | domain math or paper claims | `workflows.__init__` exports |
| `experiments` | append-only IDs, warnings, manifest, state | numerical methods | `ExperimentRegistry`, manifest updaters |
| `prediction` | temporal audit, baselines, backtests, forecasts | other domains | `run_prediction_pipeline` |
| `optimization` | formulation, solvers, feasibility, sensitivity | ranking or inference | `run_optimization_pipeline` |
| `evaluation` | direction, normalization, weights, ranking, stability | prediction or stats | `run_evaluation_pipeline` |
| `statistics` | variables, workflows, inference, diagnostics | cross-domain/causal claims | `run_statistics_pipeline`, `statistics.workflows` |
| `reporting` | figures, tables, fragments from registered evidence | fitting or state writes | domain render functions |
| `figures` | FigureIntent, FigureSpec, chart selection, visual QA | fitting or inventing numbers | `plan_figures`, FigureSpec renderer |
| `paper_strategy` | Claim Ledger, number/language/deai lint, drafts, Nature audit | model training | `prepare_paper`, `enhance_paper`, `audit_paper`, `PAPER_AUTHORITY_MATRIX` |
| `research_agent` | research overlay, Model Closure, ValidationPlan, rival state | canonical state/results | `ResearchOrchestrator`, `ModelClosureEngine`, `ValidationPlanner`, `FigureEvidenceEngine` |
| `paper_delivery` | post-freeze staging, hashes, delivery packaging | model edits or new claims | `stage_frozen_delivery.py`, `delivery_pack.py` |
| `cli` | arg parsing, dispatch, stable exit codes | domain math or state logic | `main` |

## Boundary rules (`scripts/check_dependencies.py`)

- `workflows`, `experiments`, `schemas` never import domain packages; domains never import each other.
- `reporting` never mutates state, manifests, or parameters; `paper_strategy` never imports domain pipelines.
- Canonical authorities stay in `state/project-state.yaml`, `outputs/results-manifest.json`, Claim Ledger, and FigureSpec.
