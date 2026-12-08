# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·门枢 | QIMEN Router

**目标**：把用户请求交给正确的 Skill 和阶段，保留作者已有的想法与决定，在授权范围内把连续任务推进到自然终点。

**输入**：用户请求；项目目录（`<PROJECT_ROOT>`）及其状态文件（有才读）；根目录 `AGENTS.md`。

**输出**：本轮选用的 Skill 与理由、读取的 reference 清单、完成项与证据、阻塞点与剩余依赖。

**成功标准**：路由与请求范围一致；只加载需要的文件；状态只经 `python <BUNDLE_ROOT>/scripts/validate_state.py --project <project>` 验证后推进。

## 约定（CROSS_MODEL_SAFE）

- 路径一律用显式根：`<BUNDLE_ROOT>` 是含 `pyproject.toml` 与 `.agents/skills/qimen-router/SKILL.md` 的仓库根，
  裸相对路径指本 Skill 目录；完整定义见 `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`。
- 优先级：用户最新明确指令优先于各 Skill 的做法建议；科学门禁、证据权威（`evidence-authority`）、
  外部提供者边界（`provider-authority`，均见 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`）和系统审批不因此放宽。
  指令冲突或不清楚时，先完成不受影响的部分，再就冲突点提问，不整体停工。
- 授权复用、未决作者判断与 provisional/draft 限制只按 `<BUNDLE_ROOT>/docs/refine-mode.md`「执行约定」执行，各 Skill 不另行定义。
- 活跃赛题材料默认私密。

## 分流

1. **毕业论文**（工科或数学系）：使用 `python -m cumcm_lab.thesis`，按 `<BUNDLE_ROOT>/THESIS.md` 执行，
   之后不再走下方竞赛流程或调用 qimen-argument 的竞赛门禁；不初始化竞赛状态、不套用比赛评分或时间安排。
   已有作者决定和公共证据记录可复用，但两类项目状态不能互相冒充。
   源码接口见 `<BUNDLE_ROOT>/docs/TWO_SYSTEMS.md`。
2. **局部任务**（审阅、诊断、排版、修代码）：只读实际依赖，不初始化完整项目。任何情况下不虚构软件、求解器、期限或文件。
3. **完整建模或状态推进**：识别 `learning` / `competition` 模式、当前状态、缺失证据和回退条件；
   按 `<BUNDLE_ROOT>/references/routing-index.yaml` 加载最少 reference，并记录本轮读取清单。仓库维护先看 `<BUNDLE_ROOT>/docs/REPOSITORY_MAP.md`
   （portable bundle 没有时直接用 routing-index）。

| 阶段 / 需求 | Skill |
|---|---|
| 本科 A/B/C 选题与作者确认 | `$qimen-selection` |
| 读题、拆题、变量与基线 | `$qimen-analysis` |
| 数学抽象、结构发现、用户直觉共创 | `$qimen-insight` |
| 数据审查、模型与验证设计 | `$qimen-modeling` |
| 实现、运行、登记实验 | `$qimen-experiment` |
| 科学图规划、渲染与 QA | `$qimen-figure` |
| 正式论文内容、作者思考、Nature 协同 | `$qimen-argument` |
| 结果与 Claim 强度冻结后的表达建议（减少防御性重复、修复 underclaim、OLD / CONTROL / NEW 写作对照） | `$qimen-trust` |
| 论文检查 | `$qimen-review` |
| 冻结后打包交付 | `$qimen-delivery` |
| 排版、公式、编译与页面检查 | `$qimen-typesetter` |
| 教学、训练、复盘 | `$qimen-coach` |

源问题进入 `VALIDATED` 后，论文质量相关工作统一交 `$qimen-argument`；它只消费已登记结果，缺人工门禁时允许 Technical 稿但阻止 `PAPER_DRAFTED`。
预测、选题、优化、评价、统计的状态推进按 [references/domain-routing.md](domain-routing.md) 对应章节，其证据门槛保留；
统计细节按需读 `<BUNDLE_ROOT>/references/models/statistics.md`。

## 研究环还是常规流水线

`WHEN_RESEARCH_LOOP_ACTIVATES`（任一成立即可，不必用户点名 ResearchOrchestrator）：

- 用户给出数学直觉、结构、阈值、单调性、对称、不变量、路径依赖或反例；
- 高价值结构使 `USER_INSIGHT_REQUIRED` 为真；
- 已有两条实质不同的 rival 假设；
- 证据冲突、反常结果、模型升级/降级、判别实验或模型类未决；
- 模型状态为 `INCOMPLETE` / `CLOSURE_FAILED` / `DEGENERACY_INCONSISTENT` / `ASSUMPTION_UNBOUND`；
- 承重假设未绑定到数学；
- 图/论文 overlay 上出现 `UNSUPPORTED` 或 `REJECTED` Claim。

`WHEN_ROUTINE_PIPELINE_IS_ENOUGH`：

- 清洗数据、运行已知回归/预测/优化/评价配置、修代码、重跑已登记实验、生成标准图、格式化已冻结结果；
- 题型已确认、没有用户想法分叉、没有 rival 对、也没有闭环缺口。

教学/coach 且路由到 `USER_INSIGHT_REQUIRED` 时，`STOP_USER_REASONING_PATH` 由状态机派生为 true
并停止核心创新分叉；该字段是只读派生值，不得手工设置（唯一合法产生方式就是进入该状态，
见 `<BUNDLE_ROOT>/docs/contracts/state-contract.md`）。

常规情况直接走专业 Skill 或 `cumcm-lab <domain> run`。研究环的调度、回退和只读派生字段见
[references/research-overlay.md](research-overlay.md)；overlay 不是项目状态机，完成 overlay 不等于 `SUBMISSION_READY`。

## 何时停下问作者

新的正式模型或创新方向选择、改变解释的反常证据、选题确认，以及其他必须由作者作出的科学判断。
先准备候选、差别、证据和建议再问；只暂停依赖该决定的分支，文件整理、普通诊断、标准图和低风险代码继续。

## 比赛节奏、英文赛与历史题

- 国赛时间预算与落后时的取舍：[references/cumcm-72h-playbook.md](cumcm-72h-playbook.md)。
- 美赛（MCM/ICM）与国赛的差异、25 页与 Summary Sheet 等要求：[references/mcm-icm-english-path.md](mcm-icm-english-path.md)。
- 亚太赛（APMCM）英文赛路径、96 小时节奏、Summary Sheet 与 `apmcm.tex` 模板：[references/apmcm-english-path.md](apmcm-english-path.md)。
- 相似题与题型频率：CUMCM 历史索引用 `python <BUNDLE_ROOT>/scripts/search_cumcm_history.py`，沿 `evidence_paths` 读单题记录；
  选题和读题的多竞赛结构检索只用 `python <BUNDLE_ROOT>/scripts/find_similar_problems.py`（只读赛题结构，不打开论文或经验卡）。
  模型设计完成，或教学中学生已经写出自己的尝试之后，才用 `python <BUNDLE_ROOT>/scripts/show_experience_cards.py` 对照验证、敏感性与弱点。
  各 Skill 可读范围见 [references/competition-library.md](competition-library.md)。
  题库只提供历史结构证据，不写成当前能力、结果或获奖保证；索引缺失时继续分析当前题面并报告 `HISTORY_INDEX_UNAVAILABLE`。

## 完成标准

以本次请求和相关验证为边界；涉及状态推进、正式结果或论文交付时，状态、实验、结果清单和专业输出一致。
局部完成不等于阶段完成；失败、降级和未知最优性显式保留。
在当前连续任务的授权内继续下一步，不因 Skill 交接结束任务。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-router」调度。
