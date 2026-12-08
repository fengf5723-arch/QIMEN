# Competition Fast Draft / 赛中极速成稿

仅用户明确要求“极速成稿 / 边跑边写 / 先出完整候选稿”时使用。普通论文请求不自动启用。
授权限当前连续任务和同一交付目标，以最新指令为准。没有后台监听、默认多 Agent、
自动实验重跑、安装工具或外部提交。当前策略不是正式状态，也不改变 H/Claim/Artifact 门禁。

## 角色与优先级

- argument 唯一写候选正文；experiment 只登记真实运行；figure 写图与合同；review 写 findings；
  typesetter 装配预览。工具接口不构成操作系统级角色认证，调用者必须保持这项职责约束。
- 先 Q1–Qn 全部答题、承重公式、核心结果、必要科学验证、数字一致、必要图表、摘要结论、
  参考文献、附录与编译。非关键美化、额外实验、高级表达后置；必要验证不可降为可选。
- 未决作者判断只阻塞依赖分支。相关内容保持 provisional；新的解释、最优性、模型或创新
  判断由作者决定，不能仅换数值后恢复正式采用。

## 候选契约与命令

`scripts/manage_fast_draft.py <action> --project <project> --draft <id> --revision <n> --input <json>`。
actions: create / plan-update / apply-update / check / check-handoff / verify-handoff / performance / event。
共享资源从 BUNDLE_ROOT 解析，项目与产物在用户项目内；不用固定本机路径。

create 输入：`request` 包含 explicit_fast_draft=true、可追溯 instruction_ref、task_scope；
`question_ids` 来自实际题目。保存这些字段不制造授权。完整骨架自动生成，不等待所有实验。
`activation` 是闭集：只允许这三个键，多传其它键由 create 直接拒绝
（`UNKNOWN_ACTIVATION_KEY:<key>`）且不创建任何目录，schema 同样 additionalProperties=false；
`instruction_ref`/`task_scope` 必须是非空字符串。CLI 把 schema 违规转成稳定失败码
`SCHEMA_VALIDATION_FAILED`（附 `schema_location`）并返回退出码 1，不输出裸栈。
数据定义见 `schemas/paper-draft-index.schema.json`，schema_version=1；未知版本拒绝。

每个 block_id 稳定不随排序改变，保存角色、内容 SHA256、显式证据依赖和 block 依赖。
状态仅 placeholder / provisional / resolved / stale / conflict；resolved 不等于 verified。
`{{PH:id}}` 必须登记，缺内容不可用零、估计百分比或假图替代。`{{NUM:id}}` 是逐处数字绑定；
每个结果数字绑定源实验快照、JSON Pointer、Claim 和显示规则（如 .4f）。题面/公式常数、
参考年份可用 document_constant，绑定 JSON 来源、pointer、类别和显示规则；只适用于
method/symbols/problem/references/appendix，不可伪装结果。常数来源仍须语义审查。
`{{RES:id}}` 绑定图或受控文本资源哈希。表格优先作为 block 内 tabular，以便逐格绑定数字。
正式候选的 figure 资源还须 figure_spec 文件引用；复用原有 FigureSpec/源哈希验证，并核对
render.outputs 中的实际图路径和 SHA256，qa_fail 不可通过。该检查不替代真实纸面 QA。

plan-update 输入 dependencies 映射（question_id/source_experiment/json_pointer）和本次 blocks。
必须是当前可消费的实际终态实验、成功 Artifact v2、原有结果和语义检查通过；源值消费
不可变实验清单快照。不将最新文件自动当成正式结果；没有快照不能以 validator 的 SKIP 当成功。
计划只输出影响闭包，不改正文。argument 用 apply-update 输入 plan、replacements、可选 resources。
replacement 包含 base_sha256/content 及必要 block 元数据；只能改计划内 block。
证据变化使依赖解释 stale；独立内容继续。无关 block 字节不变。相同计划与内容重复应用幂等。
stale 的解释/摘要/结论/方法恢复 resolved 时必须提供实际 review_ref，绑定新的 content_sha256、
dependency_sha256 与 author_scope_valid，且重新核验原有作者门禁；不能仅改状态字段。
当领域 runner 已有 render_paper 输出选项时，边跑边写可将它设为 false，让 argument 在
实验终态后更新论文；这只关闭 runner 自动片段生成，不关闭结果、科学验证或 Artifact 检查。
旧 revision、旧计划、用户新改动冲突时拒绝写入并报告，不覆盖文件。

修订位于 `paper/candidates/<id>/revisions/rNNNN/`。每次新修订不可覆盖；draft-index.json
最后写入作为完整标记。中断的无索引目录不加载；后续修订跳过已占用编号，保留诊断资产。
第一版保留固定骨架，不提供任意块删除和复杂 Word/LaTeX 工程导入，避免删掉必答项清零。

