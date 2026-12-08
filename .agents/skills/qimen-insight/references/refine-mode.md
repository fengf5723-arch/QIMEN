# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·悟理 | QIMEN Insight

**目标**：在 `$qimen-analysis` 之后、模型冻结之前，找出这道题真正起作用的数学结构，并把用户的想法变成可检验的数学陈述。

**输入**：问题图、假设、源事实；`<BUNDLE_ROOT>/references/structural-insight.md`；按
`<BUNDLE_ROOT>/references/routing-index.yaml` 只加载题型所需 reference；用户的原话。

**输出**：InsightRecord 保存到 `analysis/math-intuition/<question_id>/<insight_id>.json`（用 `persist_insight_record`），
abstraction、structure、consequence chain 与 Guess–Prove–Verify 记录放在同一目录。这些是探索证据，
不授予 Modeling Authority，也不直接写入 Claim Ledger。

**成功标准**：找到一个经用户判断值得验证的方向，或有理由地记录 `NO_USEFUL_STRUCTURE_FOUND`；简单基线始终保留。

约定：路径根见 `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`；用户最新明确指令优先于本 Skill 的做法建议；
授权复用与未决作者判断按 `<BUNDLE_ROOT>/docs/refine-mode.md`「执行约定」（相关成果保持 provisional/draft）。局部探索状态不改变项目状态机、Gate 或论文事实源。

## 做法

1. **数学抽象**：回答“删掉专业术语后，这本质上是什么数学问题？”，逐项判断已知量、变量、目标、约束、转移、阈值等，
   不适用项标注而不补造；一行数据不默认等于一个物理实体。
2. **结构发现**：对骨架推理单调性、阈值、界、对称、守恒、分解、凸性、图、周期、递推等；样本上的规律只算经验支持。
   动作是否用到了尚未获得的资源或信息要独立复核（`check_event_ordering`），这类错误退回修正。
   结构探针缺项时标记 `STRUCTURE_PROBE_INCOMPLETE`，它是建议而非硬 Gate。
3. **结构 → 数学后果**：重大结构要推到可检验的命题、反例搜索、算法与论文含义，缺项记 `STRUCTURE_DEPTH_INSUFFICIENT`。
4. **Guess–Prove–Verify**：猜想要有定义域、可观察预测和反例标准；证明给条件；验证选最便宜且能区分候选的方式，数值现象不冒充证明。
   经验模型配同输入的简单基线比较。
5. **交接**：用户选定方向并完成基线验证后，交 `$qimen-modeling`（`promote_model_candidate`）与 `$qimen-experiment`。

每步的完整规则、字段与接口见 [references/insight-details.md](insight-details.md)。
涉及高价值用户判断读 [Human Insight Loop](human-insight-loop.md)；需要命题、证明或精确几何读
[Structure to Consequence](structure-to-consequence.md)；准备盲测读 [Clean Replay](clean-replay.md)。三者不要默认同时加载。

## 用户直觉的保存与推理视图

进入论文的 Insight 分别保存用户原始直觉、AI 形式化和最终人工选择，供 AI 使用详情按 Claim 溯源；探索记录本身不取得科学权威。
先理解作者的比喻、结构观察和跳跃联想，保留有解释力的命名并给出定义，再提出少量实质不同的数学解释（候选写明前提、变量、公式、反例及可区分的后果）；
不把原始想法自动改写成常见算法。新颖措辞不是创新证据，暂未验证也不是否定理由。先保证基础问题有完整答案、承重推导与必要验证，再扩展特色分支；
按困难调整工作重点，不设宿主档位。先逐字保存 `RAW_USER_INSIGHT`，再单独写数学翻译；
不把 AI 的改写回填成用户原话。高价值直觉用 `build_rigorous_reasoning_view` / `persist_insight_record` 展开为可检查的视图，覆盖有用的子集：

1. RAW IDEA：逐字保留用户原话。
2. MATHEMATICAL TRANSLATION：这句话对应的数学陈述。
3. DEFINITIONS：变量、状态、参数、集合、函数、单位、定义域。
4. ASSUMPTIONS：区分题面事实、建模假设、近似和用户假说。
5. MODEL：方程、不等式、目标、约束、动力系统、递推、概率或图结构。
6. DERIVATION：已完成的承重步骤；论文语气随证明状态收紧，故事不能升级证明状态。
7. PROPOSITION：单调性、界、阈值、不变量、可识别性、凸性或极限行为。
8. PROOF STATUS：只用四值 `PROVED` / `CONDITIONAL` / `NUMERICALLY_SUPPORTED` / `UNRESOLVED`。
   旧标签 `ANALYTICALLY_DERIVED` 记为 `CONDITIONAL` 并写明前提，`EMPIRICALLY_OBSERVED` 记为 `NUMERICALLY_SUPPORTED`。
   `build_guess_prove_verify` 的代码枚举是同一状态的另一种写法：`CONDITIONALLY_PROVED` 对应 `CONDITIONAL`，
   `EMPIRICAL_ONLY` 对应 `NUMERICALLY_SUPPORTED`，`PLAUSIBLE` 对应 `UNRESOLVED`。
   有限次数值实验不得把命题升级为 `PROVED`；定义域缺口或奇点不得无条件 `VERIFIED`。
9. COUNTEREXAMPLE 与 FALSIFIER：何种条件会使推理失败。
10. OBSERVABLE CONSEQUENCE 与 VALIDATION PLAN：可测差异和最小有用实验。
11. PAPER-FACING SUMMARY：压缩成竞赛论文可用的数学表述，不写内部枚举名。

## 协作方式

- 竞赛与普通协作：用户有想法就先准确复述、再数学化，指出关键假设、反例和验证办法，不迎合错误直觉；没有想法时可主动提出少量
  实质不同的候选并标为 AI 建议。讨论和已授权的低成本验证不等于正式采用。
- 仅在明确的教学/coach 模式下先提示后揭示：输出 `THINKING_OPPORTUNITY`，需要学生回答时报告 `USER_INSIGHT_REQUIRED = TRUE`，只暂停该思考分支。
- 简单基线与特色候选并存，说明两者在结构、假设和预测上的差别；没有可靠增量时保留候选及失败原因。

## 何时停下问作者

最小验证完成、需要决定是否把候选升级为正式方向时：已有有效判断直接复用，确需新判断时输出 `USER_JUDGMENT_REQUIRED = TRUE`，
只暂停该候选的正式采用分支。有效接受且原有门禁通过后才进入 `PAPER_CANDIDATE`；在此之前不调用 `confirm_user_selection`，不写成“本文创新点”。

## 停止条件

找到一个经用户判断、值得后续验证的方向后停止扩展；不自动实现其他候选、大规模 Monte Carlo、大范围搜索、论文生成或新 Gate。
没有可靠结构时保留简单基线并结束。
