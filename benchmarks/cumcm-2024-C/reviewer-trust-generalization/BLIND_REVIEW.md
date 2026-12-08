# C038 OLD / CONTROL / NEW Blind Review

## Protocol

- The three abstracts were frozen before review; the current `cumcm-reviewer-trust` Skill had not been changed.
- Anonymous mapping, disclosed only after both reviews: `A = OLD`, `B = CONTROL`, `C = NEW`.
- Reviewer 1 read `A → B → C`; Reviewer 2 read the strict reverse order `C → B → A`.
- Each reviewer first performed a hidden-text 30-second recall, then reread the texts against `REVIEW_RUBRIC.md`.
- Reviewers had no access to the mapping, Claim Map, Skill, or benchmark verdict. Scores were optional locating aids, not the decision rule.

## Reviewer 1

### 30-second recall

- **A:** recalled DEGA, CVaR, Spearman, heatmaps, robust optimization, and the profit figures, but could not quickly state the decision variables, the CVaR loss, or the boundary between model and solver. The remembered object was an algorithm-and-results list rather than a multi-period planting model.
- **B:** recalled the three-step progression and all four cumulative-profit figures, as well as rotation, legumes, land types, and dispersion constraints. The decision variables and CVaR tail semantics were still unavailable, and Spearman wording could be read as confirming actual substitution/complementarity.
- **C:** recalled planting area and binary planting decisions indexed by year, plot, season, and crop; the seven-year net-profit objective; representative agronomic constraints; `deterministic → 1000-scenario tail-risk → empirical-correlation` progression; all main profits; and that DEGA is a search tool without a global-optimality certificate. The most memorable object was the common multi-period decision model.

### Dimension findings

| Dimension | A | B | C | Main reason |
|---|---:|---:|---:|---|
| Model Identity | 2 | 3 | 5 | Only C states the mathematical decision object before the method names. |
| Variables / objective / constraints | 3 | 3 | 5 | C joins the variables, net-profit objective, and constraints into one model identity. |
| Question-wise Completeness | 4 | 4 | 5 | All cover three questions; C keeps each extension beside its answer. |
| Progression | 3 | 4 | 5 | C makes the true structural progression explicit rather than leaving it for the reader to infer. |
| Solver vs Optimality | 1 | 2 | 5 | C alone states that convergence is not a global-optimality certificate. |
| CVaR / uncertainty semantics | 2 | 3 | 5 | C identifies the scenario count, loss, composite objective, 95% level, and worst-5% tail. |
| Spearman calibration | 1 | 2 | 4 | C uses “candidate” and “empirical,” while A/B more readily turn association into a real relation. |
| Answer beside evidence | 4 | 4 | 5 | C keeps each number next to its comparison and scope. |
| Robustness language | 1 | 3 | 4 | C describes the actual comparisons and limits stability to the tested perturbations. |
| Algorithm soup control | 1 | 3 | 5 | C retains necessary method identity without making methods the narrative spine. |

Reviewer 1's preference was **C > B > A** and the lead of C over B was judged clear and stable. B was considered a competent ordinary polish, but it did not resolve the decision-variable, optimality, CVaR, correlation, and robustness questions.

### Claim-strength findings

- A materially overclaims with “best/optimal,” “all uncertainty scenarios,” Spearman-based “confirmed” substitution/complementarity, unsupported “significant,” and broad robustness/anti-risk language.
- B removes much clutter but still leaves heuristic optimality implicit, makes Spearman carry strong mechanism meaning, and retains a broad anti-risk conclusion.
- C has no material high-risk overclaim. Both “candidate” and “empirical correlation” are visible. A residual reading risk remains in the phrase “substitute/complement area relation,” but the reviewer treated it as a possible refinement, not a failure.
- C introduces no material underclaim. Omitting DEGA encoding details and the risk-weight value is appropriate at abstract level.

## Reviewer 2

### 30-second recall

- **C (read first):** recalled the full model–variable–objective–constraint loop, the three-question progression, all main profit figures, the 1000 scenarios and 95% CVaR, the empirical correlation extension, and the absence of a global-optimality certificate.
- **B:** recalled the target, constraints, three method stages, and profit results, but had to infer the decision variables and could not state the CVaR loss, tail, scenario count, or the evidence boundary for Spearman and robustness.
- **A:** recalled the method names, “optimal/best,” “all scenarios,” “confirmed substitution/complementarity,” and strong robustness claims more readily than the mathematical decision structure or supporting boundaries.

### Dimension findings

| Dimension | A | B | C | Main reason |
|---|---:|---:|---:|---|
| Model Identity | 2 | 3 | 5 | C begins with the multi-year, multi-plot, multi-crop decision model. |
| Variables / objective / constraints | 3 | 4 | 5 | B states the objective and constraints; C also defines both variable types directly. |
| Question-wise Completeness | 4 | 4 | 5 | C gives every question a visible extension and answer. |
| Progression | 2 | 4 | 5 | A reads as three method/plot sequences; C reads as one model extended twice. |
| Solver vs Optimality | 1 | 3 | 5 | C explicitly separates heuristic search from proof. |
| CVaR / uncertainty semantics | 1 | 3 | 5 | C makes the tail-loss construction observable. |
| Spearman calibration | 1 | 2 | 4 | C presents the relations as empirical candidates rather than causal truth. |
| Answer beside evidence | 4 | 4 | 5 | C keeps results and comparison bases adjacent. |
| Robustness language | 2 | 3 | 4 | C ties stability to the worst-case comparison and four one-factor adjustments. |
| Algorithm soup control | 2 | 4 | 5 | C makes model structure, not terminology, the recall anchor. |

Reviewer 2 also preferred **C > B > A** and judged C's advantage over B clear and stable. The reverse reading order did not change the result.

### Claim-strength findings

- A's strongest failures were heuristic “optimality,” universal uncertainty applicability, causal-sounding Spearman language, unsupported “significant” wording, and broad robustness claims.
- B is concise and readable but still relies on the reader to supply the solver/certificate distinction and the meaning of CVaR and correlation.
- C has no material overclaim. The same small residual ambiguity around the phrase “substitute/complement area relation” was noted, while its “candidate/empirical” wording was recognized as an effective boundary.
- C's omission of a numeric no-correlation comparator in Q3 was considered a minor lost comparison opportunity, not a material underclaim.

## Joint blind-review result

- Both reviewers: **C > B > A**.
- Both reviewers: C has a clear, multi-dimensional advantage over B, not merely smoother prose.
- Both reviewers: C moves 30-second recall from algorithms and adjectives to model, variables, objective, constraints, progression, results, and evidence limits.
- Neither reviewer found a material new overclaim or a Question-wise Completeness failure in C.
- The first-round stopping condition is met. No Skill repair and no second reviewer round are warranted.