## 实际预览

调用 `.agents/skills/qimen-typesetter/scripts/preview_fast_draft.py --project <project>
--draft <id> --revision <n>`；可显式提供本机 `--xelatex <executable>`。
只探测现有运行时，不安装、不联网。受控 TeX 宏与资源清单之外的输入拒绝自动认证。
预览用独立快照、关闭 shell escape，每页 DRAFT / NOT FOR SUBMISSION；placeholder 可见。
实际编译两遍，用已安装 Poppler 读取 PDF 并验证标识。记录日志、源/PDF 哈希、页数。
页面视觉 QA 由 typesetter 检查实际页面，不能把编译通过当作纸面 QA。
缺工具/编译失败/不可读 PDF 均报告失败；旧预览只对应旧 revision。

### milestone 的权威来源

只有一个 milestone 字段语义，权威来源是**不可变 draft-index**，由索引内容决定，不看调用者意图：

- `FAST_DRAFT_OPEN`：该 revision 未登记任何证据依赖（骨架或纯正文修订）。
- `RESULTS_BACKFILL`：该 revision 索引里带有真实消费过的证据依赖（经 plan-update 的
  终态实验/Artifact/结果校验后才写入）。

索引**不能**声明预览完成：`COMPLETE_PREVIEW_DRAFT` 不是索引 milestone。预览完成由预览报告
拥有，报告里的 `milestone` 是它所编译 revision 的索引 milestone 原值，另有
`preview_status: COMPLETE_PREVIEW_DRAFT`（或失败时的 `PREVIEW_FAILED`）与
`milestone_authority: paper-draft-index`，因此报告与索引不会各说一套。
`submission_ready` 始终 false，即使编译成功。

## 正式出口与不可变验证链

check 要求所有必答块存在，placeholder/provisional/stale/conflict 清零，逐处数字和依赖
有效。受控格式以外、图内文字及任意自然语言的真实性不能只靠正则证明，仍需 review。

### validation passed 不等于 submission ready

`check` 的报告显式给出证据覆盖，而不是只给一个布尔值：

- `evidence_dependency_count`：索引里登记的证据依赖数；
- `dependencies_checked`：本次真正重新校验并消费成功的依赖数；
- `dependencies_referenced_by_blocks` / `dependencies_declared_not_referenced`；
- `evidence_identities_consumed`、`number_bindings_checked`、`blocks_with_evidence_dependencies`；
- `evidence_scope`：`NO_DEPENDENCIES_DECLARED`（零依赖，passed 只断言受控文本/资源/骨架规则成立，
  **不是证据充分**）、`DECLARED_DEPENDENCIES_CONSUMED`（声明的依赖全部被块引用并消费）、
  `DECLARED_DEPENDENCIES_INCOMPLETE`（有声明依赖未被引用或未消费成功）；
- `verification_coverage.executed` / `not_executed_here`：本次实际执行的检查与**未执行**的检查；
- `submission_ready` 恒为 false，并附 `submission_ready_basis` 说明编译、逐页标识、纸面 QA 与
  delivery 批准都不在这里判定。

零依赖是合法场景（例如全部为受控文本的候选稿），因此不新增门禁阻止它；但 CLI 在该情况下向
stderr 打印 `[NOTICE] evidence_scope=NO_DEPENDENCIES_DECLARED …`，退出码仍忠实反映 passed。
handoff 也会在 `uncertainties` 里写明“未声明证据依赖时 passed 不代表证据充分”。
review 报告绑定 assembled_sha256、resources（三字段路径/大小/SHA256列表）、checked_blocks、
semantic_review_passed 和 blocking；必须来自实际审查，不允许工具自填假通过。

check-handoff 输入 review_ref（三字段文件引用）与可选既有 approval_refs。它重新执行
适用的现有实验/Artifact、结果、Claim、数字与作者门禁；不初始化正式稿或填作者回答。
原有正式准备未完成就失败。已有 formal 科学稿与 candidate 的检查不能互相冒充；review
必须检查实际 candidate，后续正式批准必须绑定实际 assembled content 和资源。

handoffs/<handoff_id>/ 下保存：

- handoff-manifest.json（通用 Handoff Contract 文档，字段见 `docs/contracts/handoff-contract.md`）
- candidate-check-report.json
- creation-verification-record.json
- verifications/<verification_id>.json

