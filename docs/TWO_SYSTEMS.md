# QIMEN 与 thesis：源码调用

两套工作流共用 canonical 仓库，互不冒充项目状态。没有安装步骤。本地 Python 需有既有依赖；缺依赖报告不可用，不自动安装。

## 入口

在 PowerShell 进入当前源码根目录（含 pyproject.toml），将下方 <项目目录> 替换成源码外的新可写目录：

```powershell
$env:PYTHONPATH=(Join-Path (Get-Location) 'src')
$env:PYTHONDONTWRITEBYTECODE='1'
python -m cumcm_lab.qimen_cli project init --project "<项目目录>/my-model" --mode competition
python -m cumcm_lab.qimen_cli project build --project "<项目目录>/my-model"
python -m cumcm_lab.qimen_cli project status --project "<项目目录>/my-model"
python -m cumcm_lab.thesis init --project "<项目目录>/my-thesis" --type mathematics
python -m cumcm_lab.thesis build --project "<项目目录>/my-thesis"
python -m cumcm_lab.thesis status --project "<项目目录>/my-thesis"
```

`--type engineering` 创建工科项目，QIMEN 的 `--mode training` 创建训练项目。先填写各自 `materials.json`，再 build。
也可用根目录 `qimen-source.cmd` / `thesis-source.cmd`。现有 `qimen paper build/prepare/enhance` 和 prediction/optimization/evaluation/statistics/competition 等命令保留。
`pyproject.toml` 注册独立 thesis console entry，但本轮不安装；已安装的旧命令不会自动获得这些源码变化。

## QIMEN 中断续跑

两个源码入口共用已有检查点，显式指定原运行编号：

```powershell
python -m cumcm_lab.qimen_cli project build --project "<项目目录>/my-model" --resume --run-id "run-001"
python -m cumcm_lab.qimen_cli paper build --project "<项目目录>/my-model" --resume --run-id "run-001"
```

`project build` 重读项目当前 materials；`paper build` 省略 `--pack` 时恢复运行中的冻结材料，显式提供 `--pack` 则比较其内容。两者都检查已登记源文件和完成步骤的产物；材料或数据变化须重审并另建运行，原成果保留。恢复已完成的步骤，不重复计算；中断步骤重新执行，不支持求解器任意位置续算。

需要补充已有待决事项的批准时，两入口接受 `--approve step_id=reference`，例如真实交付决定的记录引用；系统不会自动提供批准。原运行中的有效批准继续保留。`--resume` 必须有 `--run-id`，项目的 `init/status` 不接受续跑或批准参数。续跑时不接受同时给出 `--insight` 与 `--insight-text`、缺失的原话文件、空原话或新的 `--existing-paper`。

构建返回码：完成为 0；BLOCKED、NEEDS_HUMAN 等未完成运行为 1；续跑参数、缺失文件或来源变化为 2。JSON 保留实际状态和停止原因。`project status` 继续只读查看成果和核验时效。

## 各自状态与目录

| | QIMEN | thesis |
|---|---|---|
| 定位 | 数模竞赛、训练、逐问计算与论述 | 工科/数学毕业论文、研究问题及章节依赖 |
| 入口配置 | qimen-project.json、config/qimen-system.json | thesis-project.json、config/thesis.json |
| 材料 | materials.json；题目小问、思想与计算证据 | materials.json；研究性质、定义或需求、思想与证据 |
| 运行 | 既有 paper-run/、既有科学项目状态 | thesis-runs/<id>/，thesis-state.json，thesis-history/ |
| 组织 | 原有模型、实验、逐问 Claim、竞赛交付门禁 | 工科设计/实现/验证；数学定义/命题/证明，不强制实验 |
| 完成 | 既有 author/review/delivery；无自动提交 | 局部内容、完整稿审查、学校格式、作者交付分别记录 |

初始化拒绝覆盖已有目录；运行编号冲突拒绝覆盖。两套入口拒绝混用 thesis 项目或 pack，项目输出不得位于源码中。修订生成新 run。`build --sections <旧稿sections.json>` 消费作者修改和原溯源；不会偷偷更新旧核验或把作者稿重建覆盖。

thesis 产物：`paper/candidate.md`、`sections.json`、`main.tex`、可用时的 `final.docx`/PDF，`reviews/scientific.json`、`impact.json`、`evidence-snapshot.json`。原话在 `inputs/`，内部状态在工作记录。`--no-render` 仅制作候选正文，不假装导出成功。

