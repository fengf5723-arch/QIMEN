# {{question_id}} 优化建模片段

> 本模板只允许从已验证的 `outputs/results-manifest.json` 渲染；不得手填求解结果。

## 模型建立

- 源实验：`{{source_experiment}}`
- 模型类型：`{{task_type}}`
- 决策变量文件：`{{decision_variables_file}}`
- 目标方向：`{{objective_sense}}`

## 求解结果

- 求解状态：`{{solution_status}}`
- 目标值：`{{objective_value}}`
- 是否已证明最优：`{{proven_optimal}}`
- 相对间隙：`{{relative_gap}}`

## 独立验证

- 约束检查文件：`{{constraint_check_file}}`
- 结果状态：`{{status}}`

## 表述边界

仅当 `solution_status=optimal`、`proven_optimal=true` 且独立可行性检查通过时，
才能使用“求解器已证明最优”的表述。时间限制、启发式或只有可行解时，不得写成
“全局最优”。
