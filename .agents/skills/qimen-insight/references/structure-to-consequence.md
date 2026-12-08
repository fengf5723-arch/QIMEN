# Structure to Mathematical Consequence

重大结构不能停在标签。使用以下链条：

```text
Observed Pattern → Candidate Structure → Assumptions → Mathematical Statement
→ Proof Obligations → Counterexample Search → Mathematical Consequences
→ Algorithmic Implication → Paper Implication
```

`assess_structure_depth` 对缺项返回 `STRUCTURE_DEPTH_INSUFFICIENT`，只提示继续推理，不阻断探索。

## 命题与证据

先定义对象和量词，再写集合包含、等式、不等式、界或状态转移。列出使命题成立的每个承重假设；
特别区分路径上嵌套与不同参数下分布各自正确。证明义务写成尚待完成的任务，不能把期望结果当证明。
主动构造会改变对象身份、删除旧边、重采样旧状态、改变判据或破坏边界语义的反例。

数学后果必须是命题的逻辑结果，例如首次越界变量存在、可行域上闭、搜索可剪枝或多个输出可由同一
统计量表示。算法影响说明少算了什么以及复杂度/调用次数口径；论文影响只写可被当前证据支持的贡献。

## 精确几何与近似方向

分别定义物理实体、观测片段、数学轴线段、有限平底圆柱、胶囊及其集合。任何距离或相交替代都记录：

```text
APPROXIMATION_LEQ_TRUTH
APPROXIMATION_GEQ_TRUTH
NEITHER
EQUIVALENT_UNDER_ASSUMPTIONS
UNKNOWN
```

继续判断它提供 safe rejection、safe acceptance、仅必要条件、仅充分条件，还是必须回退 exact
geometry。条件等价必须列条件；`NEITHER` 或 `UNKNOWN` 必须给反例搜索或精确回退。距离调用减少不是
wall-clock 提速，除非另有端到端计时证据。