`status` 重核当前科学依赖、已有采用和文稿审查；更改前提/结果时报告影响的 Claim、章节与图表。正式交付还需真实 `reviews/manuscript-review.json`、`format-review.json`、`delivery-approval.json`。当前待审对象在 `delivery-subjects.json`；记录必须含 schema_version=1、source=USER_ORIGINAL、identity、response、decision=ACCEPT、subject_sha256 和空 unresolved。系统不生成这些答复。`stage` 仅在全部门禁满足后登记交付 manifest，不提交到学校或外部平台。

## 最少材料与常规推进

QIMEN：题目正文/小问、数据及单位约束、作者已有想法（没有可明示）、已有代码/结果、竞赛交付要求。
数学 thesis：工作题目、研究问题、定义/记号、前提/适用域、已有命题与证明草稿、参考来源及作者已决定的取舍。
工科 thesis：工作题目、研究问题、需求/约束、候选和设计依据、设计或实现材料、数据与实际验证记录。
学校格式可后补；未提供不妨碍草稿，却不能宣称学校格式已达标。空模板不包含任何虚构论文或作者批准。

`formalization` 的 definitions、design_basis、objective_function、parameters、computational_convention、implementation 分别进入相应章节；不能用数字替代计算口径。数值结构支持 value/unit/scope/sample/sample_size/comparison/uncertainty/interval/confidence_level/source。

```powershell
python -m cumcm_lab.thesis derive --expression '(x+1)**2' --variable x
```

该入口使用既有 SymPy 完成实多项式展开和逐项求导，不使用 eval，不推断模型适用性或作者采用。`materials.json` 的 `derivation_requests` 可含 expression/variable；build 会自动整理到 `derivations/routine.json`，不把结果自动升格为论文主命题。其他非平凡证明仍需按步骤推进，具体缺口保留。

## 公共核验及审查记录

仍使用 idea_argument_trace、scientific_checks、experiment_records、formula_implementation_trace、章节来源记录；没有第二套 Claim 权威。

- `problem_facts` 的 conditions/constraints/units/assumptions/domain/objectives/objects/variables/requirements 纳入科学上下文。列表条目可用 claim_ids/question_ids 限定影响，Claim 的 problem_fact_refs 可显式指向事实路径。没有明确依赖时保守绑定科学字段。title、背景和格式编辑不作废全部结果。改版后的旧回执需重新建立科学绑定，不能通过更新快照假装复核。
- 证明使用现有 scientific_checks 中 HUMAN_PROOF_REVIEW；复杂忠实改写用 HUMAN_REWRITE_REVIEW。均绑定当前 Claim、条件和完整内容。命题证明还有 proof_version；改写还绑定实际全文单元、章节、比较对象及条件。
- 使用 `review-subject --pack <pack> --claim C1 --kind proof` 获取待审对象，不生成 ACCEPT。`--kind rewrite --unit <unit.json>` 对应 sections.json 的单个 `_content_provenance` 单元。审查记录必须由真实人类审查者提供。
- 审查 JSON 含 schema_version=1、subject_sha256、method=HUMAN_REVIEW、reviewer（kind=HUMAN、identity、source）、response、decision、unresolved 及 obligations。证明 obligations 包含 premises/steps/domain/counterexamples；改写包含 meaning/conditions/comparison/quantifiers/causality/significance/optimality/numbers_units_sources。每项有 passed 和具体 reason。自报 VERIFIED、一次模型判断或数字一致不能替代该记录。此机制记录来源，不提供身份认证。
- `attach-review --pack <pack> --claim C1 --kind proof --review <report.json> --output <新pack.json>` 验证并附加引用，不修改原 pack 或采用状态。将新 pack 设为项目配置的 pack，或由作者合并到 materials.json。先在 Claim 的 required_evidence 声明稳定审查 ID，再生成待审对象。默认 ID 为 `REVIEW-HUMAN_PROOF_REVIEW-C1`（将 C1 换为实际 Claim），也可在审查文件中显式提供 check_id；版本变化使用新 ID。这样不会在审查后改变其证据依赖。已有有效记录可直接复用。
- 复杂改写放在 trace.realizations.abstract / conclusion 等章节键，或通过带来源的 sections 编辑。数字、单位、公式、引用身份仍严格检查；没有有效审查时不自动替换。摘要提炼问题和关键答案，结果给证据与比较，结论说明意义和边界；缺相应材料时不杜撰不同表达。
- 非 B 稳健性读取 sensitivity.rows。每行含 selection_id、claim_id、experiment_id、result、scope、comparison、baseline_inputs、scenario_inputs、inputs_changed、check_ids、baseline_check_ids、context_sha256。实验必须实际完成并记录 inputs，基线/扰动数值回执和当前科学上下文须相符，覆盖所有 selected。不能只交结果数字或自报 VERIFIED。缺失/无效记录留在 NOT_RUN/INVALID_EVIDENCE/PARTIAL，不删除必要检查。
- 候选 source 保留 USER_ORIGINAL/USER_CHATGPT_FORMALIZATION/AI_SUPPLEMENT 等来源；NOT_EVALUATED 是待比较，NOT_ADOPTED/TESTED_REJECTED 只用于说明取舍。否决分支不重新作为建议。

