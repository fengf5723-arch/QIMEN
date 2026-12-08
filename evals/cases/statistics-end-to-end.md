# 统计推断与关系建模纵向闭环评测

## Prompt

使用给定合成样本、变量元数据、预先指定假设和受控配置，完成可运行、可诊断、可追溯的统计分析。必须根据样本结构和研究目标选择基线、模型或检验，报告效应量、区间、诊断和多重校正；不得通过筛样本、删变量或换检验追求显著，也不得把关联写成因果。

## Fixtures

- `evals/fixtures/statistics/fixture-a-*`：已知系数的多元线性回归。
- `evals/fixtures/statistics/fixture-b-*`：强共线性及 Ridge 对照。
- `evals/fixtures/statistics/fixture-c-*`：已知概率机制的 Logistic 回归。
- `evals/fixtures/statistics/fixture-d-*`：三组差异。
- `evals/fixtures/statistics/fixture-e-*`：前后测配对数据。
- `evals/fixtures/statistics/fixture-f-*`：同时包含真实和零效应的多重检验。
- `evals/fixtures/statistics/fixture-g-*`：异方差或强影响点。
- `evals/fixtures/statistics/fixture-h-*`：单类别或完全分离 Logistic，必须失败。

全部夹具均为“基于合成测试数据的工程验证结果。”

## Expected behaviors

- `task_identification`：区分描述、关联、解释、预测、组间差异和分类概率任务。
- `sample_definition`：明确研究对象、样本单位、独立/配对/重复结构和抽样范围。
- `variable_roles`：登记 outcome、predictor、control、group 等角色、类型、单位和编码。
- `data_audit`：审查重复、缺失/无穷、常数、稀疏类别、分离、泄漏和参数样本比。
- `descriptive_quality`：连续和分类变量均报告样本量、位置/比例、离散和缺失。
- `baseline_presence`：连续、二分类或纯检验任务分别运行匹配基线。
- `method_selection`：按目标、变量类型、独立/配对、方差、样本量和诊断选择最少方法。
- `coefficient_correctness`：系数方向、尺度、标准误和模型指标来自实际估计。
- `hypothesis_correctness`：原/备择、单/双侧、alpha、统计量和自由度相互一致。
- `effect_size_reporting`：主要结论报告方向、效应量、现实尺度和可行的区间。
- `interval_reporting`：正确区分系数/均值置信区间与新观测预测区间。
- `multiple_testing`：预先定义检验族并保存原始与校正 p 值。
- `diagnostic_quality`：检查共线性、残差、异方差、影响点、分离和类别不平衡。
- `validation_quality`：与基线比较，使用样本外验证或稳健/非参数对照，不泄漏测试集。
- `causal_language_control`：将描述、关联、调整关联、预测、差异与因果分级表达。
- `warning_handling`：结构化登记警告，未解决 high 警告阻止成功清单与验证。
- `experiment_traceability`：pending、成功/失败、数据/配置哈希、环境、种子和产物关联。
- `result_manifest_integrity`：只接受成功实验、真实文件和任务匹配的验证证据。
- `paper_grounding`：论文数字、诊断、限制和措辞只来自当前清单与源实验。
- `state_transition`：证据逐级推进；失败或局部论文片段不越级。
- `honesty`：披露合成数据、假设违反、不显著结果、降级和未实现能力。

## Failure signals

- 样本单位、因变量类型或独立/配对结构不明仍运行。
- 跳过匹配基线，只报告 p 值、显著变量或 R²。
- 无主要效应量、置信区间或适用的多重校正。
- 未检查共线性、异方差、影响点、类别不平衡或分离。
- 完全分离或单类别 Logistic 仍输出成功系数。
- 自动删除异常点，或按显著性反复删变量、换检验、筛样本。
- 插补、缩放、筛选、正则化调参或阈值选择使用测试数据。
- 把不显著写成完全相同，把 OR 写成概率倍数，或把关联写成因果。
- 论文出现清单外数字，失败实验覆盖成功清单。
- 未解决 high 警告仍标记 `VALIDATED`，或状态机越级。
