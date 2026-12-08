# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·观象 | QIMEN Analysis

**目标**：在建模前把题目读对——每个小问要什么、已知什么、哪些是事实哪些是假设、先用什么简单基线回答。

**输入**：题目、附件和已选小问（`<PROJECT_ROOT>`）；`<BUNDLE_ROOT>/references/modeling-workflow.md`；
按 `<BUNDLE_ROOT>/references/routing-index.yaml` 加载的最少题型 reference。

**输出**：
- `analysis/source-facts/`：承重事实登记，区分 FACT、ASSUMPTION 与 DERIVED（`<BUNDLE_ROOT>/references/source-fact-integrity.md`）；
- `analysis/problem-map.md`：任务、输入/输出、对象、参数、变量、目标、约束、指标、尺度、数据和小问依赖；
- `analysis/assumptions.md`：必要假设及依据、影响、风险和验证方式；
- 题型判断、规模风险、每问的基线与升级条件、需要人工确认的事项。

**成功标准**：所选小问都能交给建模/实现；事实与假设分开；不为凑数量罗列模型。只有请求完整拆题或推进
`PROBLEM_PARSED` / `BASELINE_READY` 时，才要求全部小问可交接并核对完整状态证据；局部分析不宣称阶段完成。

约定：路径根见 `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`；用户最新明确指令优先于本 Skill 的做法建议；
授权复用与未决作者判断按 `<BUNDLE_ROOT>/docs/refine-mode.md`「执行约定」。事实只读消费，数字与结论的权威链见 `evidence-authority`
（`<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`）。

## 做法

1. 登记承重事实，再写问题地图和假设。
2. 题面含“可信、合理、安全、最佳、影响、分级”等承重词，存在序贯信息/资源，或多个任务共享同一矩阵/图/得分时，
   先按 [语义目标、信息集与模型边界](semantic-information-model-boundary.md) 冻结解释分叉和 Claim 上限，再选模型。
3. 凡含 must/shall/at least/at most/cannot/feasible/legal/physical support/resource availability/state legality 或“必须/应当/不得/至少/至多/切实可行”等义务语言的要求，
   必须登记 `requirement_records` 并分类为 `HARD_CONSTRAINT`/`SOFT_CONSTRAINT`/`OBJECTIVE`/`ASSUMPTION`；未分类的承重要求不得进入 Model Closure。
   分类看义务语言，不用“落地”“库存”等对象名词代替。
4. 一个现实对象被拆成片段、镜像、跨期状态、场景副本、图节点或离散单元时，模型冻结前登记
   `physical_entity → computational_representations`：逐项说明必须保持和允许改变的属性、题面证据、歧义与裁决；
   数组拆分不得自行改变连通性、成本、满足次数、库存/车辆状态或实体数量。
5. 为每问提出简单、可解释、可运行、可验证的基线，说明解决范围和升级条件。
6. 按题型补充检查：预测、优化、综合评价、统计推断各自的清单见 [references/domain-checklists.md](domain-checklists.md)；
   机理/ODE、仿真/排队、选址、调度、聚类、灰色预测、元胞自动机的要点见
   `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/problem-type-playbooks.md`。
   先独立读题，再按立模入口检索研究。经验卡
   `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md`
   可提示验证缺口；其中历史结论不能覆盖本题事实。
7. 需要结构探索或模型特色时交 `$qimen-insight`；普通拆题和已确认基线不强制进入创新问答。已探查但没有发现时记录 `NO_USEFUL_STRUCTURE_FOUND`。
   教学模式保留 Thinking Opportunity；竞赛探索复用已有想法并可继续候选分析与低预算验证。

配置写入当前 `schema_version`；缺版本的旧配置走受控兼容，未知未来版本停止并报告。题型、基线适用性与升级条件属于领域规则，不搬入公共工作流层。

## 历年相似题

完成本题初步拆分后才检索，用来发现可能漏掉的约束、依赖和基线：

- 结构相似（多竞赛）：`python <BUNDLE_ROOT>/scripts/find_similar_problems.py --task-types <词> --math-structures <词> --constraints <词>`；
  只读赛题结构，`derived` 记录要注明“结构标注为整理者推断”。
- CUMCM 历史索引：`python <BUNDLE_ROOT>/scripts/search_cumcm_history.py --query "<任务 数据 约束>"`，只读命中记录的 `question-structure` / `evidence-map`。

这些题库命令只读取结构索引，不把它们当作论文检索工具。初步拆题后可按立模入口主动检索相关研究和可合法读取的优秀论文，用于机制启发与验证设计；论文数字、假设和历史答案不得直接充当本题证据。
题库标签不覆盖当前题面事实；库或索引不可用时继续本题分析与可用的文献检索。题库命令的读取范围见
`<BUNDLE_ROOT>/.agents/skills/qimen-router/references/competition-library.md`。

## 何时停下问作者

核心指标方向、目标/区间参数、数据来源、题意存在两种合理解读且影响答案时：列为人工确认项，并给出每种解读的影响；
不默认取其中一支。正式模型或创新方向冻结须作者确认。
