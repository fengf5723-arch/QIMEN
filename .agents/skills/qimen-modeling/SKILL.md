---
name: qimen-modeling
description: "结合文献启发设计数学模型、同口径简单基线、防泄漏切分与独立验证方案。主触发：建模、选模型、设计基线、比较建模路线。"
---

# 奇门·立模（模型与基线设计）

## 1. 联网文献对标与硬约束验算

- 结合拆题清单与主动联网检索到的相关公开文献，提取可迁移机理并核对本题假设适用边界；同时结合官方赛规与 `contest-profile.json`（或 `--contest-config`）确认输出指标口径。
- 动手求解前把先后顺序、容量上下界、守恒关系与整数性写成精确数学等式/不等式，并用极小边界算例手算验算，严防漏写现实约束导致伪最优解。

## 2. 两道强制立模门槛（详见 `<BUNDLE_ROOT>/references/modeling-and-baselines.md`）

1. **同口径简单基线门**：每问必配同切分、同指标、同样本的零特征或极简基线（历史均值/进度模板、多数类/L2 逻辑回归、等权评价、现行贪心规则）；主模型未跑赢基线则保留基线并做残差归因。
2. **5 分钟最小判别实验门**：全量铺开前先用小样本或单折快验确认新机制确实有效，并彻底排除未来信息泄漏（预测逐列核查起点可得性与时间窗口对齐，折内独立拟合插补与归一化）。

## 3. 求解通道选择与交付标准

- **默认自由代码主干**：复杂耦合机理或定制算法直接设计模块化 Python / MATLAB 脚本，产物交 `qimen manifest collect --project <dir> --verify` 锁入 `outputs/results-manifest.json`。
- **五大内置计算引擎（按需选用）**：
  ```bash
  qimen prediction run --help
  qimen optimization run --help
  qimen evaluation run --help
  qimen statistics run --help
  qimen mechanistic run --help
  ```
- **完成标准**：每问交付明确的目标与约束方程、同口径基线定义、2–3 个候选路线取舍理由与独立复核方案（优化重算约束违约量、PDE 网格收敛核查、评价权重扰动分析）；实现运行交 [qimen-experiment](../qimen-experiment/SKILL.md)。
