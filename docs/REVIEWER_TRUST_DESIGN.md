# Reviewer Trust Design

## 目的

`qimen-trust` 是冻结证据之后的轻量写作层。它把已有 Claim 实现为评委容易找到、容易核验且强度恰当的中文表达，不改变事实、证据等级、作者观点或模型状态。

```text
frozen truth -> Claim ceiling -> Reviewer Trust -> optional humanizer -> figure / delivery
```

## 十条规则

1. 结果事实直接报告；解释才按证据强度 hedge。
2. A/B 级证据出现“似乎、可能、大概”时检查 underclaim。
3. D 级 Monte Carlo 可以确定地报告样本次数和频率，不能写成真实概率证明。
4. E 级机制解释保留一个准确 hedge，不堆叠。
5. 默认顺序是答案、数字/证据、解释、边界。
6. 同一 semantic limitation 选一个 primary disclosure；其余位置只保留改变答案含义所必需的短限定。
7. 关键 Claim 附近放最短、最有判别力的证据。
8. 禁用无证据自夸；用数字、比较、区间或证书代替“准确、稳定、高效”。
9. 摘要突出建模逻辑和辨识度最高的结构，不列算法菜单。
10. 改写后比较数字 token 与锁定术语；不一致即退回人工核对。

## Reviewer-First Abstract

摘要不是正文的等比例压缩，而是最强、已经被证据支持的建模故事。主要事实冻结后，先提取问题本质、数学对象与关系、各问递进、模型选择理由、结构利用、答案、判别性证据、结果洞察和必要边界，再重写摘要。

默认注意力顺序是：

```text
model identity -> progression -> answer -> discriminative evidence
               -> structural insight -> minimal boundary
```

Model before algorithm 表示先说明现实对象被抽象成什么、关系或事件如何定义、目标和约束是什么；算法名只解释模型怎样求解。多问论文应显化真实的复用和递进，但不得为了摘要统一而重建模型。

摘要结束时不堆叠未认证事项。会改变“最优”“概率”“因果”等含义的范围必须保留，最好嵌入对应结果句；其余限制留在正文模型评价。结果洞察只能从已有数字提炼 pattern，机制解释仍受 E 级语言上限约束。

30 秒测试不产生分数。隐藏摘要后，reviewer 应能复述问题、核心数学模型、至少一个答案、一个辨识度结构及可信理由；若只记住算法名或 disclaimer，摘要仍失败。

结构化诊断限于 AF-01 至 AF-10，不自动判断语义，也不作为发布 Gate。

本轮外部依据包括 COMAP 评委经验对 summary 的要求，以及现有 Academic Writing Skill 的 findings-first、Claim–Evidence、confidence preservation 和 evidence-calibrated language。COMAP 原始资料：<https://www.contest.comap.com/undergraduate/contests/resources/PDF/20YearsofGoodAdvice.pdf>。

## Evidence Level

| Level | 证据 | 默认语言上限 |
| --- | --- | --- |
| A | 数学证明、完整穷举、严格证书 | 证明、严格成立、全局最优（仅证书真实时） |
| B | 强确定性计算证据、双实现、完整有限比较 | 得到、确定、完全一致 |
| C | 独立留出、多 seed / 独立实现复现 | 独立验证表明、保持一致 |
| D | 单批模拟、点估计、经验频率 | `x/n`、经验概率为；不升级为真实概率保证 |
| E | 机制或因果解释 | 提示、可能源于、与……相容 |

## 最小实现

`src/cumcm_lab/reviewer_trust.py` 只提供：

- 一个结构化 Reviewer Trust unit；
- evidence-level 语言审计；
- 无证据自夸和 hedge stacking finding；
- 基于调用者提供的 semantic limitation ID 的重复披露审计；
- 少量 reviewer question 预测；
- 改写前后的数字与锁定术语比较。

模块不自动“理解”整篇论文，也不自动删除所有 hedge。实际重写由 Skill 在真实上下文中完成。

## 停止条件

真实 OLD / CONTROL / NEW 盲评显示 NEW 明显更易读、更可信，且 overclaim 未增加时停止。若继续工作主要变成扩充词表、fixture、Gate 或哈希系统，则停止本轮。
