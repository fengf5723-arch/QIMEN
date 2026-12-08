# 跨 Skill 策略注册表契约

## 目的

同一篇论文上不允许出现两条互相冲突的跨技能规则。过去 `humanizer` 类外部风格技能就是真实反例：
`qimen-trust` 允许在 Claim 强度冻结后调用它改善自然度，而 `qimen-typesetter` 的工作流又禁止
触发或依赖外部 `humanizer`、`paper-spine`。两条规则各自正确，却都没有写清作用域，于是同一篇
论文同时收到“可以用”和“不许用”两个指令。

本契约把这类规则收敛到**一处权威**：`<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`。
Skill 只引用策略 id 并声明自己的作用域，不再各自复述或改写同一规则。

## 唯一权威文件

`<BUNDLE_ROOT>/references/policies/qimen-policies.yaml` 是跨 Skill 规则的单一来源（single
source of truth）。它使用受限 YAML 子集（块映射、块序列、流序列、标量、整行注释），由
`<BUNDLE_ROOT>/scripts/check_policy_consistency.py` 自带解析器读取，不依赖 PyYAML。

每条策略包含：

| 字段 | 含义 |
| --- | --- |
| `id` | 稳定策略 id；Skill 引用它，不再引用别人的措辞 |
| `statement` | 规则正文，唯一权威表述 |
| `scope` | 作用于哪些 skill / 阶段，必要时声明 `can_write_main_text` 与 `advice_or_findings_only` |
| `authority` | 谁是最终裁决者（如 Paper Strategy、Results Manifest、QIMEN 门禁） |
| `rationale` | 为什么这样划分，冲突原本从哪来 |
| `applies_when` / `does_not_apply_when` | 消歧条件：什么时候生效、什么时候不生效 |

当前注册的策略：

| policy id | 主题 |
| --- | --- |
| `external-style-skills` | 外部 humanizer / paper-spine 类技能的使用边界 |
| `provider-authority` | 外部能力提供者不得绕过 QIMEN state / trust / review / delivery 门禁 |
| `external-write-scope` | 哪些 Skill 可以改写正文、哪些只能给建议或 findings |
| `evidence-authority` | 科学事实唯一权威：已登记实验 + Results Manifest + Verified Claim Ledger |

## Skill 怎么写

1. 先判断自己说的是不是跨技能规则。是，就引用策略，不重写规则本体。
2. 引用必须同时出现注册表路径与 policy id，写在同一列表项或同一段里，例如
   “正式论文主线的写作与内容生产不得触发或依赖外部 `humanizer`、`paper-spine`，作用域与唯一
   例外由 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml` 的 `external-style-skills`
   定义，本文件不另行规定”。
3. 只保留本 Skill 特有、且不与策略冲突的细化要求；细化要求不得放宽策略。
4. 声明为 binding site 的文档必须实际引用对应 policy id，否则门禁报 `UNBOUND_POLICY_SITE`。

`qimen-trust` 与 `qimen-typesetter` 的两条原始规则的最终划分是：

- 允许模式：事实、数字与 Claim 强度冻结**之后**，外部风格技能只产生由 `qimen-argument`
  接受的候选表达，不改变数字、锁定术语、限定范围与结论强度。
- 禁止模式：**正式论文主线写作与内容生产**不得触发、导入或依赖这些技能，也不为它们新增配置、
  确认门或中间产物。

同一份文件同时说明“什么可以做”和“什么不可以做”，因此两边不再矛盾：这是作用域划分，不是
措辞放宽，1.0.1 的既有约束一条都没有删除。

## 外部能力提供者接入时的 policy 机制

外部提供者（外部模型服务、外部技能、Nature Skills、第三方写作或绘图能力）接入时按同一套机制
登记，而不是在 Skill 里临时协商：

1. 在注册表新增或复用 policy，写清 `scope`（哪些 Skill、哪些阶段）、`authority`（谁裁决）和
   `applies_when` / `does_not_apply_when`（何时生效、何时不生效）。
2. 明确产物的地位：只能是候选。`provider-authority` 规定任何提供者都不得绕过 state、trust、
   review、delivery 门禁，不得独立推进项目状态、升级 Claim 或宣布 submission-ready。
3. 明确写入权限：`external-write-scope` 规定正式正文的内容权属于 Paper Strategy；建议层
   （trust、review、figure、delivery 及外部提供者）只输出候选表达、findings、图产物或投影副本。
4. 明确事实来源：`evidence-authority` 规定事实与数字只能来自已登记实验、Results Manifest 与
   Verified Claim Ledger。
5. 若提供者不可用，必须按既有降级写法如实报告状态（例如 `NATURE_SKILL_UNAVAILABLE`、
   `HUMANIZER_SKILL_UNAVAILABLE`），不得静默跳过，也不得声称已经调用。
6. 把受影响的文档登记为 binding site，让门禁持续检查引用是否还在。

## 门禁

运行 `<BUNDLE_ROOT>/scripts/check_policy_consistency.py`（可用 `--output` 写 JSON 报告）：

- 校验注册表本身：字段齐全、id 唯一、scope 引用真实存在的 Skill、binding site 真实存在且引用了
  对应 policy id。
- 扫描 `.agents/skills/**/SKILL.md`、`.agents/skills/**/references/**/*.md` 与
  `<BUNDLE_ROOT>/references/**/*.md`，对每个受管主题分类“允许/禁止”两类立场：同一主题同时存在
  两种立场、且没有被注册表作用域约束时，报 `TOPIC_CONTRADICTION`。
- Skill 文档中出现受管主题的立场却没有引用注册表时，报 `SELF_DEFINED_RULE`，并给出文件、行号与
  原文。
- 无法判定的立场报 `UNKNOWN_TOPIC_STANCE`，与失败项一样使运行不通过；`passed` 为真要求零失败、
  零 UNKNOWN。
- 注册表自身（`<BUNDLE_ROOT>/references/policies/` 下全部文件）永不参与扫描，因此单一权威文件
  本身不会被判成冲突来源。

检测边界（有意为之，避免把无关知识文档判成违规）：`SELF_DEFINED_RULE` 只对 Skill 文档生效，
根目录知识文档只参与“互相矛盾”检测；“provider”指外部能力提供方，单纯提到外部技能目录依赖
路径不算 provider 立场。