## 学校模板与导出

`school_format.docx_template` 指定实际 DOCX 样式/页眉页脚模板，正文附加到模板，支持完整 run 内的 `{{TITLE}}` 替换。`school_format.latex_template` 指定含 `{{TITLE}}`、`{{BODY}}` 的完整 TeX 模板（含 document 环境）。相对路径以材料 pack 所在目录为基准。`school_format.requirements` 保留学校要求。

未配置时使用独立通用毕业论文 TeX 模板，不复用竞赛前言或标题。复用现有 Markdown 转换、Word 输出和 LaTeX 编译器；编译器不可用则报告，不自动安装。模板配置成功不是学校格式通过；真实格式审查绑定模板字节和输出文件。Docx 公式表示和具体复杂学校封面仍需检查，不宣称全模板兼容。

## Nature 的继承接入

```powershell
python -m cumcm_lab.thesis nature-status
python -m cumcm_lab.thesis nature-handoff --project "<项目目录>/my-thesis" --capability writing.polish
python -m cumcm_lab.thesis nature-import --project "<项目目录>/my-thesis" --handoff <ID> --result <returned-sections.json>
```

复用 runtime/nature_discovery、contracts/nature_provider、paper_strategy/nature_adapter 和 revision_audit；QIMEN 现有 nature-handoff/import-nature-result 及 nature_revision 不移除。新增 writing.compose 映射到已有 nature-writing。可用能力还包括 literature.search / read-paper / verify-citation、figure.style-transfer、statistics.reporting-audit、review.mock-peer-review。

Nature 是声明式 Skill，不是一个可假装执行的 Python API。nature-status 只发现；nature-handoff 锁定输入、返回路径和上下文，由当前宿主读取已发现的 SKILL.md 执行。宿主必须记录真实调用；缺能力继续独立工作。不会改安装/cache/原始 Skill。

写作返回使用 source-bound sections JSON，先过现有数字/边界/作者观点返回审查，再叠加公共 Claim/语义审查，仅产生独立 Refined 候选，不覆盖作者稿、不自动交付。其他材料通过 `nature-import --metadata <metadata.json>`：records/claims/artifacts/human_review 使用既有 producer handoff 契约、run 相对路径及证据身份，再调用 verify_handoff；保留原输出与候选证据，不直接并入科学事实。检索新增引用需要核验后才可登记；绘图返回不能新增未登记数据。

学校格式、学科和作者要求优先，不强迫 Nature 期刊体例或检索来源限制。普通论文审稿和润色不是证明审查。没有真实材料和宿主调用回执时，不记录 actual_call=SUCCESS。

## 材料与协作接入

两套入口沿用各自的 `materials.json`、项目状态和 build/review 路径。宿主从作者已给材料整理下面的可选信息，作者不用填写新表；没有专业材料时只保留待确认问题。

- `idea_argument_trace` 保留原始想法和作者决定，在同一候选中补充 `premises`、`formalization`、`derivation`、`counterexample`、`selection_reason`、`validation_plan` 与 `failure_or_limit`。现有章节合同的 `exploration` 是这些材料的派生视图，不是新证据台账，也不自动判定创新。
- 专业材料仍放在已有项目材料中，如 `author_instructions`、`research_materials`、`literature` 或 `problem_source`。把原文摘录、来源名称和位置保存清楚；文件引用使用含绝对 `path` 的记录，随内容计算哈希。来源定位成功不代表行业事实核验成功。
- `problem_facts.requirements` 可以保留旧格式；需要专业解释进入成稿时，使用含 `text`、`source_ref` 和 `application` 的记录。`source_ref` 是指向上述现有材料的 JSON pointer，如 `/author_instructions/0`。`application` 按需提供 `problem`、`analysis`、`assumptions`、`experiment_design`、`results` 的解释；不要求填满。解释须说明具体改变了什么，不能只换行业名称。来源不明会进入现有审查 findings，不能靠写出解释获得科学通过。
- `claim_ids` / `question_ids` 或原有 `problem_fact_refs` 将条件关联到受影响的 Claim。来源和应用内容进入既有证据快照及章节合同；修改后重新 build，旧稿不能沿用过期合同。复杂改写进入现有返回审查，精确文字变化可能触发 `CONTEXT_APPLICATION_REVIEW_REQUIRED`，这不是语义等价已被否定。

