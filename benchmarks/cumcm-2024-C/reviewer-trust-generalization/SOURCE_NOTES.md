# C038 Source Notes

## Source boundary

- Primary source: the [61-page C038 paper displayed by the National College Student Mathematical Modeling Contest committee](https://dxs.moe.gov.cn/zx/a/hd_sxjm_sxjmlw_2024qgdxssxjmjslwzs_2024ctlw/241104/1977952.shtml).
- Problem statement: the [2024 C problem PDF](https://jichu.greathiit.com/uploadfile/2024/1015/20241015214340315.pdf) was used only to confirm the three tasks and given uncertainty ranges.
- No model, optimization, simulation, sensitivity analysis, or new statistical calculation was run for this benchmark.

## Problem and common model

- Planning horizon: 2024–2030; the setting contains 34 open-field plots (1201 mu), 16 ordinary greenhouses, and 4 smart greenhouses.
- Main decision variables: planting area `x^k_ijt` for crop `k` on plot `i`, season `j`, year `t`, and binary planting indicator `z^k_ijt`.
- Base objective: maximize seven-year sales revenue minus planting cost. Excess production is represented by two Q1 cases: unsold (`alpha=0`) or sold at 50% of the 2023 price (`alpha=0.5`).
- The paper groups its base restrictions into 12 constraints. High-value examples are plot-area capacity, a minimum planted area when a crop is selected, `x-z` linkage, no consecutive replanting, at least one legume in every three-year window, land-type/season crop eligibility, fungi restrictions, planting dispersion, and production covering at least 90% of expected sales.
- Solver: DEGA, a differential-evolution/genetic-algorithm heuristic. The paper presents convergence curves and resulting plans, but no exact-solver bound, exhaustive enumeration, mathematical proof, or other global-optimality certificate.

## Question 1: deterministic optimization

- The same multi-year planting model is solved for the two excess-production cases.
- Seven-year cumulative profit reported for the DEGA solutions:
  - excess sold at 50% price: `21,533,950.7` yuan;
  - excess unsold: `17,925,814.6` yuan.
- The paper reports broadly stable annual profits and uses heatmaps and convergence curves to display the plans and solver trajectory.

## Question 2: uncertainty and CVaR

- Uncertain quantities: expected sales, yield per mu, planting cost, and selling price, following the ranges/trends specified in the problem.
- For each candidate plan, the paper generates 1000 random scenarios.
- Loss is defined as deterministic profit minus profit under uncertainty. At `alpha=95%`, CVaR is the mean loss beyond the VaR threshold in the worst 5% tail.
- CVaR enters the objective as a penalty: maximize expected profit minus `lambda × CVaR`; it is not presented as an independently certified real-world probability guarantee.
- Reported seven-year cumulative profit: `17,098,212.4` yuan, compared in the paper with `17,925,814.6` yuan for Q1's unsold deterministic case.

## Question 3: correlation structure

- The paper first calculates Spearman coefficients from 2024–2030 crop-area series, then interprets negative/positive associations as candidate substitution/complementarity relations.
- Examples in the text include a negative association between soybean and cowpea and a positive association between oyster mushroom and red kidney bean. These are empirical associations used to construct model relations, not causal proof.
- For economic variables, the displayed Spearman coefficients are expected sales–cost `0.56`, cost–selling price `0.54`, and expected sales–selling price `-0.061`.
- The Q2 model is extended with area relations for candidate substitute/complement crops and correlated evolution of expected sales, selling price, and planting cost.
- Reported seven-year cumulative profit: `21,799,420.9` yuan. The paper also identifies wheat and eggplant as the largest crop-level profit contributors in its result comparison.

## Sensitivity and robustness evidence

- The paper compares Q3 with a robust-optimization worst-case setting and reports only a small separation in the annual-profit curves.
- It also displays one-factor parameter adjustments: expected sales `+5%`, yield `+5%`, selling price `+5%`, and planting cost `-5%`; the annual-profit curves remain close in the displayed comparison.
- This supports stability only within the paper's tested perturbations. It is not a general robustness certificate or a guarantee about future conditions.
