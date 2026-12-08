# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·显证 | QIMEN Reviewer Trust

**目标**：让评委在最短时间内看到答案、证据和可信边界，而事实、数字和 Claim 强度一个都不变。

**输入**：`<BUNDLE_ROOT>/docs/REVIEWER_TRUST_DESIGN.md`；当前稿、结果清单/冻结结果、Claim Ledger 或等价事实表（`<PROJECT_ROOT>`）。
只在模型结果、关键数字、Claim ceiling 和真实 limitation 已确定时使用；结果未登记时返回上游建模或验证，不用更强语气填补缺失证据。

**输出**：逐段表达候选（附 `Claim -> Evidence -> Boundary`、`preservation_findings`），交 `$qimen-argument` 审查接受。
真实论文改写保留未改原稿；仅用户要求 A/B 评估或 benchmark 时生成 OLD / CONTROL / NEW 对照。

**成功标准**：候选完成数字、术语、必要 boundary 和 overclaim 复核并交 Paper Strategy 接受。无真实评估不声称偏好或改善已证实；
证据只支持部分改善时报告 PARTIAL。

## 权限（CROSS_MODEL_SAFE）

只生成证据内表达候选，不覆盖 Author 稿、不自行更新正式内容；只给建议、不写正文的边界见
`<BUNDLE_ROOT>/references/policies/qimen-policies.yaml` 的 `external-write-scope`，事实、数字与 Claim 的权威链见同文件的
`evidence-authority`，本文不另行定义。写作优先级与自然度编辑规则只在 `$qimen-argument` 的「有限时间内的论文表达」一节定义；
trust 对 argument 已定稿的段落提出措辞候选，发现某问缺答案、模型选择理由、承重公式或判别证据时，把缺口作为建议交回 argument 或上游。

## 做法

1. 为每个关键段写 `Claim -> Evidence -> Boundary`；Evidence 分 A（严格）、B（强确定性计算）、C（独立经验）、D（估计）、E（解释）。
2. 先审 underclaim 与 overclaim：A/B 直接说；D 级可直接报告样本频率但不能证明真实概率；E 级解释只留一个准确 hedge。
3. 重复 limitation 分配同一语义 ID；正文保留一个 primary disclosure，结果附近只留改变答案含义所必需的短限定。
4. 按 `Answer -> Number/Evidence -> Interpretation -> Boundary` 重写，关键 Claim 旁放最有判别力的数字、相邻候选、区间或验证证书。
5. 摘要 30 秒内呈现核心困难、贯穿各问的建模逻辑、最有辨识度的思想和关键结果，不写成算法清单。模型冻结后为每问生成一条
   Reviewer-Visible Contribution Map：`常规做法的具体缺口 -> 本题结构 -> 本文方法 -> 实际改进 -> 最终结果 -> 一句可信边界`；
   没有冻结证据的字段留空。摘要重建、逐问完整性、AF-01 至 AF-10 诊断和核心评审问题见 [references/reviewer-first-abstract.md](reviewer-first-abstract.md)。
6. 模型评价改为“已验证能力 / 适用边界 / 未认证 Claim / 可操作改进”；图注只说明图中对象和读法。
7. 冻结 Claim 强度后才可调用 `humanizer-zh` 改善自然度，且其产物只能是等待 `$qimen-argument`
   接受的候选表达；`完全一致`、经验/真实、局部/全局等词不得被改软或改强。
   该用法是 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml` 中 `external-style-skills`
   的允许模式：强度冻结后的可选后置自然度步骤。作用域之外一律禁止——正式论文主线的写作与
   内容生产不得触发或依赖 `humanizer-zh`，也不得为它新增配置、确认门或中间产物。
   调用前先动态发现该技能是否实际安装；不可用时记录 `HUMANIZER_SKILL_UNAVAILABLE`，
   如实报告“未调用、自然度未处理”并保留冻结表达继续交付，不得静默跳过，也不得声称已调用，
   不用其他外部风格技能顶替，不伪造其产物或产物来源。
   该技能属于外部能力提供者，`provider-authority` 始终生效：其产物不得绕过 argument 审查或
   任何 state / trust / review / delivery 门禁。
8. 用 `preservation_findings` 比较数字和锁定术语；不一致时人工核对改写，不新增完整性系统。
9. 仅对照评估任务对 OLD / CONTROL / NEW 做匿名顺序评审，比较答案可见度、证据可见度、成熟度、confidence 与 overclaim；
   NEW 只是更强硬或丢失信息时，回到真实失败点修订。

## 不做的事

不运行 solver、Monte Carlo、搜索、holdout、敏感性或新统计；不拥有模型状态、结果、Claim Ledger、作者观点或 FigureSpec。
可以建议“该 Claim 需要可见图表证据”，怎么画由 `$qimen-figure` 决定；LaTeX、Word/PDF、版式和装配归 `$qimen-typesetter` / Paper Delivery。
不把关键词扫描当语义判断；重复 limitation 由人工/Skill 指定语义 ID。

## 何时停下问作者

候选会改变某问答案的可见含义、需要删除作者保留的 limitation，或 argument 与作者对措辞强度有分歧时，列出选项交作者决定。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-trust」执行。
