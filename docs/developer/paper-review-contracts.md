# Paper section and review contracts

The generic paper entry derives `_section_contract` before drafting from existing
idea/claim, equation and evidence records. No new author form is required.
`paper/section-plan.json` stores the contract at the production content entry.
The contract enforces exact registered claims, their limitations, equation IDs,
non-adopted claims in summary sections, and repeated long body paragraphs.
Missing optional analyses are collected in a gap appendix, not represented as
completed sensitivity/robustness chapters. Character count is not scientific
readiness. These deterministic checks do not certify semantic adequacy.

`argument_report` records changed claim dependencies as STALE and names the
related sections, figures, abstract and review. Dependencies include linked
experiment records, equations, formalization assumptions and counterevidence.
A counterexample record uses `claim_id` or `claim_ids`; a new experimental
scenario uses `claim_ids` and `supports_claim: false`. Such evidence cannot be
cleared by regenerating prose. It requires scientific reassessment and a bounded
claim with appropriate evidence; these checks do not automatically select it.
Unlinked evidence does not establish claim support. Global assumptions are
conservatively treated as shared dependencies. This audit performs no model runs.

Checks of claims with linked equations or assumptions must include a receipt
bound to `claim_context(pack, claim_id)`, supplied as `scientific_context` to
`run_independent_check`. Old receipts without that binding remain unevaluated.
Passing a new context into a run is not a proof of mathematical correctness;
existing scientific, attribution, result and formalization gates still apply.
An ANALYTIC/PROOF contribution does not require a performance experiment solely
because it is adopted. A performance claim still requires its own experiment.

Review receipts bind the actual Markdown, sections, source inputs, experiments,
claims, literature, figures, equation registry and section plan. Revision invokes
review again. Classification, final cached audit and delivery staging reject
missing or outdated review receipts. Legacy records remain on disk but must be
reviewed again before promotion. Normal deterministic review is explicitly an
AUTHOR_SELF_CHECK; distinct implementation entry points are program checks, not
independent peer review. Unknown author identity stays NOT_RECORDED. No reviewer
identity or independence is inferred from role names.

Contribution explanations reuse model change, evidence and failure fields and
expose optional pain_point, implementation_cost and interpretability. Filling
these fields never makes a contribution valid.

Scope: generic source-bound writer plus shared review/version gates. The legacy
B-task-specific writer retains its existing outline. No external project code,
DOCX section swapper, new Skill, multi-agent scheduler or model library is added.


## 几何/物理题的三条小门（qimen-slim）

改动落点：`innovation_structure/derivation.py`、`sequential_handoff.py`；
`paper_agent/equations.py`、`longform_generic.py`、`capabilities.py`、`pipeline.py`、`project_pack.py`；
`.agents/skills/` 下 `qimen-insight`、`qimen-experiment`、`qimen-argument` 的入口段落；
`tests/test_geometry_physics_gates.py` 及本说明。代码路径均在 `src/cumcm_lab/` 下。

- 公平比较：`compare_strategies` 要求两方使用完全相同的已绑定 handoff，逐项比对规则、模型版本、场景、可见信息、指标和计费。策略只读取声明的已观测量，不能读取隐藏源位置；候选只替换作者指定的一个动作表达式。条件不符拒绝执行；失败、平手或成本未降低保留基线与原因。两次运行及比较结论写回现有 `modeling-handoff/<run>/RESULT.json`，数字仍归原运行记录。确定性几何拒绝显著性检验。
- 小步推导：现有 `equations` 每行保留 `id/symbols/expression`，`derivation` 内保留 `premises/domain/input/rule/depends_on/checks`。缺条件、符号域、回代，或符号核验未通过，均阻断；失败步骤的依赖不再验算，公式注册和正文入口拒绝引用。SymPy 恒等核验与回代同时通过才放行，几个样点不能替代证明；LaTeX 从这一份 `expression` 生成，不接受另填的排版公式。
- 策略分叉：`strategy_boundary` 只在规则已核验且 `free_decisions` 非空时等待，返回已推出的后果、自由决策、题面基线、区分实验四项。作者决定须绑定原话及 `USER_ORIGINAL` 来源；“确认”或机器来源不能过门。题面基线动作和作者替换式须在引用原文中明确写出（如 `step=1，probe=1。`、`step 改为 2，`），不能截取数字或偷偷换另一动作。缺推导属于阻断，常规推导不请示；实验入口和 `build_paper` 在运行器前检查此门。新推导记录的 B 题走已有通用竞赛成稿，不带入旧 B 题专用策略。

测试（PowerShell，仓库根目录，Python 使用项目可用环境）：

```powershell
$env:PYTHONPATH="$PWD/src"
python -B -m unittest tests.test_geometry_physics_gates tests.test_sequential_handoff tests.test_seed_derivation_dynamic tests.test_paper_problem_identity tests.test_paper_agent_pipeline tests.test_paper_fidelity
python -B scripts/check_structure.py
python -B scripts/run_evals.py
```

本次验证：受影响的 91 项 unittest 全部通过；结构检查与评测契约检查通过（后者只检查结构，不是语义评分）。

故意没做：没有生成、复制或推荐具体搜索、渗流、交会、路线策略及参数；没有扩展评价、时间序列或拟合流程，没有新依赖、图数据库、另一份公式/数字清单、成稿引擎或全仓测试。入口仅对明确的 `problem_family=geometry/physics` 或两道样板题的既有题型标识启用。目前自动核验限声明域内的代数恒等变形及回代，其他规则不冒充证明；策略执行限显式标量表达式、同场景总成本比较。物理回调沿用现有可信实现绑定，程序不声称认证任意 Python 实现或自然语言前提的科学真实性；这些仍需原有科学审查。