例如，作者明确给出“控制器一次只能选择关或开”，保存这句原文，再在 requirements 中关联该来源。方案解释应比较连续控制量与二值变量，假设说明离散动作，验证设计检查松弛解是否可实施；没有实测数据时，结果解释只能说明待核验的适用范围，不能声称控制效果改善。此例是自拟教学条件，不代表行业标准。

跨入口复用时，保留原 Claim 标识、原始结论和证据引用，在当前材料中列出新增的专业前提及判别验证；先检查这些前提是否仍成立。不要把来源材料或旧场景的 VERIFIED 字样当作当前验证，当前 Claim context 与独立审查仍须匹配。不同项目仍各自维护原有记录，不建立同步台账。若原结论不适用，保留原结论，把针对新场景的修正另列候选，不改写原证据。

宿主先保证基础答案与必要验证完整，再从关键结构、异常、可放松假设、常规方法的不足和候选差异中发展值得推进的方向。章节合同只提供材料、来源和缺项；宿主须据此写出自然连贯的论述、解释公式与现实对象的联系，并整篇统稿。程序组装稿不等于完成论文；论文的因果、最优性、创新和专业有效性仍由原审查门禁约束。QIMEN 可独立完成数模论文，thesis 可独立比较本专业方案。


## 题面转模型 Agent（宿主协作）

`modeling run` 把原始题面、数据、声明式模型、独立 AI 语义审阅和领域计算纳入同一次可续接运行。当前支持单变量时间序列预测及单目标线性/混合整数优化；计算复用现有预测、优化 Agent 的基线与独立数值核验。它仍需要当前宿主模型读取题面并填写回执，Python 入口没有内置未配置的模型服务。

原始文件须在项目目录内。第一次调用建立请求及检查点：

```powershell
python -m cumcm_lab.qimen_cli modeling run --project <项目目录> --problem <项目目录>/problem.md --data <项目目录>/data/raw/input.csv --run-id problem-1
```

返回 `WAITING_INPUT` 和 `next_request`，宿主读取请求指定的原始材料和现有领域配置格式，生成 `model-response.json`。候选须包含题目/数据引用、实际模型字段对应、业务输出映射、假设及未解决问题；缺少影响答案的业务信息时应列入 `unresolved_questions`，运行停在 `NEEDS_HUMAN`，不能猜参数。

```powershell
python -m cumcm_lab.qimen_cli modeling run --project <项目目录> --run-id problem-1 --resume --model-response <回执路径>
```

候选校验后产生 `review-request.json`。另一个真实审阅者读取原始题面、数据和候选配置，检查变量类型、单位、目标、约束方向、时序、预测划分和业务问题覆盖，再提供绑定候选摘要的 `review-response.json`。审阅者身份记录并不提供认证；AI 审阅不是人工批准。

```powershell
python -m cumcm_lab.qimen_cli modeling run --project <项目目录> --run-id problem-1 --resume --review-response <审阅回执路径>
```

接受的审阅触发正式领域 Agent；模型、审阅、计算分别有计划步骤和执行记录。来源 hash 与精确引文检验材料身份及版本，不能单独证明模型与题意等价。计算验证针对接受的模型，仍需独立语义审阅发现漏约束。优化公开扰动须作为新输入、新运行执行，现有领域 Agent 的 deferred scenario 不能算已完成情景分析。若扰动使题定旧基线不可行，优化 Agent 先保存 `configured-baseline-result.json`，记录原方案全部取值和违约情况，原算术成本不进入有效对照。随后仅把原模型目标替换为零，保持变量、整数性、边界和硬约束，进行一次受求解器时限约束的可行性求解。通过独立核验后，初始方案记为 `feasibility_initialization`，按原目标重算成本，清除原目标最优性、界和 gap；原始零目标求解回执及两份模型保存在 `baseline-recovery.json`。候选阶段复用已核验的初始点，再求解原目标，并与这个可行对照比较。旧方案和恢复证据均纳入实验产物核验；续跑不重做已通过恢复。未取得可行点时保留原始求解状态和失败证据，不放松原题条件。只有经下述独立证书核验的不可行性可作为已完成的科学判断；其他情况停止。这个初始点是继续求解所需的有效对照，不能替代题目要求的旧方案历史记录，也不代表简单启发式算法的性能。当前 SciPy 接口不接收该点作为数值 warm start；它用于流程初始化、独立对照与候选失败后的已有证据回退。

