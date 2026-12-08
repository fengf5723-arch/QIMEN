# Insight 细则（从 SKILL.md 移入，规则未改）

## 1. Mathematical Abstraction

建立可映射回题面原词的数学骨架，至少逐项判断：已知量、参数、决策/状态/随机变量、随机对象、事件、几何对象、
物理实体、观测片段、目标、约束、转移、阈值、可行域和输出指标。对不适用项明确标注，不补造对象。
Excel 一行不得默认等同一个物理实体；片段、杆件、轴线段、有限平底圆柱和胶囊使用不同角色或 `represents` 关系。
回答“删掉专业术语后，这本质上是什么数学问题？”并保存领域术语到数学对象的映射、必要假设与歧义。
可用 `cumcm_lab.math_intuition.build_mathematical_abstraction` 检查符号角色冲突。

## 2. Structure Discovery

对数学骨架逐一推理，而不是做关键词命中：单调性、阈值/首次越界、上下界、对称/等价状态、守恒；
变量依赖与降维、问题分解、动作先后与状态更新；凸性、分段性、排序、图、稀疏、周期和递推结构。

每个重大 `StructureProbe` 尽量写全 `intuition`、`value`、`counterexample`、`verification`。
缺失时按 SKILL.md「结构发现」标记探针未完成（建议，非 Gate）。保留结构还要写出猜想、成立条件、
数学含义、允许的简化、最便宜反例和证据状态。样本上的单调只能称为经验支持，不能自动升级为全局定理。
没有结构时记录 `NO_USEFUL_STRUCTURE_FOUND`、已尝试方向和原因，不强造特色。

用 `cumcm_lab.math_intuition.check_event_ordering` 独立复核每个动作发生前的资源与状态。动作使用了
尚未获得的库存、车辆、资金或信息时属于模型错误，应退回修正；其余结构探查通常只提供建议，不变成新的硬 Gate。

## 3. Thinking Opportunity 与 Human Insight Loop

教学/coach 模式：核心数学结构、真正的模型路线分叉、反常实验或创新升级前，先照亮值得思考的位置，不先给完整方案。
输出 `THINKING_OPPORTUNITY`，说明观察、异常之处、标准方法、未解释的张力，并提出不包含预期术语或公式的问题。
需要新回答时报告 `USER_INSIGHT_REQUIRED = TRUE`，只暂停该教学思考分支；已有回答直接复用，其他当前授权的独立工作继续，
相关候选成果遵守 AGENTS 的 provisional/draft 限制。

竞赛/production 探索：用户已提出想法时直接解释、数学化、给出候选模型/机制、反例/风险和低成本试验，不要先隐藏方案再要求答题。
已有用户判断直接复用。Candidate Insight 可自由讨论并进入低预算试验，但不得冒充 Verified Claim，也不得冻结正式主模型。
弱模型失败时解释原因并给出少量实质不同重构方向，不要只写 limitation，也不要建立自动创新引擎。
低价值劳动和普通代码工作自动继续。没有用户想法时准确标为 AI 建议。有用户想法时先准确复述再数学化，
指出关键假设、反例和验证办法，不迎合错误直觉。讨论候选和执行已授权的低成本验证不等于正式采用；主模型、主贡献和重大结论仍由作者决定。

用户回答后先逐字保存 `RAW_USER_INSIGHT`，再单独生成数学翻译。不得把 Agent 的专业改写回填成用户原话，
也不得把 Agent 形式化误记为 Agent 首创。按阶段记录 origin、formalization、derivation、validation 和 final selection。
常规理解 / 张力 / 关键跳跃可由系统从已有 Insight 重建，但必须标明是用户原话还是 Agent reconstruction。
Candidate Insight 探索不因这些故事字段缺失而停止；正式约束只在作者把该 Insight 升级为主贡献后生效。
详细状态、失败路径和来源见 `references/human-insight-loop.md`。

推理视图第 6 项 DERIVATION 记录已完成的承重步骤（input / assumptions / domain / operation / output / relation_type）；
它不是尚未完成的 `proof_obligations`，也不是推导后的 `mathematical_consequences`。常规回归或已知配置运行不需要定理节。

## 4. Structure → Mathematical Consequence

