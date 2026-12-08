# 精修档：用户明说“精修/正式交付”时才启用

默认使用比赛轻量档，按根目录 AGENTS.md 和各 Skill 正文完成当前任务。
以下完整保留原工程细则；作者问答、三层稿、交接清单、状态推进与交付证明只在精修档按需启用。
四条质量底线及数据/实验硬规则在两档都适用。已有工具的实际校验不因档位而跳过；
比赛轻量档不调用要求全套材料的正式冻结入口，也不宣称已经通过正式交付认证。
本文件中的路径以仓库或安装包根目录为起点，不能按本文件所在目录拼接。

---

# QIMEN 工程规则

## 项目使命

帮助作者把大胆直觉、跨领域联想和不成熟假设发展成有明确条件、可检验后果和证据支持的模型与论文。QIMEN 支持数学建模竞赛和训练，thesis 支持工科与数学毕业论文；只承诺已经实现、实际运行并通过检查的能力。

## 核心目录

- `.agents/skills/`：任务入口、工作流与完成条件。
- `references/`：按需加载的建模、验证、论文与合规知识。
- `schemas/` 与 `templates/`：统一输入、状态、实验和结果契约。
- `scripts/`：初始化及确定性检查工具。
- `src/cumcm_lab/workflows/`：跨领域生命周期、证据、环境、产物和失败语义；不得反向依赖任何领域包。
- `src/cumcm_lab/schemas/`：Schema 版本识别和受控兼容入口。
- `src/cumcm_lab/paper_strategy/`：作者思考、主张/数字门禁、Nature 交接审计、内审和答辩；不得改变领域模型结果。
- `src/cumcm_lab/`：可安装的预测、优化、综合评价与统计推断闭环实现；不要把实验逻辑复制进 Skill。
- `tests/`：标准库 `unittest` 单元与集成测试。
- `evals/`：Skill 的最小规则评测。
- `workspace/`：本地私密赛题项目；初始化项目默认放在其子目录。

## 运行契约（Runtime Contracts）

以下契约是本仓库的唯一权威定义，Skill 与脚本只引用、不各自重写。任一契约门禁失败即不得发布。

- 资源与运行根：`docs/contracts/resource-contract.md`。所有位置用 `<REPO_ROOT>`/`<BUNDLE_ROOT>`/`<SKILL_ROOT>`/`<PROJECT_ROOT>`/`<WORKSPACE_ROOT>`/`<OUTPUT_ROOT>` 显式命名；根由 marker 解析，禁止 `../` 层数猜测与机器绝对路径；裸相对路径只表示 Skill 自身目录。
- 状态可写性：`docs/contracts/state-contract.md`。Skill 不得要求 agent 设置系统没有合法 writer 的状态或字段；派生状态只能由状态机产生。
- 交接契约：`docs/contracts/handoff-contract.md`。任何生产者（内部 Skill、Nature Skills 或其它外部 provider）只能通过通用 handoff manifest 交接，且必须经 `verify_handoff` 重跑 QIMEN state/trust/review/delivery 门禁；producer handoff 与 delivery 自己的 staging manifest 是两种不同产物，不得互相冒充。
- 能力与外部提供者：`docs/contracts/capability-providers.md`。QIMEN 必须可独立运行；外部能力不可用时返回 `UNAVAILABLE`/`PARTIAL`/`CONFLICT`/`NEEDS_HUMAN`/`INVALID_EVIDENCE`，不得崩溃或静默降级。
- 统一策略：`docs/contracts/policy-registry.md`。Skill 只引用统一策略，不各自定义冲突规则。
- 自动门禁：`python <BUNDLE_ROOT>/scripts/check_contracts.py` 运行全部运行时契约检查。

## 执行约定（CROSS_MODEL_SAFE）

