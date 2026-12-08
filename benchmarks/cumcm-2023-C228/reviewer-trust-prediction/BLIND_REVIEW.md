# C228 Prediction OLD / CONTROL / NEW Blind Review

## 评审协议

- OLD、CONTROL、NEW 在首轮评审前冻结；`cumcm-reviewer-trust` 未修改。
- 盲态映射在两份评审完成后才揭示：`A = OLD`、`B = CONTROL`、`C = NEW`。
- Reviewer 1 按 `A → B → C` 阅读，Reviewer 2 按严格反序 `C → B → A` 阅读。
- 两人均先隐藏文本完成 30 秒 recall，再按 `REVIEW_RUBRIC.md` 重读；只将分数作为定位辅助，最终判断以 WHY 为准。
- Reviewer 看不到版本身份、Skill、Claim Map 或最终裁决。

## Reviewer 1

### 30 秒 recall

- **A：** 能说出四问与“六类成本、销量、未来七天”，但具体日期、R² 数据段、Q2 变量/约束和 Q3 业务约束不可见；最终更容易记住 ACF、FP-Growth、LSTM、GBest-PSO、VIKOR、NSGA-II 等算法名。
- **B：** 能复述 2023-07-01 至 07-07、六类成本/销量、加成率与补货量、利润目标，以及 Q3 的 27–33 个单品和 2.5 kg；仍无法判断 R² 来自训练、验证还是测试，也不知道样本外证据。
- **C：** 能复述六类日批发成本/销量、30 日输入窗口、七天 horizon、成本 R² `0.62–0.96`、销量 R² `0.75–0.86`、全部历史训练和样本内计算；还记住预测→价格关系修正→加成率/补货量→利润搜索，以及 Q3 的变量、双目标和约束。最终记忆是模型决策链而非算法列表。

### 关键 WHY

- C 唯一说明 R² 的数据段和样本内含义，并明确其不是 80% 准确率或独立未来测试。
- C 把观测价格—销量回归限制在经验关系层级，没有升级为因果价格效应。
- C 将 GBest-PSO、NSGA-II 定位为搜索工具；A 的“最优值”缺少证书，B 未说明边界。
- C 将利润范围 `1745.22–1810.02`、正文比较口径 `1000–1500` 及其边界放在一起；A 只有“明显提升”，B 未说明比较性质。
- C 没有为了降低 algorithm soup 删除 Q3/Q4，Question-wise Completeness 保持完整。

Reviewer 1 总体排序为 **C > B > A**，并判定 C 相对 B 的优势明确且稳定。

### Claim 风险

- A 的主要 overclaim：数据清洗“保证准确性”、偏相关直接解释替代/互补、启发式“最优值”、无数字的“明显提升/双效益提升”。
- B 的主要风险：R² 数据段不可知，价格弹性因果边界缺失，利润 baseline 口径不清，未区分搜索结果与全局最优。
- C 未发现 material overclaim。其未展开 Q1 全部发现、未逐类列出预测值，是合理摘要压缩；没有虚构预测区间。

## Reviewer 2

### 30 秒 recall

- **C（先读）：** 完整复述销售规律→六类七天成本/销量预测→品类定价补货→单品多目标决策；准确记住日期、R² 范围、样本内性质、预测到决策的变量/约束，以及 GBest-PSO 无全局最优证书。
- **B：** 记住 target、日期、加成率/补货量和 Q3 数量约束，但无法说明 R² 计算口径、样本外证据和完整单品决策结构。
- **A：** 四问只能勉强定位，最先留下的是 NJ、One-hot 与多种算法；具体预测协议、决策变量和业务约束难以复述。

### 关键 WHY

- 反序阅读没有改变结论：C 在 train/validation/test 语义、metric 语义、样本外边界、相关/因果、solver/optimality、答案—证据邻接和 30 秒 recall 上均稳定优于 B。
- B 已是成熟、紧凑的普通润色，但“平均 R² > 0.8”与未来预测并置，仍会诱发独立测试表现的误读。
- C 明确是短期点预测，没有暗示预测区间、置信度或长期泛化已经得到认证。
- Q3 中，C 让 VIKOR 只承担候选排序，让 NSGA-II 只承担 Pareto 搜索；主线仍是选择变量、加成率、补货量、双目标及业务约束。

Reviewer 2 同样给出 **C > B > A**，并判定领先明确且稳定。

### Claim 风险

- A 的主要 overclaim 与 Reviewer 1 一致，并额外指出“见附录”使答案和证据分离。
- B 没有 material fabrication，但仍缺少预测评估协议、价格关系边界、利润比较口径和最优性限定。
- C 未发现 material overclaim。Reviewer 2 将“未点名 LSTM”视为轻微方法识别度损失，但认为 target、horizon、证据语义和决策链均完整，因此不是有害 underclaim。

## Forecast Evaluation Protocol 反馈

两名 reviewer 均认为 C 已把**可见协议及其局限**说清：全部历史用于训练，指标在训练窗口计算，没有独立未来测试。这里的“写清”不等于论文本身具有充分的预测验证设计。

对 C228 论文事实的最终判断为 `PARTIAL`：附录代码足以还原样本内指标计算，但正文没有独立 validation/test、rolling-origin evaluation 或未来观测检验，因而只有拟合评价而没有完整 forecast evaluation。

## 首轮联合结论

- 两名 reviewer：**C > B > A**。
- 两名 reviewer：C 相对 B 的增益来自预测证据语义与决策链，而非单纯语言更顺。
- 两名 reviewer：C 无 material 新 overclaim，四问完整，30 秒后记住的是模型链与证据边界。
- 首轮停止条件成立；不修改 Skill，不进行 repair round，也不新增 reviewer。
