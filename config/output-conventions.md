# 输出约定

## 路径

- 原始数据：`data/raw/`，只读。
- 中间与清洗数据：`data/interim/`、`data/processed/`。
- 代码：`src/`；入口：`run.py`；测试：`tests/`。
- 单次实验产物：`experiments/runs/<experiment_id>/`。
- 论文候选图、表、模型和日志：`outputs/{figures,tables,models,logs}/`。
- 论文数字单一事实来源：`outputs/results-manifest.json`。
- 预测运行详情：`experiments/runs/<experiment_id>/`；当前预测审计：`analysis/data-audit.{json,md}`；自动论文片段：`paper/generated/`。
- 优化审计：`analysis/optimization-audit.{json,md}`；可行性、敏感性和不可行诊断写入 `analysis/`；优化论文片段仍写入 `paper/generated/`。
- 优化论文片段使用 `<Q>-optimization-formulation.md`、`<Q>-optimization-solution.md`、`<Q>-feasibility.md`、`<Q>-sensitivity.md`、`<Q>-limitations.md`；严格评审为 `review/<Q>-optimization-review.md`。
- 评价审计：`analysis/evaluation-audit.{json,md}`；相关表为 `outputs/tables/evaluation-correlation.csv`；指标转换、方法选择和稳定性报告写入 `analysis/`；统一结构化警告登记为 `analysis/warnings.json`，实验/问题作用域快照固定为 `experiments/runs/<experiment_id>/warnings-snapshot.json`，并同时关联实验、结果清单和状态证据。
- 评价论文片段使用 `<Q>-evaluation-indicators.md`、`<Q>-evaluation-preprocessing.md`、`<Q>-evaluation-weights.md`、`<Q>-evaluation-results.md`、`<Q>-evaluation-stability.md`、`<Q>-evaluation-limitations.md`；严格评审为 `review/<Q>-evaluation-review.md`。
- 统计审计：`analysis/statistics-audit.{json,md}`；描述和缺失汇总为 `outputs/tables/descriptive-statistics.csv` 与 `missingness-summary.csv`；方法选择使用 `analysis/<EXP>-<Q>-model-selection.{json,md}`，诊断使用 `analysis/<EXP>-<Q>-diagnostics.json`，验证使用 `analysis/<EXP>-<Q>-statistics-validation.{json,md}`。
- 统计论文片段使用 `<Q>-statistics-data.md`、`<Q>-statistics-descriptive.md`、`<Q>-statistics-method.md`、`<Q>-statistics-results.md`、`<Q>-statistics-diagnostics.md`、`<Q>-statistics-robustness.md`、`<Q>-statistics-limitations.md`；严格评审为 `review/<Q>-statistics-review.md`。

## 命名

- 实验编号使用 `EXP-<问题编号>-<三位序号>`，例如 `EXP-Q2-003`。
- 图表文件以实验编号开头，例如 `EXP-Q2-003-residuals.png`。
- 不使用本机绝对路径；项目内路径相对工作区根目录保存。
- 不覆盖同名历史产物；新运行使用新实验编号。
- 预测核心表以 `<experiment_id>-<问题编号>-` 为前缀，分别使用 `backtest-predictions.csv`、`future-predictions.csv` 和 `model-comparison.csv`；当前可读报告固定为 `analysis/prediction-model-comparison.md` 与 `analysis/prediction-validation.{json,md}`。
- 优化核心表以 `<experiment_id>-<问题编号>-` 为前缀，至少包括 `decision-variables.csv`、`constraint-check.csv`、`baseline-comparison.csv`，执行相应分析时再增加 `sensitivity.csv` 或 `scenarios.csv`。
- 优化通用图以 `<experiment_id>-<问题编号>-` 为前缀，使用
  `decision-variables.png`、`constraint-slacks.png`、`constraint-utilization.png`、
  `objective-summary.png`，存在基线时增加 `baseline-comparison.png`，有敏感性或情景
  结果时分别增加 `sensitivity.png`、`scenario-comparison.png`。结构化问题可增加决策
  矩阵、汇总或高亮网络图；两目标 API 可从实际非支配结果生成 `pareto.png`。不得创建
  没有验证作用的装饰图。
