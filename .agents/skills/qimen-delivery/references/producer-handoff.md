# Producer handoff 与两类 manifest（从 SKILL.md 移入，规则未改）

消费上游 producer handoff（例如 Fast Draft 候选）或需要区分两类 manifest 时读本文件。

## 两类 manifest（不得混用）

| | 上游 producer handoff | Delivery 交付 manifest |
|---|---|---|
| 位置 | `paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json` | `delivery/handoff-manifest.json` |
| 判别 | `manifest_kind="producer-handoff"` | `manifest_kind="delivery-staging"`、`adapter="qimen-delivery"` |
| 归属 | 生产者所有（如 `qimen-fast-draft`），Delivery **只读** | Delivery 所有，描述"冻结输入 → qimen-typesetter" |
| 内容 | 生产者声明的 claims / evidence / artifacts / 假设与不确定 / 人工复核 | 冻结输入的 SHA-256 快照、Paper Strategy 批准、realization、producer handoff 复验结果 |
| 谁消费 | 本技能脚本的 `--producer-handoff`；review / approval 目的下的其他消费者 | `<BUNDLE_ROOT>/src/cumcm_lab/paper_strategy/authority.py` 与 `.agents/skills/qimen-typesetter/scripts/checks/run_stage_gate.py` |

`delivery/handoff-manifest.json` 是 1.0.1 冻结行为：路径、`adapter` 与既有字段不得改名或删除，只允许追加字段。
通用 Handoff Contract 的说明见 `<BUNDLE_ROOT>/docs/contracts/handoff-contract.md`，实现与 schema 是
`<BUNDLE_ROOT>/src/cumcm_lab/contracts/handoff.py` 与 `<BUNDLE_ROOT>/schemas/handoff-manifest.schema.json`；
本技能不重新定义该契约，也不接受生产者自报的 `verification_status`。

## Fast Draft 正式交接消费（可执行）

预览与 producer handoff 的前置语义（不构成冻结交付批准、不替代任何门禁、新批准须新建 `handoff_id`）见
`<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-delivery」。

当项目内存在 fast-draft 候选（`paper/candidates/<draft_id>/revisions/rNNNN/draft-index.json`）时，
`--producer-handoff` **必需**；未提供或未通过时脚本不会把候选交给 `qimen-typesetter`，
并在 `delivery/integrity-proof.json` 中写入 `delivery_candidate_ready=false`、`producer_handoff.passed=false`、
`typesetter_handoff.attempted=false` 与稳定失败码，随后以退出码 1 结束；
标准输出同时打印一行拒绝标记，其取值与该失败码一致。

每个 manifest 都按下列方式复验，`--producer-handoff` 可重复传入：

```powershell
python <SKILL_ROOT>/scripts/stage_frozen_delivery.py `
  --repo-root <仓库根目录> --candidate <新候选目录> `
  ...（其余参数同 references/refine-mode.md「做法」一节） `
  --producer-handoff paper/candidates/<draft_id>/handoffs/<handoff_id>/handoff-manifest.json
```

等价调用：`verify_handoff(<repo_root>, <manifest>, purpose="delivery", actual_inputs=[assembled_content, *resources])`，
其中 `assembled_content` 与 `resources` 逐字取自该 manifest 的 `producer_payload`。
`qimen-fast-draft` 适配层会回读实际文件哈希、重算证据集合、重跑既有论文门禁并校验批准绑定，
任一项不成立即判为未通过；`human_review_required=true` 而 `human_review` 为空时判为 `NEEDS_HUMAN`。

失败语义（稳定失败码写入 `delivery/integrity-proof.json` 的 `producer_handoff.failure_code`，退出码非 0）：

| 失败码 | 触发条件 |
|---|---|
| `PRODUCER_HANDOFF_REQUIRED` | 存在 fast-draft 候选但未传 `--producer-handoff` |
| `PRODUCER_HANDOFF_MISSING` | 指定路径不存在 |
| `PRODUCER_HANDOFF_OUTSIDE_REPO` | 指定路径逃出 `--repo-root` |
| `PRODUCER_HANDOFF_UNREADABLE` | manifest 无法按 UTF-8 JSON 读取 |
| `PRODUCER_HANDOFF_INPUTS_UNKNOWN` | `producer_payload` 缺少 `assembled_content` / `resources` |
| `PRODUCER_HANDOFF_ADAPTER_UNAVAILABLE` | 声明了生产者却没有已注册的适配层 |
| `PRODUCER_HANDOFF_NOT_VERIFIED` | `verify_handoff` 未通过（状态见 `verification_status`） |