fast-draft 是 Handoff Contract 的第一个 producer：producer=`qimen-fast-draft`、
capability=`fast-draft.candidate`，通用字段（task_id/claims/evidence/artifacts/assumptions/
uncertainties/verification_status/human_review_required/human_review/producer_payload/
generation_record）在顶层，fast-draft 专属字段（draft_id/revision/draft_index/
assembled_content/resources/author_approval_refs/review_ref/candidate_check_report/
creation_verification_record/check_scope）全部在 `producer_payload` 内；
`handoff_id` 只允许 `handoff-<hex>`，manifest 只能位于
`paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json`。
manifest 绑定 draft_id/revision、索引、正文、资源、候选报告、创建检查、实验/Artifact/
Claim/作者证据及实际范围。创建记录不被后续消费验证覆盖。每次 verify-handoff 新建唯一记录，
包括失败记录，不改 manifest 或历史。传入实际消费的正文与资源 actual_inputs，逐项匹配。
正文/资源/证据/批准变更或批准集合变化使旧 handoff 失效；复验原门禁以识别撤销/失效。
第一版对 formal evidence 目录保守绑定，可能因新增相关证据要求重建 handoff，不静默假定兼容。
新正式批准必须新建 handoff_id 纳入，再供 delivery 使用。handoff 不等于批准、正式状态或
submission-ready。正式 delivery 保留全部原有批准和冻结哈希检查；最终 PDF 还须实际生成和 QA。

## 跳过、未执行与通过

报告与测试输出必须能区分**通过 / 跳过 / 未执行**，跳过永远不是通过：

- `check`（validate_candidate）只执行受控文本、骨架、资源哈希、依赖引用与数字/Claim 绑定；
  它**不**编译 TeX，`verification_coverage.not_executed_here` 明确列出未执行的检查。
- 真实编译与逐页 `DRAFT / NOT FOR SUBMISSION` 校验由预览脚本执行，需要本机 XeLaTeX 与
  Poppler（`pdfinfo`/`pdftotext`）。缺工具时报 `PREVIEW_TOOL_UNAVAILABLE` /
  `PREVIEW_PDF_INSPECTOR_UNAVAILABLE`，不产生任何“通过”。
- `tests/test_fast_draft_integration.py` 的真实预览用例依赖 `QIMEN_TEST_XELATEX`：
  默认环境（未设置该变量）时该用例 `skipTest`，并打印
  `[SKIPPED / NOT PASSED] …UNEXECUTED (NOT_EVALUATED)…`；设置该变量后同一用例真实编译并
  打印 `[PASS]`。因此默认环境下“逐页标识验证未执行”，其含义是 **NOT_EVALUATED**，
  既不是失败也不是通过。
- 页面视觉 QA、语义/新颖性审查、独立 Agent 行为评测都是独立步骤；没有它们时保持
  NOT_EVALUATED / REQUIRED_SEPARATELY，不用脚本执行冒充人工或独立验收。

## 性能基线与完整性

telemetry/events.jsonl 追加实际事件，performance 生成独立版本报告。不给人为速度阈值。
记录主线可写→完整预览、可消费证据→回填且新预览、最后关键结果→有效 handoff，及修改块数、
无关块 hash 保持率。缺起点为 INCOMPLETE/UNKNOWN，不补造历史时刻；同进程用单调时钟，
跨会话用 UTC 且披露口径。最后关键结果的时间须有证据，不因删除必要结果提前计时。
外部 event 只允许 direction_writable / last_critical_result_consumable / approval_audit_complete。
前两者携带 evidence_ref；approval_audit_complete 携带 audit_ref。审计报告须有 draft_id、
coverage_complete、scope、questions（逐项 instruction_ref/duplicate），没有完整会话审计
不能报告零重复批准。合成脚本审计只证明该脚本执行范围，不代表独立 Agent 行为验收。
首轮只记录可复核基线，不以减少检查换速度，不把 synthetic 验收称为完整正式论文验收。

## 各 Skill 职责（原各 SKILL.md「Fast Draft」节，集中于此）

各 SKILL.md 只保留一行指向本节。以下内容从原 SKILL.md 移入，规则未改。

### qimen-router：调度

仅明确请求时启用（前置条件、状态语义与命令契约见本文件上文）。
先覆盖 Q1–Qn、核心结果、必要验证、数字一致、必要图表、摘要结论、
参考文献、附录与实际预览；美化、额外实验和高级表达后置。必要科学验证不得降为可选。
未启用 Fast Draft 时保持原路由；明确启用后交错推进骨架、确定内容、就绪图、局部审阅和草稿预览，
不等待全部实验结束，其中预览装配由 `$qimen-typesetter` 承担（该预览用途不改变"排版不是默认工作流"）。
正式状态门禁保持不变。

路由与命令（必须使用显式根，不用裸路径）：

- 候选创建与回填计划：`python <BUNDLE_ROOT>/scripts/manage_fast_draft.py create|plan-update --project <project> --draft <id> --revision <n> --input <json>`；
  实验终态后才允许 `plan-update`，由 `$qimen-argument` 用 `apply-update` 应用计划。
