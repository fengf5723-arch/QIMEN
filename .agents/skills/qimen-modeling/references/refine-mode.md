# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·立模 | QIMEN Modeling

**目标**：为每个小问选出能被验证的模型：有可行基线、候选比较理由、独立验证和敏感性设计，不把复杂度当创新。

**输入**：问题图、假设、数据清单（`data/raw/` 只读）；`<BUNDLE_ROOT>/references/data/data-analysis.md`、
`<BUNDLE_ROOT>/references/models/model-selection.md`（始终读）、`<BUNDLE_ROOT>/references/validation/model-validation.md`；
已有的 `$qimen-insight` 产物。

**输出**：领域审计文件（如 `analysis/data-audit.*`、`analysis/optimization-audit.*`、`analysis/evaluation-audit.*`、`analysis/statistics-audit.*`）、
`analysis/model-candidates.md`、Modeling Reasoning contract；设计、已运行、已验证三者分开记录。

**成功标准**：主方案具备可行基线、可执行求解/回测、独立验证、降级路径与敏感性设计；待运行方案不写成已验证结果。

约定：路径根见 `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`；用户最新明确指令优先于本 Skill 的做法建议；
授权复用与未决作者判断按 `<BUNDLE_ROOT>/docs/refine-mode.md`「执行约定」；事实与数字的权威链见 `evidence-authority`
（`<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`）。

## 做法

1. **数据审查**：字段、单位、类型、缺失、重复、异常、结构、偏差、泄漏、规模和依赖；派生数据写明处理依据。
2. **候选与选择**：先建可解释基线，再只比较真正相关的候选；按目标、前提、规模、解释性、验证、依赖和失败风险选择。
   `$qimen-insight` 的产物只消费已保存用户原始直觉、完成形式化/反例/最小验证且经用户判断的 `PAPER_CANDIDATE`；
   未完成 Human Insight Loop 或未选择的候选不自动冻结为主模型。
3. **闭环与验证设计**：预先定义最低验证、敏感性、情景和停止条件。已选模型仍缺公式—定义域—可行域—边界—证明义务—退化—跨问继承闭环时，
   用 `cumcm_lab.research_agent.ModelClosureEngine` 生成闭环报告，结构性质只标为待证提议；再用 `ValidationPlanner` 按 Claim 类型生成低成本优先计划，
   不把统一的“敏感性分析”当默认答案。已分类的硬约束走 `evaluate_default_hard_constraint_pipeline`：由原始状态变量独立重算决定性量，
   不把结果表 `actual_*` 当作权威。
4. **独立验证器**：从同一问题作用域的 source facts 独立生成模型输入与验证 fixture；验证器不复用求解器的关键转移、目标或可行性 helper，
   并预设一个可证伪的负例。
5. **推进 `MODEL_SELECTED`** 时同步落地 Modeling Reasoning contract，不拖到终态补写。研究 overlay 的 `model_spec_candidate`
   须经 Model Closure 后调用 `cumcm_lab.reasoning.promote_model_candidate` 写入现有 contract schema；overlay `ModelSpec` 不是官方模型，
   不静默改写 domain 可执行配置。H3 未确认、闭环不完整、rival 未决或 `MODEL_CLASS_REVISION_REQUIRED` 时保持候选。
6. **输入登记**：输入文件登记相对路径、角色、大小和 SHA256，配置用规范化 JSON 哈希；大型原始/外部输入登记哈希和元数据，
   不因 Artifact Index v2 复制整份数据。公共证据登记只证明输入身份与完整性，不能替代领域审计。

## 分题型要点

- 预测、优化、综合评价、统计推断：[references/domain-branches.md](domain-branches.md)（含各自的审计文件、候选范围与验证）。
- 机理/ODE、随机仿真/排队、空间选址、调度、聚类、灰色预测、元胞自动机（按竞赛库题型频次排序）：
  [references/problem-type-playbooks.md](problem-type-playbooks.md)。
  前四类在确定基线、假设和验证时再读
  [references/experience-card-checks.md](experience-card-checks.md)
  （`<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md`）。
  只采用与当前结构对得上的条目；其中的数字和做法来自已发表论文的经验卡，原文与推断分开，不能当作本题结果。
- 工具与求解器：`<BUNDLE_ROOT>/references/tools-and-solvers.md`。
  已决定用 MATLAB 实现时，再读 `<BUNDLE_ROOT>/.agents/skills/qimen-experiment/references/matlab-note.md` 里对应示例的入口、输入和工具箱。该说明不代替模型选择，示例输出也不是本题结果。

## 历年相似题

数据结构或验证设计不确定时，可按格式、标签、基线和验证字段检索 `<BUNDLE_ROOT>/knowledge/cumcm-history/index/`，再读命中题目的
`knowledge/cumcm-history/problems/<年份>/<题号>/problem-metadata.json`（历年附件原文未随包发布）；多竞赛结构检索用 `python <BUNDLE_ROOT>/scripts/find_similar_problems.py`。
模型设计完成后才运行 `python <BUNDLE_ROOT>/scripts/show_experience_cards.py --task-types <词> --math-structures <词>`，
只对照其中的验证、敏感性与弱点；它不提供模型做法，也不能代替本题证据。
上一节的经验卡对照是已整理的检查项，阅读时机以那一节为准；该脚本仍然只在设计完成后运行。
索引未随 core profile 提供时登记 `HISTORY_INDEX_UNAVAILABLE` 并继续；历史 profile 不替代当前数据审计，历史候选不自动升级为主模型。

## 何时停下问作者

主模型选择（H3）、改变题意解读的假设、缺少指标方向/专家矩阵/隶属度等只能由人提供的输入。先给候选、差别和建议，只暂停依赖它的分支。