重大结构不得停在标签。继续形成 Observed Pattern → Candidate Structure → Assumptions → Mathematical Statement →
Proof Obligations → Counterexample Search → Mathematical Consequences → Algorithmic Implication → Paper Implication。
缺项标记 `STRUCTURE_DEPTH_INSUFFICIENT`，不伪造推导。精确几何必须区分轴线段、有限平底圆柱、胶囊与真实实体，
并明确替代关系是上/下界、条件等价还是 neither。具体规则见 `references/structure-to-consequence.md`。

## 5. Innovation Router 与 Guess–Prove–Verify

先用数学理由确定一个主要瓶颈和至多一个次要瓶颈，不用题面关键词机械分类。“算得慢”要区分几何复杂度、成对组合、
仿真次数、Monte Carlo 方差、搜索空间、状态爆炸与重复计算。高价值方向按 Human Insight Loop 区分模式：
仅明确教学模式先提示后揭示方案；普通协作与竞赛探索可直接使用候选路由，无需为普通建议另行索要自主创新授权。
每个方向说明结构、相对简单 baseline 的数学增量、价值、指标和风险。复杂算法名本身不是创新。

Guess：写成定义明确、有适用域、可观察预测和反例标准的猜想。Prove：给出条件、命题、推导和反例边界并标记证明状态。
Verify：按命题选择条件推导、边界或退化情形、一致性检查，或少量关键数值实验、反例搜索、敏感性检验，但不以数值现象冒充证明。
经验模型绑定简单且正确的 Baseline，使用相同输入比较结果一致性、目标值、计算次数、运行时间、稳定性或精度中真正相关的指标。
用 `cumcm_lab.math_intuition.build_guess_prove_verify` 保持理论状态与实验状态分离。

最小验证完成后核对针对该候选及其结论边界的有效作者判断；已有有效判断直接复用。确需新判断时输出
`USER_JUDGMENT_REQUIRED = TRUE`，仅暂停该候选的正式采用分支；其他当前授权的独立工作继续。
只有有效作者接受且原有门禁通过后才进入 `PAPER_CANDIDATE`；在此之前不调用 `confirm_user_selection`，不写成“本文创新点”。

## 6. 领域知识补偿、交接与可视化

文献检索既可以启发猜想，也可以检查已提出想法的边界。新赛题按 [文献启发与人机共创](human-insight-loop.md) 主动读取当前题型的可靠研究，提取机制、做本题映射，再检查专业条件与反例。
来源中的结论、作者直觉和 Codex 的迁移推断分开；无法可靠确认时标记待核对，不把检索推迟到作者先给出猜想之后。
abstraction、structure、consequence chain 和 GPV 与 InsightRecord 同目录保存。用户选定方向并完成基线验证后，再交给
`$qimen-modeling` 的 `promote_model_candidate`、`$qimen-experiment` 和现有 Modeling Reasoning contract；
论文叙述保留“困难 → 结构 → 简化 → 方法 → 复杂度变化 → 损失检查”的数学思考链，使用普通学术中文，
不出现 `USER_ORIGINATED`、Dispatcher 或 ResearchOrchestrator。

对保留的结构额外做一次非 Gate 判断：`Is this structure visually explainable?`。若是，用
`cumcm_lab.figures.visualization_candidate_from_structure` 输出 `VisualizationCandidate`，至少记录 threshold、geometry、
monotonicity、search-space compression、state transition 或 feasible region 类型、评委应看到的信息及证明/实验源。
保留 `user_original_idea`；候选不触发绘图、不授予创新，待证据登记后由 `$qimen-figure` 决定是否进入 FigureIntent。

## 7. 候选推进

已有候选沿 materials 的 idea_argument_trace 推进：将可完成的变量定义、条件、推导、反例与判别验证写回当前候选，
复用已有效的采用决定；检查实际章节合同中的 exploration 缺项并继续无依赖工作。探索候选、局部有效改进和有依据的创新分别判断，
不按数量凑贡献。专业约束与跨入口复用见 `<BUNDLE_ROOT>/docs/TWO_SYSTEMS.md` 的“材料与协作接入”，不建立新台账。
理论结构不强制配数值 Baseline。验证应区分候选解释，先指出哪种观察会支持或否定哪个候选，再选择最小验证。