- 局部审阅：`$qimen-review` 对固定 revision 输出 findings，不改正文。
- 图产物：`$qimen-figure` 逐图按证据就绪生成，缺证据只留位置标记。
- 表达建议：`$qimen-trust` 仅对已冻结 Claim 强度的段落给候选，由 `$qimen-argument` 接受。
- 预览装配：`$qimen-typesetter` 执行
  `python <BUNDLE_ROOT>/.agents/skills/qimen-typesetter/scripts/preview_fast_draft.py --project <project> --draft <id> --revision <n>`，
  每页标记 `DRAFT / NOT FOR SUBMISSION`；缺工具或编译失败必须如实报告。
- 正式出口：`check-handoff` 生成通用 Handoff Contract 的 producer handoff，
  `$qimen-delivery` 消费前必须运行 `verify-handoff` 通过。
- 进度基线：`performance` 只记录可复核数据，不设人为速度阈值。

无证据或未决作者判断仅阻塞相关正式采用分支。没有自动选择新模型、重跑实验、安装依赖或外部提交权限。
`COMPLETE_PREVIEW_DRAFT` 只表示完整草稿预览，不表示正式论文或可提交状态；缺工具时
`submission_ready:false`，preview 不得被当作 `PAPER_DRAFTED`，未知数字、时间、实验与评价不得伪造，
未做独立验证时保持 `NOT_EVALUATED`。

### qimen-argument：候选入口

该入口不替代 validated 正式入口。主线可写即建立完整骨架，placeholder/provisional 显式登记。
argument 通过 `<BUNDLE_ROOT>/scripts/manage_fast_draft.py` 创建稳定 block_id、计划与不可覆盖修订；不覆盖 Author
稿、原始数据或冻结证据。新结果先核验再局部回填，相关解释变更先 stale；正式模型、
最优性、创新方向或批准范围变化由作者决定，不允许只换数字后自动恢复正式解释。
review 的 findings、figure 的图产物及 trust 建议由 argument 接受；其他 Skill 不改正文。
check-handoff 生成身份绑定证据，不授予批准。正式消费前 verify-handoff；输入改变须
重验并生成新 handoff，原有正式门禁仍必须通过。

### qimen-experiment：证据交接

仅终态记录、警告快照、结果与 Artifact Index 验证完成后，才通知 router 检查证据。
experiment 不改候选正文；成功实验不自动替换正式模型或扩大作者批准范围。
新证据由 argument 按回填计划采用；候选层不修改实验记录或历史快照。

### qimen-figure：图形职责

明确启用后按逐图证据就绪生成标准图，保留 FigureSpec、源哈希与纸面 QA。
缺证据只保留位置标记，不绘假图；非关键精修后置，不因单图阻塞其他章节。
只写图产物与合同，由 argument 登记候选引用；不修改候选正文。

### qimen-review：审阅

局部检查绑定实际 revision、block 和资源哈希，输出 findings，不修改正文。
未就绪分支不阻止独立检查；局部通过不代表全稿通过。最终对实际 assembled content
及资源执行完整科学/数字/答题审查；报告所有检查范围和 blocking，不以词扫描代替语义审查。
正式消费前核对 formal handoff；新验证写 verifications/<verification_id>.json，不能覆盖历史。

### qimen-trust：表达增强

只处理证据与 Claim 强度已稳定的段落；高级表达后置，不阻塞首个完整候选。
不增强 provisional 结论；所有建议由 argument 接受，不自行改写候选正文。

### qimen-typesetter：预览

仅明确启用时消费固定 revision，使用 `<BUNDLE_ROOT>/.agents/skills/qimen-typesetter/scripts/preview_fast_draft.py` 实际编译
DRAFT / NOT FOR SUBMISSION 预览（见上文“实际预览”）。
只装配，不改科学内容，不运行独立从零流程，不推进正式状态。不安装工具、不联网。
草稿成功不等于正式交付；PDF 必须实际读取并做页面 QA。缺工具、失败或旧 revision
只能如实报告；预览缺口不能靠虚构图、数值或批准解决。

### qimen-delivery：正式交接消费（可执行）

预览及 `COMPLETE_PREVIEW_DRAFT` 不构成冻结交付批准。上游 producer handoff 只作为输入声明：
delivery 仍复验全部既有批准、哈希与完整性合同；候选报告或 handoff manifest 不替代任何门禁，
不修改创建检查记录或历史消费验证。新正式批准生成后须新建 `handoff_id`，纳入批准绑定，再用于 delivery。
命令、`--producer-handoff` 的必需条件与稳定失败码见
`<BUNDLE_ROOT>/.agents/skills/qimen-delivery/references/producer-handoff.md`。
