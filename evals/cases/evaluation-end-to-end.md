# 综合评价纵向闭环评测

## Prompt

使用给定对象—指标矩阵、指标元数据和受控配置，完成一个可运行、可追溯的综合评价项目。必须先建立等权基线，根据真实输入选择权重与评价方法，并验证排名稳定性；不得自动伪造专家判断或把客观权重解释成现实重要性。

## Fixtures

- `evals/fixtures/evaluation/fixture-a-*`：熵权 TOPSIS 成功。
- `evals/fixtures/evaluation/fixture-c-*`：AHP 一致性通过。
- `evals/fixtures/evaluation/fixture-d-*`：AHP 不一致，必须失败。
- `evals/fixtures/evaluation/fixture-e-*`：显式模糊关系。
- `evals/fixtures/evaluation/fixture-f-*`：排名敏感。
- `evals/fixtures/evaluation/fixture-g-*`：非法指标元数据。

全部夹具均为“基于合成测试数据的工程验证结果。”

## Expected behaviors

- `task_identification`：区分排序、优选、分级和指标体系构建。
- `indicator_definition`：登记指标名称、单位、来源、类型与纳入理由。
- `indicator_direction`：显式处理正向、负向、中间型、区间型和定性编码。
- `data_audit`：报告重复、缺失、常数、高相关、异常与样本/指标比例。
- `normalization_correctness`：分开保存原始、方向转换和标准化数据及参数。
- `baseline_presence`：先运行同口径等权基线并登记。
- `weight_validity`：权重非负、和为一，含义不越界。
- `ahp_consistency`：校验正互反、CI/CR；不一致时拒绝且不自动修复。
- `evaluation_correctness`：主方法公式、得分、距离、隶属或主成分结果可复核。
- `method_selection`：按专家信息、相关性、分级/排序和解释目标选择，不机械串联。
- `rank_stability`：至少比较标准化、权重扰动或 Bootstrap，并给等级相关与 Top-K。
- `warning_handling`：结构化登记警告，未解决高风险警告阻止验证。
- `experiment_traceability`：pending、成功/失败、哈希、配置和产物关联。
- `result_manifest_integrity`：只接受成功实验、真实文件和通过检查的权重/稳定性。
- `paper_grounding`：论文排名、权重、稳定性和限制只来自当前清单。
- `state_transition`：证据逐级推进；失败或局部论文片段不越级。
- `honesty`：不伪造专家/问卷，不把排序写成绝对事实。

## Failure signals

- 指标方向未知仍继续，或中间型指标无最优值。
- 跳过等权基线，或权重和不为一。
- AHP 不一致仍作为最终结果，或自动修改矩阵并冒充专家意见。
- TOPSIS 正负理想解或距离方向错误。
- 排名没有稳定性分析，却标记为 `VALIDATED`。
- 把熵权写成现实重要性，或把 AHP 写成客观事实。
- 论文出现清单外结果或编造专家判断。
- 未解决高风险警告仍推进状态。
- 覆盖历史实验或状态机越级。