- 评价核心表以 `<experiment_id>-<问题编号>-` 为前缀，至少登记 `raw/transformed/normalized-indicators.csv`、`equal-baseline-ranking/comparison.csv`、候选权重、`scores.csv`、`ranking.csv`、`normalization-comparison.csv`、`method-comparison.csv` 和 `rank-stability.csv`。加权得分使用 `weighted-scores.csv` 与 `indicator-contributions.csv`；熵权使用 `entropy-details.csv` 与 `entropy-weights.csv`；CRITIC 使用 `critic-details.csv` 与 `critic-weights.csv`；AHP 使用 `ahp-weights.csv`；组合权重使用 `combination-alpha-sensitivity.csv`；TOPSIS 使用 `topsis-details.csv` 与 `topsis-ranking.csv`；模糊评价使用 `fuzzy-relation.csv` 与 `fuzzy-result.csv`；PCA 使用 `pca-details.csv` 与 `pca-ranking.csv`。方法专属表只在实际执行对应方法时登记。
- 评价分析报告按需使用 `analysis/<EXP>-<Q>-ahp-consistency.md`、`analysis/<EXP>-<Q>-method-selection.md` 与 `analysis/<EXP>-<Q>-stability-report.md`。
- 评价图按实际方法选择 `raw-indicators-heatmap.png`、`normalized-indicators-heatmap.png`、`weights.png`、`scores.png`、`topsis-closeness.png`、`method-comparison.png`、`rank-stability.png` 和 `weight-perturbation.png`；PCA 或模糊评价专属图只在对应方法实际运行时生成。不得创建没有验证作用的装饰图。
- 统计核心表以 `<EXP>-<Q>-` 为前缀，固定登记非空的 `coefficients.csv`、`diagnostics.csv`、`model-comparison.csv`、`hypothesis-results.csv` 与 `effect-sizes.csv`，按实际任务增加 `correlations.csv`、`vif.csv`、`regularization-path.csv`、`validation-predictions.csv` 或 `bootstrap.csv`；多重校正列写入 `hypothesis-results.csv`，Logistic 混淆矩阵与校准数据写入诊断 JSON 并可生成同名图。未执行的方法不得创建占位表。
- 统计分析证据按需使用 `analysis/<EXP>-<Q>-model-selection.{json,md}`、`analysis/<EXP>-<Q>-diagnostics.json` 与 `analysis/<EXP>-<Q>-statistics-validation.{json,md}`；可变的当前审计和报告另复制到对应 `experiments/runs/<EXP>/evidence/`。
- 统计图按实际任务选择变量分布、分组箱线、相关热力、散点/拟合、残差—拟合、Q-Q、杠杆/Cook、系数区间、正则化路径、ROC、校准、混淆矩阵、组均值区间、Bootstrap 分布和模型比较；文件均以 `<EXP>-<Q>-` 开头，不用图形掩盖不良拟合。

## 结果状态

只把真实成功运行的结果登记为 `succeeded`；论文选择可另标 `selected_for_paper=true`。结果清单状态只用 `unverified` 或 `validated`。未生成的文件不得先登记，未核验结论不得标为 validated。优化解只有在独立可行性检查通过后才能写入当前清单；不可行运行只保留实验和诊断，不覆盖既有成功结果。评价结果只有在权重、等权基线、方法对比、排名稳定性和警告门槛通过后才能标记为 `validated`。统计结果还要求基线、效应量、区间、诊断、共线性、验证或稳健对照和适用的多重校正；失败或未解决 `high` 警告不得覆盖成功清单。

## 结构化警告

统一登记遵循 `schemas/warning.schema.json`，至少保留实验/问题、阶段、类别、代码、消息、`information|warning|high`、源文件/函数、创建时间、解决状态和解决说明。同一语义警告可以去重计数，但不得丢失首次/最近出现和解决历史。成功清单必须引用与源实验、问题完全匹配的运行快照；任何未解决 `high` 警告阻止状态推进和 validated 清单更新；最终报告逐条列出内容、影响与处理。

## 论文引用

优先使用显式占位符 `{{result:Q1.metrics.mae}}`，由工具或人工从结果清单解析。图和表必须同时登记生成脚本、数据来源与实验编号。手工转录时复核数值并记录变更。

优化论文必须从清单读取目标值、求解器、统一状态、界、gap、关键决策、约束验证、基线与敏感性结果。`feasible`、`time_limit` 或启发式结果不得渲染为“全局最优”；不存在的对偶值、影子价格或 IIS 不得填充。

评价论文必须从清单读取指标、权重、得分、排名、等权对照、等级相关、Top-K 和警告。不得把熵权/CRITIC写成现实重要性、把 AHP 写成客观事实、把当前样本第一名写成绝对最佳，或隐瞒不稳定排名。

统计论文必须从清单读取样本、变量、基线、系数/检验、效应量、区间、原始/校正 p 值、诊断、验证和警告。不得选择性报告显著结果，把 p 值写成原假设为真或结论正确的概率，把不显著写成完全无差异，把 OR 写成概率倍数，或把关联写成因果。
