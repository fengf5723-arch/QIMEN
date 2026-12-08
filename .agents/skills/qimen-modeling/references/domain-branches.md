# 分题型建模分支

只读与当前题型对应的一节；其余题型见 `references/problem-type-playbooks.md`。

## 按题型查算法

| 题型信号 | 先查的方法与基线 | 现有参考 |
|---|---|---|
| 资源分配、选址、调度、路径决策 | 可行规则或小规模枚举；再查线性/整数/动态规划 | `<BUNDLE_ROOT>/references/models/optimization.md`、[题型方法](problem-type-playbooks.md) |
| 时序外推或有标签连续预测 | 末值、均值、趋势；再查统计时序、回归或滞后机器学习 | `<BUNDLE_ROOT>/references/models/prediction.md` |
| 有标签分类或无标签分组 | 多数类 / 简单分组；再查 Logistic、k-means 等 | `<BUNDLE_ROOT>/references/models/classification-clustering.md`、`<BUNDLE_ROOT>/references/models/statistics.md` |
| 多指标评分、排序与决策 | 等权；再查熵权、TOPSIS、经确认 AHP 或模糊评价 | `<BUNDLE_ROOT>/references/models/evaluation.md` |
| 网络连通、最短路、流量匹配 | 简单可行路径/分配；再查图算法与网络流 | `<BUNDLE_ROOT>/references/models/graph-network.md` |
| 机理演化、排队、随机仿真 | 简化解析关系/极限情形；再查 ODE、离散事件或蒙特卡洛 | [题型方法](problem-type-playbooks.md)、`<BUNDLE_ROOT>/references/models/stochastic-simulation.md` |

## 复杂立模前两道必过门槛

1. **零特征时间/进度模板基线门**：时序、跨组或过程演化题，除末值/均值基线外，必须先建零特征**同组历史均值**或**进度对齐时间模板**（按归一化进度 $\tau \in [0,1]$ 对齐训练组）；复杂主模型须在同切分与同口径下稳定跑赢该模板，否则先查泄漏或过拟合。
2. **5 分钟最小判别实验门**：新点子或坐标/机理变换在铺开全量表图前，先跑最小判别实验验证正向增益或区分度，无效即止损。

## 分支要点与参考

- **预测**：生成 `analysis/data-audit.{json,md}`，严格早训晚测，详细规则读 `<BUNDLE_ROOT>/references/models/prediction.md`。
- **优化**：生成 `analysis/optimization-audit.{json,md}`，求解器无关建模与边界推导出 Big-M，详细规则读 `<BUNDLE_ROOT>/references/models/optimization.md` 与 `<BUNDLE_ROOT>/references/tools-and-solvers.md`。
- **综合评价**：生成 `analysis/evaluation-audit.{json,md}`，等权基线与排名稳定性对照，详细规则读 `<BUNDLE_ROOT>/references/models/evaluation.md`。
- **统计推断**：生成 `analysis/statistics-audit.{json,md}`，折内预处理与效应量/区间/诊断完整报告，详细规则读 `<BUNDLE_ROOT>/references/models/statistics.md`。