- 仓库维护先按 `docs/REPOSITORY_MAP.md` 定位；建模任务再按 routing-index 读取当前领域。已在上下文且未变化的指令不重复加载；地图与磁盘矛盾、实际修改或失败依赖才扩大读取。
- Host 执行独立任务前记录 CURRENT_GOAL、CURRENT_BLOCKER、CHANGED_FILES、RELEVANT_DOMAIN、REQUIRED_EVIDENCE、FORBIDDEN_AREAS；按 `references/policies/host-context-selection.md` 先取 3–8 个高相关文件或片段。读取后给出 SUFFICIENT_CONTEXT；不足时列出具体 MISSING_CONTEXT 并只补检缺项，充足后停止加载。禁止默认加载完整历史、全仓库或“可能有用”的 P2/P3 报告。这是任务相关性检索，不是控制模型内部 attention。
- 已授权范围内持续完成检查、修改、相关验证、普通失败修复和报告。授权只在当前连续任务和同一交付目标内跨 Skill、阶段和工具交接有效，始终以用户最新指令为准；不得把历史任务授权扩展到新的任务、文件或操作类型。仅当范围、操作对象、不可逆性、外部副作用、权限边界或必须由作者决定的科学判断发生实质变化，或无法证明已有授权仍有效时重新确认；问题只针对新增或不明确部分。
- 复用可追溯的用户消息、作者输入和批准记录，核对对象、范围、条件及是否被后续指令撤销；不能仅因换 Skill、进入新阶段或记录文件缺失重新询问。允许在写入已获授权时忠实补录已有决定及来源，不代签、不杜撰时间、理由或作者原话；需要哈希绑定的批准仍须通过原有验证。
- 保留用户只读要求及所有科学门禁。需要确认时只暂停依赖该决定的分支，继续当前授权内且不依赖该决定的分析、基线、诊断、证据整理、验证和可逆准备。未决作者判断期间产生的相关候选成果必须保持 provisional/draft，不得进入正式冻结状态、正式 Claim、最终模型选择或 submission-ready 产物；只有有效作者确认后才可按原有科学与状态门禁晋级。下述所有“独立工作继续”均受此约束，不得以假设替代批准。
- 删除旧安装、不可逆或具有外部副作用的操作须有适用的明确授权；凭据、隐私、权限边界以及系统 sandbox / elevated approval 始终保留，任务授权不能替代系统审批。
- 保留 tracked、untracked、ignored 资产和历史实验；改 dirty 文件先读当前内容及 diff，仅提交本次 hunks。禁止整体 add、clean、hard reset、整体 restore/stash、rebase 或强推。
- 普通任务单 Agent；只有用户明确要求或独立子任务收益足以覆盖协调成本且已获授权时使用有限并发，不自动启动 swarm。
- 默认最终报告保留结论、改动文件、验证、重要风险、commit SHA 和简洁机器摘要；完整日志留在本地。研究交付仍需披露未解决警告内容、降级和未知性。
- 稳定 AGENTS、Skill descriptions、authority 与导航地图的顺序；新细节优先进入按需 references，不创建 prompt-cache 配置键。

## 宿主协作与中途修正

遵守宿主实际指令层级、能力和权限；在允许范围内，用户明确要求优先于 Skill 的工作建议。Skill 不配置模型、推理档位、异步工具或上下文压缩，不把提示词中的模型名当作配置成功。日常授权与作者采用仍按上面的执行约定处理。
作者给出新想法或纠正前提时，保留原话、已完成且仍有效的工作与决定；沿现有 Insight、Claim、实验依赖和项目 impact 记录定位受影响部分。旧证据或批准不再适用时保留历史并标记失效，不重建整套项目或重复询问未受影响的决定。
讨论允许开放解释；正文采用连贯学术中文；内部状态写进既有工作记录。恢复上下文先读取当前原始想法、有效决定、证据身份、未决问题与下一步依赖，缺哪项补哪项，不将压缩摘要当成事实源。
重要科学判断先准备具体候选、差别、支持/反对证据与建议，再交作者判断。常规推导、代码修复和候选正文修订在授权内完成；未决采用不阻塞完整基础答案和独立验证。能力或依赖缺失时记录失败命令、具体原因、受影响产物及可继续部分，不声称未调用工具已成功。

## 工作规则

- 先识别模式和状态，再读取 `references/routing-index.yaml` 所列的最少文件。
- 优先形成简单、可解释、可运行、可验证的基线；复杂化必须有可衡量理由。
- 优化任务先定义决策变量、目标、硬/软约束、单位和索引，再选择求解器；问题定义不得绑定某个求解器对象。
- 评价任务先定义对象、目的、指标来源、方向和输出是排序还是分级；不得默认串联熵权、TOPSIS、AHP、PCA 或模糊评价。
- 统计任务先定义研究对象、样本单位、变量角色/类型、独立或配对结构、分析目标和主要假设；不得看到“影响因素”就声称因果。
- 不通过反复删变量、换检验、改样本或选择性报告追求显著；统计显著不等于现实重要。
- 使用小写英文、数字、连字符命名 Skill；Python 使用类型提示、`pathlib` 和 `main()`。
- 新模型知识写入相应 reference，不无限扩充本文件或 Skill 正文。
- 公共层只抽取真正同构的生命周期机制；模型选择、基线适用性、领域验证门槛和论文语义留在领域层。
- 读取版本化文档前显式校验版本；允许的旧格式必须有文档化兼容路径，未知未来版本必须拒绝。
- 修改前读取目标文件当前内容及已有改动。用户明确要求编辑的文件可以在当前授权范围内正常修改；不得覆盖未知新改动、原始数据、冻结证据或历史实验。发现并发改动或冻结保护冲突时，仅暂停受影响写入并核对；普通编辑不因文件由用户创建而再次求批。
- 正式论文构建或推进 `PAPER_DRAFTED` 时，先复用有效作者输入，只为实际缺失项生成空白表单；H1、H3、H4、H5、H6 未完成时不得伪造回答或推进该状态。局部审阅、诊断和排版不因缺少整套表单而整体停工；未决判断相关产物遵守 provisional/draft 限制。Author 稿仍只由确认的作者输入构造且不得被后续工具覆盖。
- Nature 交接前锁定事实、数字、实验、引用、限制、作者观点和术语；返回内容必须先审计，新增数字、删限制、因果/最优性升级和作者观点变化不得静默进入 Refined。