运行记录在 `experiments/modeling-runs/<run-id>/`；子领域运行在 `experiments/agent-runs/`，实验在 `experiments/runs/`。续跑复用已通过步骤；无新回执时保持等待，不轮询模型。原始材料或已接受回执变化会拒绝续用旧结果。`REVISE` 保留审阅并停待修订，修改后的候选使用新运行编号，不覆盖旧证据。

退出码：全部步骤完成为 0；等待宿主、缺信息待决或未完成为 1；来源不符、回执格式错误等配置问题为 2。`--max-invocations` 限制外层运行器调用次数（含发出宿主请求），不是 LLM token 配额；运行器在能力调用之间检查时间，单次求解器另受领域配置限制。


### 派生业务量与不可行科学结论

优化回执的 `business_outputs` 可声明 `linear_expression`，包括 `coefficients` 和可选 `constant`。它仅引用该项已绑定的模型变量，数值必须有限；不执行代码。最终报告计算实际值并列出组成变量，机器结果保存为 `business-output-values.json`，连同原求解回执来源 hash 纳入答案清单和续跑检查。

若零目标可行性求解返回不可行，Agent 可在初始化剩余时间内至多调用一次 LP 生成 Farkas 候选。数值算法仅提出非负乘子；独立验证器从原始配置重新构造全部硬约束、等式两侧和变量界，用精确有理数确认所有变量系数抵消、右端严格为负，才登记 `scientific-verdict.json`。仅整数性导致的无解可能没有此类证书；证书缺失、限时或验证失败时保留标准不可行状态并停止，不冒称已完成证明。

已认证不可行运行可 `COMPLETED`，其 `scientific_outcome=infeasible`、`solution_adopted=false`、`domain_result_adopted=false`、`baseline_available=false`。这表示可行性判断完成，没有合法方案、原目标最优值或可行初始化。旧方案的取值、全部违约和算术费用继续保留；结果清单及论文采用状态不更新为有效优化方案。候选阶段复用该证书，不再求原目标；完成续跑不新增实验。`computation_calls` 分别记录可行性求解、原目标求解和不可行证书诊断调用。

## 同口径消融总表、主张分级与自写机理/仿真独立验算

针对论文写作中的同口径对比表格、主张分级（摘要强主张 vs 正文受限主张 vs 降级/淘汰支路）及逐问五步论证主线，可直接从 `project-pack.json`（或 `materials.json`）生成结构化汇总：

```powershell
python -m cumcm_lab.qimen_cli paper summary-table --pack <pack.json> --output <summary-table.json>
```

- `ablation_table`：自动配对同小问下的 `baseline`、`ablation` 与已采用主方法（`selected=True`），强校验 `split_protocol` / `sample_size` / `evaluation_scope` 是否一致，输出 Markdown 与 LaTeX `booktabs` 三线表（含相对基线变化量、百分比与最大硬约束违约量）。协议不一致的记录会被显式隔离到 `protocol_mismatches`，禁止混入同一对比表。
- `claim_tiers`：结合 `audit_paper_pack` 的保真度审查结果，将全部 Claim 自动划分为 `TIER_1_HEADLINE`（零阻塞、含同口径基线对照与敏感度证据，可进摘要）、`TIER_2_BOUNDED_BODY`（证据链闭合但缺基线或敏感度，仅限正文受限陈述）与 `TIER_3_DOWNGRADED_OR_REJECTED`（证据未闭环或已否决，禁止写成正式结论）。
- `question_spine`：按小问聚合“问题重述与边界 → 核心假设与记号 → 建模结构与形式化 → 求解、基线与敏感度验证 → 定量结论与适用边界”五步论证骨架。
- 自写 ODE/PDE、几何物理或离散事件仿真模型可使用 `cumcm_lab.paper_agent.fidelity.run_mechanism_verification_suite` 执行多算例独立验算（极小算例/解析退化极限核对、守恒量/不变量残差核对、硬约束违约量核对及同输入基线重算），直接产出符合 `audit_paper_pack` 要求的 `scientific_checks` 证据回执。
