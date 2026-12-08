# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·择势 | QIMEN Selection

**目标**：用可追溯的证据给出选题推荐（第一、第二、风险备选），由作者做最终决定。

**输入**：根目录 `AGENTS.md`、`human/team-profile.yaml`、题目结构化元数据、题面、附件审计、当前代码/Schema/测试/CLI 能力。
题面、附件与作者确认记录属于 `<PROJECT_ROOT>`；`SKILL_ROOT` 为本 Skill 目录，共享知识读 `<BUNDLE_ROOT>`。

**输出**：`analysis/topic-selection/` 下十项文件——`A-analysis.json`、`B-analysis.json`、`C-analysis.json`、`comparison.csv`、
`comparison.md`、`recommendation.md`、`risks.md`、`author-confirmation.yaml`、`evidence-map.json`、`score-saturation-audit.md`。

**成功标准**：推荐含第一、第二和风险备选（若题目具备），准确区分“尚待作者确认”“已有记录不可验证”与“复用已有有效作者确认”；
不把重新评分解释为撤销作者决定。

## 信息边界

- 只用题面、附件审计、当前能力和作者档案；不读取论文、答案、讲评或奖项结果。
- 相似历年题只能用 `python <BUNDLE_ROOT>/scripts/find_similar_problems.py` 检索——它只读竞赛库 `problems.jsonl` 的结构字段
  （task_types、math_structures、objective_forms、constraints、decision_units）。选题阶段不得打开竞赛库的 cases 或 papers，
  也不运行 `<BUNDLE_ROOT>/scripts/show_experience_cards.py`，不据相似题自动套模型。
  经验卡对照 `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md` 不属于选题材料。
  库位置与读取规则见 `<BUNDLE_ROOT>/.agents/skills/qimen-router/references/competition-library.md`。
- `readiness_score` 只表示当前准备度，不是官方分数或获奖概率；不以模型数量代替创新，不把未验证路线写成可行结果。

## 做法

1. 先读 [references/competition-groups.md](competition-groups.md)：组别不匹配、`unknown` 或 `historical_mixed` 不进入本科正式排序。
   再读 [references/scoring-contract.md](scoring-contract.md)；分析 A 读 [references/a-gates.md](a-gates.md)，分析 B 读 [references/b-gates.md](b-gates.md)。
2. 识别当年真实组别，列出 A/B/C 题面、各小问、附件与缺失项；明确 `selection_mode`：`training` 暴露能力缺口、检验新组合，
   `competition` 优先完成度、正确性、验证与 72 小时论文闭环。任何模式都不按题号加分。
3. 三题共同检查 Skill 覆盖、作者可达性、领域门槛、72 小时节奏、基线、验证、创新、论文证据链、计算/数据风险、依赖与降级。
   A 题加查机制、ODE/PDE、反问题、离散化、专业软件、量纲、初边值、验证和作者可解释性；B 题加查数据完整性、规模、标签、
   时空/网络结构、预测/分类/聚类/图像/信号/优化、泄漏、样本外验证、统计—预测—决策链与模型堆砌。
   C 题始终保留完成风险对照；A/B 不可完成时 C 可按完成适配度排前。
4. 附件缺失、核心能力不支持、无基线/验证、复杂 PDE 或专业平台、数据过大、主观核心、论文链断裂或多插件依赖，显式扣分并保留风险。
   原始分 ≥ 99.5 且缺少真实预检/已运行证据时做评分饱和审计，标注置信度与扣分；审计不撤销作者已确认的选题。
5. 运行：

   ```powershell
   cumcm-lab competition select-topic `
     --project <project> `
     --problems <problem-root> `
     --group undergraduate `
     --selection-mode training `
     --profile human/team-profile.yaml
   ```

6. 核对十项输出及已有作者确认的比赛、组别、题目绑定范围：重新评分不覆盖原确认文件；以返回结果和 `evidence-map.json` 中的
   `confirmation_validation` 判断，只有 `valid: true` 可复用。范围不一致、格式异常或无法验证时保留原文件、不视为有效确认，
   只阻塞依赖选题的正式分支。缺失记录可按 AGENTS 从可追溯的明确决定忠实补录并注明来源；不猜测，不把新范围写回旧确认。

## 何时停下问作者

最终选题永远由作者确认；只有存在可追溯、适用于当前范围的明确作者选择时才记录“已选 A/B/C”。已有有效确认时不重复询问，
后续已授权任务交回对应 Skill。等待确认期间，其他授权内的独立工作继续，与选题相关的成果保持 provisional/draft，
不正式冻结、不进入正式 Claim、最终模型选择或 submission-ready 产物；Selection 不直接修改项目状态或执行求解。
