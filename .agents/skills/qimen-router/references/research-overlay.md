# Research Agent 长周期调度（从 SKILL.md 移入，规则未改）

激活与不激活条件（`WHEN_RESEARCH_LOOP_ACTIVATES` / `WHEN_ROUTINE_PIPELINE_IS_ENOUGH`）见 `references/refine-mode.md`「研究环还是常规流水线」。

满足激活条件的跨阶段研究任务使用
`cumcm_lab.research_agent.ResearchOrchestrator` 作为轻量调度层。它每次只返回一个下一 Skill/动作；
局部 Research State 不替换现有项目状态机，也不新增项目 Gate。模型已选但公式、定义域、可行域、
证明义务、退化或跨问继承不完整时，路由 `$qimen-modeling` 使用 Model Closure Engine；
验证尚未设计时先生成 Claim-specific ValidationPlan，只有计划要求数值证据时才路由
`$qimen-experiment`。Claim 稳定且结果已登记后才路由 `$qimen-figure`，随后再进入论文层；
此处"正式科学图"指图内数字、区间与比较均来自已登记证据的图，仅用于诊断的最低必要图不属此列。

教学/coach 模式下 `USER_INSIGHT_REQUIRED` 的派生停止字段见同一小节。
普通协作与竞赛探索均可直接讨论少量实质不同的候选；没有用户想法时标明 AI 建议，有想法时先复述再数学化并检验，
不先套教学问答。候选讨论和已授权低成本验证不等于正式采用，已有有效作者确认直接复用。
自动 smoke 只能使用 `ORIGIN=TEST_FIXTURE`。验证失败、Claim 被拒绝、模型退化不一致或论文证据冲突时，
按 Research State policy 回退到 `MODEL_FORMALIZATION`、`EXPERIMENT_REQUIRED` 或 `VALIDATION_REQUIRED`，
不得基于失败证据继续生成正式论文内容；独立工作按 AGENTS 继续，未决判断相关成果保持 provisional/draft。

`ResearchOrchestrator` 只是条件 overlay，不是项目状态机，也不是论文权威。
用 `cumcm_lab.research_agent.should_enter_research_loop` 判断是否进入研究环；
不要把 overlay 完成写成 `SUBMISSION_READY`，也不要把 qimen-typesetter 当作默认工作流。

## 状态推进前后的产物（原“通用流程”第 6 步）

`PROBLEM_PARSED` 前路由题面事实登记；`MODEL_SELECTED` 前后紧邻生成 Modeling Reasoning contract。
二者的内容由专业 Skill 负责，router 只核对产物并路由回缺失阶段。陌生题或需要形成模型特色时，
在二者之间调用 `$qimen-insight`。教学/coach 模式可先停在 `USER_INSIGHT_REQUIRED`；竞赛探索默认直接讨论、
数学化并做低预算试验，用户已有判断不重复询问。局部探索状态不进入项目状态机，也不产生新 Gate。

## 稳定化、发布与版本（原“通用流程”后段）

稳定化或发布任务先读取 `<BUNDLE_ROOT>/docs/workflow-contracts.md` 与
`<BUNDLE_ROOT>/docs/module-ownership.md`；portable bundle 运行
`python <BUNDLE_ROOT>/scripts/doctor.py`。source repository 另运行其专用 release gate，
该研发 gate 不属于 portable profile；不借工程治理任务扩展新的数学模型。
未知配置/实验/清单版本必须拒绝，旧格式只走文档化兼容路径。
新实验还要运行 `python <BUNDLE_ROOT>/scripts/validate_artifacts.py --project <project>`；
Artifact Index v1 只读兼容，v2 必须严格验证共享文件快照。

## 运行根（原“运行根”节）

`<BUNDLE_ROOT>` 由 bundle marker（`pyproject.toml` + `.agents/skills/qimen-router/SKILL.md`）
解析，不按父目录层数猜测；`<SKILL_ROOT>` 是本 Skill 目录，裸相对路径只表示 `<SKILL_ROOT>/...`；
`<REPO_ROOT>` 在 portable 安装中不存在，任何流程不得强制依赖它。
`<PROJECT_ROOT>` 由用户项目参数给出，`<WORKSPACE_ROOT>` 只用于临时诊断，
`<OUTPUT_ROOT>` 是产品写入位置且不得指向 bundle。根的唯一权威定义见
`<BUNDLE_ROOT>/docs/contracts/resource-contract.md`，由 `<BUNDLE_ROOT>/scripts/check_resource_contract.py` 检查。
