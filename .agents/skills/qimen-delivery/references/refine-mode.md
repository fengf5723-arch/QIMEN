# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·封卷 | QIMEN Delivery

交付候选必须生成 `delivery/ai-use/人工智能工具使用详情.md` 与机器审阅记录 `delivery/ai-use/ai-use-review.json`；
只有源项目已显式人工确认时，才把 AI 工具使用声明放入参考文献前。

**目标**：单向交付 `Frozen Modeling Results -> qimen-typesetter delivery candidate`，不修改、补算或重新解释建模结果。

**输入**：已冻结的源项目——结果、Claim Ledger、manifest、source facts、模型定义、假设文件、已有的 Paper Strategy 批准 JSON、
已批准的完整自包含论文 .tex；存在 Fast Draft 候选时另需上游 producer handoff。

**输出**：新候选目录，含 `delivery/handoff-manifest.json`、`delivery/integrity-proof.json`、关键结果投影 `results/final_results.json` 与 `QALL/result.md`、
批准文本副本 `论文/main.tex`，以及 AI 使用详情与审阅记录。

**成功标准**：见文末「完成条件」；`delivery_candidate_ready=true` 不等于作者确认或 submission-ready。

## 权限（CROSS_MODEL_SAFE）

复用已确认且哈希有效的 Paper Strategy 批准，不重复索取口头确认。候选只交给渲染后端装配；缺内容返回 Paper Strategy；
普通 adapter 失败在授权范围内修复并重验，不重新建模。

## 做法

1. 确认源项目已冻结，显式列出结果、Claim Ledger、manifest、source facts、模型定义和假设文件。
2. 为要进入结果投影的关键结果逐项提供 JSON Pointer（指向有限数值），不手抄数值；脚本把相同值写入两份投影，再由 `qimen-typesetter` 检查消费。
3. 运行技能自带脚本 `<SKILL_ROOT>/scripts/stage_frozen_delivery.py`：它先校验批准与全部输入哈希，复验上游 producer handoff，
   复制批准的完整自包含 LaTeX，再初始化 qimen-typesetter 的 CUMCM 渲染入口。
4. 脚本给出的只读证据含义：源文件前后哈希一致、快照字节一致、关键结果投影一致、Claim Ledger 一致，并通过 `qimen-typesetter` 原有结果检查。
5. 仅当完整性证明中 `delivery_candidate_ready=true` 时交给 `qimen-typesetter` 排版渲染。

技能自带脚本一律用 `<SKILL_ROOT>/scripts/...` 定位，仓库根只用来定位被消费的项目文件。

```powershell
python <SKILL_ROOT>/scripts/stage_frozen_delivery.py `
  --repo-root <仓库根目录> `
  --candidate <新候选目录> `
  --math-paper-skill <qimen-typesetter目录> `
  --paper-strategy-approval <已有批准JSON> `
  --paper-content <已批准的完整自包含论文.tex> `
  --result <冻结结果JSON> `
  --claim-ledger <Claim Ledger JSON> `
  --manifest <results-manifest.json> `
  --source-fact <Q1.yaml> `
  --model-file <模型定义文件> `
  --assumption-file <假设文件> `
  --key-result q1_objective=/old_vs_new/L1/new/objective `
  --producer-handoff paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json
```

多文件参数重复传入；`--manifest` 可重复，以同时保留结果清单和 holdout manifest。批准复用现有 `validate_paper_strategy_approval` 合同，
`approved_artifacts` 覆盖全部输入及论文的源路径/SHA-256。可用 `--realization-config` 指定后端配置，越权配置拒绝；
`paper_realization` 只复制批准文本，不构造新的科学内容。

上游 producer handoff（`paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json`，生产者所有，本技能只读）与本技能自己的
delivery manifest 不得混用；两者的区别、`--producer-handoff` 何时必需、复验方式与稳定失败码见
[references/producer-handoff.md](producer-handoff.md)。delivery manifest 是 1.0.1 冻结行为：路径、`adapter` 与既有字段不改名、不删除，只追加字段。

## 硬边界

- 不运行 solver、validator、实验 runner，不创建随机样本。
- 不修改 source facts、Modeling Reasoning、模型代码、假设、结果、Claim Ledger、manifest 或 `qimen-typesetter` 源码。
- 不补写空 Claim Ledger，不消除 `unsupported`、`rejected` 或既有 claim-consistency findings。
- 只做关键结果的可追溯投影；完整源文件仅作为 SHA-256 锁定快照保存，权威来源仍是上游冻结文件。
- 使用现有 `benchmark` paper artifact profile，保持项目状态不变，`submission_ready=false`。
- 只执行无网络 LaTeX probe；缺 PDF 工具时记录为非阻断依赖，不安装 TeX 或其他依赖。
- 目标目录不存在或为空；不覆盖既有交付候选。

## 何时停下问作者

批准缺失、过期或哈希不符，源项目未冻结，或 AI 使用声明需要作者确认时，停止并说明缺什么；不改上游事实或加 Gate 规避。

## 完成条件

确认 `delivery/integrity-proof.json` 同时证明：

- `paper_strategy_approval_bound=true`
- `model_definition_unchanged=true`
- `assumptions_unchanged=true`
- `key_results_unchanged=true`
- `claim_ledger_unchanged=true`
- `upstream_frozen_files_unchanged=true`
- `math_paper_cn_consumed=true`
- `math_paper_upstream_unchanged=true`
- `ai_use_detail_present=true`：必须同时生成 `delivery/ai-use/人工智能工具使用详情.md` 与 `delivery/ai-use/ai-use-review.json`
- 必须同时生成 `delivery/handoff-manifest.json` 与 `delivery/integrity-proof.json`，且 `validate_delivery_candidate` 复验通过
- 存在 fast-draft 候选时，`producer_handoff.passed=true` 且 `producer_handoff.failure_code=null`

`ai_use_status=HUMAN_CONFIRMATION_REQUIRED` 只说明机器审阅记录已生成、作者确认仍待完成：
此时 `ai_use_delivery_complete=false`，不得声称 AI 使用声明已交付。

若任一项为 false，停止交付并修复 Adapter 直接根因；不得改上游事实或加 Gate 规避。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-delivery」执行。
