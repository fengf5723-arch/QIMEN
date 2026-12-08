# OLD / CURRENT / ABSTRACT-R2 对照说明

## 控制变量

- OLD：真实竞赛稿 `A题_高质量竞赛版_v4_final.md` 的摘要。
- CURRENT：上一轮 Reviewer Trust 版 `ABSTRACT_NEW.md`。
- ABSTRACT-R2：本轮 `ABSTRACT_R2.md`。
- 三版使用同一模型、冻结数字与证据边界；本轮没有运行 Monte Carlo、优化、搜索、holdout、敏感性或求解器。

## 真实失败与本轮修改

| 真实问题 | OLD / CURRENT 表现 | ABSTRACT-R2 的处理 |
| --- | --- | --- |
| Model Value Hidden | OLD 已有统一内核，但第二段仍以三组计算结构为主；CURRENT 继续把分层几何、首次导通、成本阶梯集中列在一个高密度段落。 | 首段先完成“物理导通条件 → 节点/边 → SOURCE–SINK 判定”的模型动机桥，再给出四问递进。 |
| Four-Question Fragmentation | OLD 的四问答案可见，但递进主要由读者从段落顺序推断。 | 明写“确定性判定 → 概率 → 最低数量 → 概率约束成本优化”，并让 Q2 复用 Q1、Q3 回答 Q2 暴露的阈值问题。 |
| Q3 Innovation Buried | OLD 报告首次导通，但没有先说明它解决的重复计算困难；CURRENT 的概念与其他两层结构并列。 | 先指出逐数量重算的冗余，再用普通评委可复述的语言解释“每个世界只记第一次导通”。 |
| Number Dump | Q2 主要列四个概率。 | 保留四个判别性概率，并加入正文已经支持的非线性上升观察及其对 Q3 的作用；不把渗流类比升级为机制结论。 |
| Defensive Ending | OLD 以“未完全覆盖、未独立留出、只称经验近似最优”结束；CURRENT 仍以两项未认证 Claim 收尾。 | 只在 Q4 结果句中保留“已执行搜索范围内”这一必要范围，摘要最后回到四问共享的接触—连通模型。 |

## 研究依据

- COMAP 的评委经验资料要求 summary 清楚、包含结果，并提醒长技术清单会遮蔽结果；摘要应说明问题如何被建模以及从模型得到什么，而不是复制引言：<https://www.contest.comap.com/undergraduate/contests/resources/PDF/20YearsofGoodAdvice.pdf>。
- `WenyuChiou/academic-writing-skills` 强调 Claim–Evidence 与 inference boundary：<https://github.com/WenyuChiou/academic-writing-skills>。
- `FabianRitter/paper-writing-agents` 将语气强度与证据等级绑定，并要求短而功能明确的动机句：<https://github.com/FabianRitter/paper-writing-agents>。
- [`jackuio440/academic-writing`](https://github.com/jackuio440/academic-writing)、[`haoyu-haoyu/scientific-writing-skill`](https://github.com/haoyu-haoyu/scientific-writing-skill) 与 [`Rbrq03/academic-writing-skill`](https://github.com/Rbrq03/academic-writing-skill) 支持保留作者 confidence、区分结果陈述与解释性 hedge；[Vale](https://github.com/vale-cli/vale) 与 [WSC](https://github.com/theserverlessdev/wsc) 只提供轻量、可解释 lint 启发。
- COMAP 近年 Outstanding 结果页把完整优秀论文导向会员资源，公开页面不足以支持“优秀摘要通常如何”的语料统计；本轮没有虚构此类统计。

## 不采用的规则

- 不固定摘要段数、每问字数或算法名数量。
- 不机械删除“仅、可能、当前”等词。
- 不用关键词计算摘要质量分。
- 不新增摘要 Skill、Schema、Gate、hash、smoke、mutation 或 reviewer council。
- 不强迫每篇论文声称创新；只在存在真实结构价值时显化它。

## 第一轮盲评暴露的失败

第一轮身份为 X=CURRENT、Y=初始 ABSTRACT-R2、Z=OLD。两名独立 reviewer 的偏好分别为 `X > Y > Z` 和 `X > Z > Y`。两人都认为 Y 在模型可见、四问递进、Q2 洞察、Q3 记忆点和 Q4 形式化上最好，但都拒绝把它排在第一，因为它只保留“经验”和“已执行搜索范围”，删去了“无独立留出，不能认证真实概率约束”这一会改变结论含义的边界。

本轮没有据此增加 lint 或 Gate，而是直接修改真实摘要：把搜索覆盖与真实概率认证合并为 Q4 结果后的一个范围句，再用纯 A 成本对照和统一判定器结束摘要。第一轮匿名包保持冻结，最终版本另做第二轮独立比较。

## 第二轮复评与停止判断

第二轮身份为 P=最终 ABSTRACT-R2、Q=CURRENT。两名未参与首轮的 reviewer 分别按 `P→Q` 与 `Q→P` 阅读，均选择 P。两人一致认为 P 更容易复述统一模型和四问递进，Q2 的非线性观察真正推动 Q3，Q4 的变量—目标—约束更清楚；必要边界与 Q 一样完整，但 P 在边界之后回到成本对照和共同判定器，避免了 defensive ending。

评委也保留了 CURRENT 的真实优点：方法结构更紧凑，Q4 邻点与纯 A 锚点局部更集中。因此本轮将相对 CURRENT 的增益判为 `MEDIUM`，而非夸大为压倒性胜利。继续修改已主要是句级压缩，按任务停止条件不再刷同一 benchmark。