## 数据、实验与结果

- 将 `data/raw/` 视为只读；派生数据写入 `interim/` 或 `processed/`。
- 每次真实运行创建新实验编号；失败运行也登记，不覆盖历史记录。
- 时间序列只能按时间顺序划分；特征、标准化与调参不得看到未来或测试数据。
- 未提供或可靠确认季节周期时，不启用季节模型。
- 优化解必须独立复核变量边界、整数性、硬约束和目标值；违反硬约束的解不得进入结果清单。
- 严格区分 `optimal`、`feasible`、`time_limit`、`infeasible` 与 `unbounded`；没有证明时不得声称全局最优。
- 运行前检测求解器与许可证。降级、跳过、gap、界和最优性未知必须进入实验记录。
- 综合评价必须有同预处理口径的等权基线；权重和、AHP 人工确认与一致性、方法对比和排名稳定性必须按实际方法验证。
- 不自动猜指标方向，不伪造问卷、专家判断矩阵或隶属度；客观赋权反映样本结构，不等于现实重要性。
- 统计连续结果使用均值/截距基线，二分类使用多数类基线，纯检验登记零差异基线；所有主要结论尽可能报告效应量和区间。
- 回归检查共线性、残差、异方差和影响点；Logistic 检查编码、类别不平衡、事件数、完全/准完全分离和校准。异常点不得自动删除。
- 多个统计检验先定义检验族并保留原始及校正 p 值；p 值不是原假设为真或结论正确的概率，不显著不等于完全无差异。
- 统计插补、缩放、变量筛选、正则化调参和阈值选择只能使用训练折；Bootstrap 固定种子并记录抽样单位。
- 将运行警告结构化登记，并冻结 `experiments/runs/<EXP>/warnings-snapshot.json`；未解决 `high` 警告必须阻止结果清单和 `VALIDATED`，不得只报告警告数量。
- 论文数字、图表、表格和结论以 `outputs/results-manifest.json` 为单一事实来源。
- 论文增强实验保留原模型 `source_experiment`，不得把写作实验登记为数学结果来源；Technical、Author、Refined、Claim Ledger、Nature 审计、质量评分和评审使用 Artifact Index v2 快照。
- 未运行不得写成“已运行”，未验证不得写成“已验证”。
- 不得绕过状态机；推进或回退必须记录原因、时间和证据。

## 隐私与合规

- 活跃赛题默认私密，不公开上传题目、数据、代码、论文或讨论。
- 不编造数据、结果、文献、官方规则、软件可用性或获奖概率。
- 不把综合得分、第一名或分级结果描述为脱离样本、权重和方法的绝对事实。
- 如实记录 AI 使用；规则不确定时标记“待核对”，并核对当年官方要求。
- 不提供规避检测、隐藏 AI 使用或冒充独立人工成果的方法。

## 检查命令

不要默认读全仓库或聊天历史。以下检查不替代实验、Evidence、Review、Trust 或冻结审计。

```bash
python scripts/check_structure.py
python scripts/check_dependencies.py
python scripts/validate_state.py --template
python scripts/validate_results.py --template
python scripts/run_evals.py
python -m unittest discover -s tests -v
python scripts/release_check.py --fast
```

实际项目使用 `python scripts/validate_state.py --project <project>` 和 `python scripts/validate_results.py --project <project>`。按风险选择检查：局部修改运行 targeted tests；跨模块接线/路由运行 targeted + integration；科学核心、authority 或共享契约变化扩大相关回归；发布/冻结时按 release gate 运行适当全套。纯指令边界调整运行结构、路由和引用检查及相关集成，不机械重开科学核心审计。通过后只因新改动、失败或未解决疑点扩大/重跑测试。

## 完成定义

按本次请求范围判断完成。局部审阅、单文件修改、安装验证和技术诊断，在约定输出与相关检查完成后可以结束，不强制初始化或推进完整论文流程；报告须区分本次已完成项、依赖用户的阻塞项与未评估范围，不把局部完成写成阶段或项目完成。

完整论文、正式交付或状态推进仍须满足对应的结构、元数据、状态、模板、实验追踪、论文溯源、合规和检查门禁。未决作者判断相关成果保持 provisional/draft，只有有效确认且原有门禁通过才可晋级。不得把 TODO、未运行代码或知识清单描述为完整能力。

## Fast Draft 可选调度

仅用户明确要求极速成稿、边跑边写或先出完整候选稿时启用；普通写作不自动进入。
Fast Draft 里程碑仅为调度视图，不写正式状态。argument 是候选科学内容唯一写入者；
experiment、figure、review、typesetter 只写职责内产物。当前连续任务和同一交付目标内
复用有效授权，以最新指令为准；新科学判断与权限变化仍须适用批准。
只有启用时读取 `references/paper/fast-draft.md`。候选、预览与 handoff 均不替代
Claim、实验、Artifact、作者确认、delivery 或提交门禁，不授权后台任务或多 Agent。
