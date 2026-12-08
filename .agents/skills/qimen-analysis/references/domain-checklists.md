# 分题型读题清单

只读与当前小问题型对应的一节；完整规则见 `<BUNDLE_ROOT>/references/models/` 与 `<BUNDLE_ROOT>/references/modeling-workflow.md`。

## 预测
- 固定对象、时间粒度、预测起点/步长、单/多步策略与外生变量可得性；定义末值、均值、漂移基线（有周期证据加季节朴素）。详见 `<BUNDLE_ROOT>/references/models/prediction.md`。

## 优化
- 识别决策主体、变量（符号/类型/界/单位）、目标方向与硬/软约束；核对决策时点信息结构与序贯策略空间（见 `<BUNDLE_ROOT>/references/models/model-selection.md` 第 9 节），建可行简单基线。详见 `<BUNDLE_ROOT>/references/models/optimization.md` 与 `<BUNDLE_ROOT>/references/models/graph-network.md`。

## 综合评价
- 明确对象、目的、指标方向/单位与冗余；仅在有真实判断矩阵或隶属度依据时列 AHP/模糊评价，设计同口径等权基线；缺核心方向/来源时不满足 `PROBLEM_PARSED`。详见 `<BUNDLE_ROOT>/references/models/evaluation.md`。

## 统计推断与关系建模
- 明确样本单位、因/自/控制变量与独立/配对结构；预登记假设（`term`/`variables` 绑定）与均值/多数类/零差异基线；“影响因素”默认不作因果解释，逆源问题单独登记可识别性。详见 `<BUNDLE_ROOT>/references/models/statistics.md`。
