# 历史语料隔离评测

- 用例：9

| 指标 | Before | After | 变化 |
|---|---:|---:|---:|
| task_identification_recall | 0.148 | 1.000 | +0.852 |
| task_identification_precision | 0.667 | 1.000 | +0.333 |
| question_dependency_accuracy | 0.222 | 1.000 | +0.778 |
| baseline_relevance | 0.000 | 1.000 | +1.000 |
| model_candidate_relevance | 0.000 | 1.000 | +1.000 |
| validation_plan_coverage | 0.000 | 1.000 | +1.000 |
| unsupported_capability_precision | 0.556 | 1.000 | +0.444 |
| model_piling_rate | 0.000 | 0.000 | +0.000 |
| evidence_traceability | 0.000 | 1.000 | +1.000 |
| retrieval_precision | 1.000 | 1.000 | +0.000 |
| retrieval_recall | 0.248 | 1.000 | +0.752 |

Before 是透明的一问通用路由基线；After 只读取原始题面对象和附件结构，未读取已生成的 problem-summary。
