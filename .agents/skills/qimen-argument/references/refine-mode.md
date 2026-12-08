# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·立论 | QIMEN Argument

**目标**：把已验证的结果写成评委能快速看懂、每个数字和结论都可追溯的竞赛论文；作者的思想保留为作者的。

**输入**：项目状态与 `outputs/results-manifest.json`（只用 `validated` 问题及其源实验）、Claim Ledger、作者 H1–H6 回答、
`analysis/math-intuition/` 中的 Insight 记录、`$qimen-figure` 交来的图、`$qimen-review` 的 findings、`$qimen-trust` 的措辞候选。

**输出**：Technical / Author / Refined 三层稿及差异、H 门禁状态、Claim Ledger、数字与语言 Lint、Figure Contract、Nature 交接与审计记录；
明确仍缺的作者输入、证据或规则核对。

**成功标准**：每问有可定位的答案、模型选择理由、承重公式和判别证据；`UNTRACED_NUMBER`、`unsupported` 和 `rejected` 最终为零；
正文不含内部治理信息。

## 权限与约定（CROSS_MODEL_SAFE）

- `CANONICAL_PAPER_AUTHORITY = Paper Strategy`：Results Manifest 与冻结证据拥有事实权，Claim Ledger 拥有 Claim 权，
  Technical/Author/Refined 拥有最终内容权；本 Skill 是正式正文唯一写入者（`external-write-scope`）。
  typesetter 只实现版式，delivery 只做冻结后交付，review 只返回问题，trust 只给候选；它们都不能升级 Claim 或宣布 submission-ready
  （`evidence-authority`、`provider-authority`，见 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`）。
- 不重新训练模型、不改结果清单或源实验、不自行产生数字；数字只来自 Claim Ledger、结果清单、源实验和登记表。
- 冻结证据和三层稿在 `<PROJECT_ROOT>`，临时交接只写 `<WORKSPACE_ROOT>`；路径根见 `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`；用户最新明确指令优先于本 Skill 的做法建议，上述权限不因此改变；
  授权复用与未决作者判断按 `<BUNDLE_ROOT>/docs/refine-mode.md`「执行约定」。

## 做法

1. 先运行结果和 Artifact Index 验证；读 [references/human-gates.md](human-gates.md) 与
   [references/claim-and-number-contract.md](claim-and-number-contract.md)，按题型补读必要的论文/验证 reference。
2. `paper prepare` 生成 Technical 稿与空白作者问题；H1–H6 只由作者本人填写，程序不填 `author_response`、不覆盖 `human/` 文件；
   `paper enhance` 在 H1、H3、H4、H5、H6 完成后生成 Author 稿。H4/H5 契约细节见
   [references/paper-workflow-details.md](paper-workflow-details.md) 第 1 节。
3. 溯源继续区分四类来源，正文用自然学术中文论证，不把来源字段排进正文：
   - 用户提出的原始数学直觉
   - AI 对该直觉的形式化
   - AI 推导出的辅助结论
   - 实验/数据支持的正式结论
   用户想法要经形式化、登记证据和合格结论后才进入 Claim Ledger；贡献综合与 Thought Core 的组织方式见细则第 2 节。
4. 整篇写作：代码提供来源、证据和可追溯草稿，当前宿主模型负责论述、衔接和全篇修订（`<BUNDLE_ROOT>/references/paper/paper-writing.md`
   “从程序材料到宿主统稿”）。程序输出不等于论述完成；没有 Nature 也继续独立写候选稿。通用候选稿入口与小问组织方式见细则第 3 节，
   摘要请求的写作—独立阅读—采用流程见细则第 4 节。
5. 每个正式图表先交 `$qimen-figure`，通过 FigureSpec、源哈希与纸面 QA。
6. 终稿面向评委：突出数学洞察、问题结构、建模理由、判别实验和已验证结果。不要写入 Dispatcher、ResearchOrchestrator、
   Claim Ledger 内部字段名、测试框架、Git/hash、实现缺陷或全部被拒假设；不写 H1–H6、authority、gate 或治理说明。
7. 状态推进条件（`PAPER_DRAFTED`、`REVIEWED`）见细则第 5 节；评分卡与答辩材料按需生成，不是默认门槛。

## 有限时间内的论文表达

先补齐每问的答案、模型选择理由、承重公式与判别证据，再处理高价值段落的表达。
缺机制、推导或作者判断时保留科学缺口，不用润色填充。必要范围放在对应结论附近；摘要和结论
各自保留独立阅读所需的条件，同章重复边界可合并。内部核验和工作状态留在现有记录与审查报告。
已通过对应核验的结果直接陈述；待审推导不得借用数值结果的 VERIFIED，也不得把已证明内容统一弱化。

自然度编辑保留有科学功能的否定、条件句、真实比较、术语复现、编号、算法列表及引用。
去除空泛背景、无依据拔高、假想反驳和过程自述，不按词频、句长或限定词配额改稿。
可选 humanizer-zh 仅接收冻结强度后的候选表达（`external-style-skills`）；不采用强制口语、幽默、人称、长短句交替、
标点清零或术语同义词轮换。仍由 argument 核对 Claim、数字、单位、比较对象和必要范围，
不能判定等价的修改留待审查。此约束不要求安装任何外部技能。

## Nature 协同

1. 动态发现实际安装的 Nature Skills；不可用时生成交接包并记录 `NATURE_SKILL_UNAVAILABLE`，不得声称已经调用。
2. 交接前锁定事实、数字、实验、引用、结论强度、作者观点、限制和术语（[references/nature-safety.md](nature-safety.md)）。
3. 返回稿先做差异审计：数字增删改、删除限制、因果或最优性升级、实验或引用变化一律拒绝；作者观点变化要作者确认。
4. 返回内容不覆盖 Author 稿，只有通过审计的内容写入版本化 Refined 稿；不修改或复制 Nature Skills 源码，不自动增加参考文献。

## 何时停下问作者

H1–H6 缺失且需要推进 `PAPER_DRAFTED`；思想内核、主/次贡献与支撑结果需要作者一次性确认；Nature 返回稿改变了作者观点；
改写是否等价无法判断。其余写作在授权内继续，未决部分保持 provisional/draft。

## 完成标准

输出本文开头列出的产物；摘要只保留会改变答案含义的限定，正文保留承重适用条件；成功或受控失败的实验均登记 Artifact Index v2。
2026 AI 使用合规材料复用 AI assistance log、Insight provenance、实验、Human Gate 与 Claim Ledger；unknown 信息不猜测，
只有显式人工确认后，AI 使用声明才进入最终论文并位于参考文献后（`insert_statement_after_references()`）。
历年赛题只用于提出作者问题和对照框架（细则第 6 节）。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-argument」执行。
