# C228 Source Notes

## Sources and boundary

- Primary source: the [70-page C228 paper displayed by the National College Student Mathematical Modeling Contest committee](https://dxs.moe.gov.cn/zx/a/hd_sxjm_sxjmlw_2023qgdxssxjmjslwzs_2023ctlw/231104/1865128.shtml).
- The problem statement and [committee commentary](https://dxs.moe.gov.cn/zx/a/hd_sxjm_sxjmstjp_2023sxjmstjp/231207/1869893.shtml) were used only to confirm task structure and reviewer context.
- No LSTM, regression, GBest-PSO, VIKOR, NSGA-II, sensitivity analysis, or new metric was run.

## Q1: sales patterns and associations

- Transactions are aggregated by day/week/month/year and analyzed at category and item levels.
- ACF and time-series decomposition are used to describe yearly, weekly, and intraday sales patterns; the paper also reports long-tailed item sales and highly unequal category/item shares.
- Partial correlation is used for category-level associations, while FP-Growth reports item co-occurrence rules. These are observational associations, not causal relations.

## Q2: price relation, seven-day forecast, and decision model

- A double-log OLS demand model relates the six category sales quantities to category average prices and total sales value. The paper interprets the coefficients as demand/cross-price elasticities; all six own-price coefficients are negative.
- The LSTM is applied separately to daily wholesale cost and sales volume for six vegetable categories. The forecast horizon is 2023-07-01 through 2023-07-07.
- Appendix O shows a 30-observation look-back. It sets `train_size = int(len(scaled_data) * 1)`, uses the entire scaled series for training, and computes R²/MSE/RMSE/MAE from `trainY` versus `trainPredict`.
- Therefore there is no separate validation or test set in the displayed implementation. The seven future values are not compared with subsequently observed outcomes in the paper.
- Reported in-sample R² values:
  - wholesale cost: `0.88, 0.91, 0.73, 0.91, 0.96, 0.62` (range `0.62–0.96`);
  - sales volume: `0.81, 0.75, 0.85, 0.79, 0.85, 0.86` (range `0.75–0.86`).
  Both six-category averages exceed `0.8`; these are fit statistics, not 80% accuracy or independent forecast validation.
- The text says ARIMA, simple regression, and grey prediction performed poorly, but supplies no same-split quantitative comparison. There is no documented fair baseline comparison.
- No forecast interval, confidence interval, scenario band, or explicit propagation of prediction error into the optimization is provided.
- The estimated price relation corrects the LSTM sales base through `ln Q = ln Q_forecast + E_p ln(P/P_forecast)`.
- Q2 decision variables are category markup `w_i` and replenishment `B_i`; price is `P_i=(1+w_i)C_i`. The model maximizes daily sales revenue minus replenishment cost subject to demand not exceeding replenishment, and uses GBest-PSO as the search method.
- Reported searched daily profits for 2023-07-01 through 07-07 are `1810.02, 1802.87, 1745.22, 1758.42, 1790.44, 1794.12, 1799.79` yuan. The paper compares them with its inferred early-July “general situation” of about `1000–1500` yuan; this is a model/historical comparison, not realized future profit.
- No exact bound, exhaustive enumeration, mathematical proof, or global-optimality certificate is provided for GBest-PSO.

## Q3: item selection and multi-objective decision

- From 48 available items, three low-sales items are removed, leaving 45 for prediction; VIKOR uses item sales quantity and sales count to rank demand, removes the bottom five, and leaves 40 candidates.
- Decision variables are binary item-selection `z_j`, markup `w_j`, and replenishment `B_j`.
- Key constraints: select 27–33 items, at least 2.5 kg display quantity for a selected item, and replenishment no greater than predicted sales.
- Objectives: maximize profit `f1=M-T` and maximize the selected-demand proportion `f2`.
- NSGA-II with mixed BG-RI encoding searches a Pareto set; the paper reports a selected solution with `f2=0.9667` and provides the item plan in Appendix D.
- The body prints `f1=16686`, while the plotted Pareto profit axis is approximately `1525–1700`. Because the displayed sources are internally inconsistent, the benchmark does not silently correct or quote a Q3 profit value in NEW.
- NSGA-II is a heuristic Pareto search and does not provide a global-optimality certificate.

## Q4 and robustness

- Q4 recommends collecting market-average and competitor prices, consumer expected price and price sensitivity, and local income/per-capita consumption data.
- The robustness section perturbs only the chili-category wholesale-cost input 20 times and reports outputs `3.16–3.93` yuan with fluctuation within 5%. This supports only local stability under that constructed perturbation, not general forecasting robustness or out-of-sample generalization.
