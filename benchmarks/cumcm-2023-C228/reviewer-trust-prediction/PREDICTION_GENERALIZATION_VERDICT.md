# Reviewer Trust Prediction Generalization Verdict: CUMCM 2023 C228

## 最终字段

`REVIEWER_TRUST_GENERALIZATION_2023C_PREDICTION = PASS`

`PREDICTION_ABSTRACT_GAIN = LARGE`

`PREDICTION_CLAIM_CALIBRATION = PASS`

`FORECAST_EVALUATION_PROTOCOL = PARTIAL`

这是单篇真实预测—决策论文的 benchmark，不代表所有时间序列、预测或决策论文均已泛化。

## 20 个核心问题

1. **原摘要最强的地方是什么？**

   四问覆盖完整，能够从销售规律、七天预测、品类决策一直写到单品多目标决策与数据建议；预测、价格关系、求解器和 Pareto 方案均有出现，信息基础并不薄弱。

2. **原摘要最影响 reviewer 的三个问题是什么？**

   第一，NJ、One-hot、ACF、FP-Growth、LSTM、GBest-PSO、VIKOR、NSGA-II 等方法名竞争注意力，预测—决策主线不突出。第二，“平均 R² > 0.8”没有数据段和评价协议，容易被误读为样本外预测能力。第三，偏相关被解释为替代/互补、启发式 Pareto 解写成“最优值”、收益提升缺少紧邻数字与口径，Claim 强度偏高。

3. **当前 Skill 完全不改规则时第一轮表现如何？**

   Skill 在 OLD、CONTROL、NEW 和两名 blind reviewer 完成前始终冻结。正序与反序 reviewer 均给出 `NEW > CONTROL > OLD`，并认为 NEW 相对 CONTROL 的优势明确且稳定。

4. **Model before Algorithm 是否第三次泛化？**

   是。NEW 先给出“规律→七天预测→品类决策→单品决策”链条，再说明各模型的职责；reviewer 最终记住的是预测对象、决策变量、目标和约束，而非算法清单。

5. **Question-wise Completeness 是否仍成立？**

   是。Q1 保留时间规律、长尾和经验关联；Q2 保留回归、forecast target/horizon、评估证据、决策变量、目标、约束和利润；Q3 保留候选筛选、变量、数量/陈列约束、双目标和 Pareto 结果；Q4 保留三类数据建议。

6. **Reviewer 能否说清 forecast target？**

   能。两名 reviewer 均复述为六类蔬菜的日批发成本和销量，而不是笼统的“价格预测”或“需求预测”。

7. **Reviewer 能否说清 horizon？**

   能。两人均记住 2023-07-01 至 2023-07-07 的未来七天，并未扩大为长期预测能力。

8. **正文 train/validation/test 协议到底是什么？**

   附录 O 采用 30 日 look-back，`train_size = len(data) × 1`，即全部历史序列用于训练；R²、MSE、RMSE、MAE由 `trainY` 与 `trainPredict` 计算。没有独立 validation 或 test，也没有 rolling-origin evaluation；最终七天输出没有与后来观测值比较。因此 protocol 只能判 `PARTIAL`。

9. **R² > 0.8 到底支持什么、不支持什么？**

   成本六类 R² 为 `0.62–0.96`，销量六类为 `0.75–0.86`，两组平均均超过 `0.8`。它们支持模型对训练窗口的样本内拟合程度描述；不支持“80%准确率”、独立未来预测验证、长期泛化或高置信度预测。

10. **是否有真正 out-of-sample evidence？**

    没有。论文未保留独立未来测试段，也未用滚动窗口或外部数据评价七天预测。

11. **是否有 baseline？**

    没有同划分、同指标的公平量化 baseline。正文仅定性称 ARIMA、简单回归和灰色预测效果较差，未给出可比较结果。利润部分的 `1000–1500` 元是作者依据历史变化推断的一般情形，不是预测模型 baseline。

12. **是否有 forecast uncertainty？**

    没有预测区间、置信区间、情景区间，也没有把预测误差传播到定价补货优化。NEW 因此只称短期点预测。

13. **price elasticity Claim 是否准确？**

    是。正文由观测销售数据的双对数 OLS 回归估计价格—销量系数，再用于修正需求。NEW 将其表述为观测价格关系或回归得到的价格关联，不声称已识别因果价格效应。

14. **prediction → pricing/replenishment 链是否更清楚？**

    是。NEW 明示预测成本和销量作为基准，价格关联修正需求，加成率与补货量成为决策变量，在销量不超过补货量条件下最大化销售收入减补货成本，再由 GBest-PSO 搜索方案。

15. **GBest-PSO optimality 是否被校准？**

    是。正文只有启发式迭代与方案结果，没有 exact bound、完整枚举、数学证明或全局最优证书。NEW 使用“搜索方案”，并把 `1745.22–1810.02` 元限定为论文设置和历史比较口径下的计算结果。

16. **Q3 的 VIKOR/NSGA-II 是否避免 algorithm soup？**

    是。VIKOR 只负责将 45 个可售单品按销量和销售次数排序、剔除后五位得到 40 个候选；NSGA-II 只负责在是否进货、加成率、补货量及 27–33 个单品、2.5 kg、补货上界等约束下搜索利润—需求 Pareto 方案。NEW 报告选定方案的需求目标 `0.9667`，并因正文 `f1=16686` 与图轴约 `1525–1700` 冲突而未擅自修正或引用 Q3 利润。

17. **NEW 是否优于 CONTROL？**

    是，而且增益大于普通语言压缩。CONTROL 已能交代日期、变量、利润与数量约束，但仍无法回答 R² 在哪里计算、是否有样本外证据、价格关系是否因果、利润是否已实现、搜索是否证明全局最优。NEW 对这些 reviewer trust 问题均给出邻接答案。

18. **有没有新 underclaim / overclaim？**

    没有 material 新 overclaim。轻微 underclaim 是 NEW 未点名 LSTM，降低少量方法识别度；但预测对象、窗口、horizon、R²、数据段和预测—决策作用均完整，两名 reviewer 均认为这是可接受取舍。Q3 不引用内部冲突的利润数字是事实保护，不是有害弱化。

19. **是否需要修改 Skill？**

    不需要。当前通用原则已经自然控制 R² 语义、样本内/样本外边界、因果强度、solver/optimality 与 Question-wise Completeness。未出现重复、可泛化且当前 Skill 未覆盖的新失败类，因此不新增 Prediction Gate 或规则。

20. **下一个最有价值的 domain 是什么？**

    分类/诊断类优先。它可继续压力测试 prevalence、类别不平衡、accuracy/AUC、阈值、灵敏度/特异度、校准、内部与外部验证，以及“相关分类特征≠诊断机制”。本轮没有暴露需要优先修复的失败；机制类可在分类/诊断之后测试。

## 停止决定

未修改的 Skill 在预测类真实论文上首轮通过；NEW 在两种阅读顺序下稳定优于 CONTROL 和 OLD，没有新增 material overclaim。依照任务停止条件，本轮立即结束：不改 Skill，不做 repair round，不继续 R3/R4/R5。
