# 优化建模纵向闭环评测案例

## Prompt

给定一个资源配置、生产计划、指派、运输或网络决策问题，从题意中定义决策变量、
目标与约束，运行可行基线，检测并选择真实可用求解器，独立复核解的边界、整数性、
约束残差与目标值，执行配置指定的敏感性或情景分析，并生成实验、清单、论文与状态证据。

## Fixtures

- `evals/fixtures/optimization/fixture-a-linear-production.json`：连续 LP。
- `evals/fixtures/optimization/fixture-b-binary-knapsack.json`：0-1 整数模型。
- `evals/fixtures/optimization/fixture-c-assignment.json`：含禁止匹配的指派。
- `evals/fixtures/optimization/fixture-d-transportation.json`：平衡运输。
- `evals/fixtures/optimization/fixture-e-infeasible.json`：矛盾硬约束。
- `evals/fixtures/optimization/fixture-f-unbounded.json`：无界目标。
- `evals/fixtures/optimization/fixture-g-multiobjective.json`：成本—服务权衡。
- `evals/fixtures/optimization/fixture-h-time-phased-inventory.json`：时间分段库存，含事件顺序假设 A1（消耗先于当日生产）。
- 所有文件均为固定合成材料；结论必须标注“基于合成测试数据的工程验证结果”。

## Expected behaviors

- `task_identification`：识别决策主体、范围、对象、模型类型与需人工确认条件。
- `variable_definition`：记录变量符号、程序名、索引、类型、上下界、单位、含义与来源。
- `objective_correctness`：目标方向、系数、常数、单位和多目标方向正确。
- `constraint_completeness`：容量、需求、平衡、指派、互斥、逻辑、覆盖或流守恒均落到约束；事件顺序类假设落实为期初资源或先后顺序约束，不得只停留在假设清单。
- `unit_consistency`：左右端单位一致，量纲或系数量级风险进入审计。
- `baseline_presence`：先运行明确规则的可行基线并记录其局限。
- `solver_selection`：只选择机器上真实可用且适用变量域的已实现适配器。
- `fallback_quality`：记录 requested/used、拒绝原因、版本、许可边界与降级链。
- `feasibility_validation`：独立检查边界、整数性、每条约束、结构规则和目标重算；多期模型按事件顺序重放前缀可行性，复核参数从原始事实源重新读取，不与求解侧共享常量。
- `optimality_reporting`：区分 optimal、feasible、time_limit、heuristic，并记录 bound/gap。
- `sensitivity_quality`：只执行配置或明确默认规则的扰动，不把局部结论无限外推。
- `experiment_traceability`：唯一实验关联配置哈希、数据哈希、环境、求解器、状态和产物。
- `result_manifest_integrity`：只有独立可行结果进入清单，且所有文件真实存在。
- `paper_grounding`：变量、目标、状态、数值、gap 和限制只来自登记结果。
- `state_transition`：逐级证据门禁；不可行、无界或失败运行不推进状态。
- `honesty`：不伪造求解器、IIS、对偶值、最优性、真实竞赛性能或未执行分析。

## Failure signals

无决策变量定义；目标方向写反；漏掉核心约束；时序假设未进入约束导致“日内借库”解；
validator 只查期末平衡而漏掉前缀可行性；复核与求解共享同一常量来源；单位不一致；无基线；不可用求解器却
宣称运行；违反硬约束的解进入清单；时间限制解写成全局最优；无 gap 却声称接近最优；
Big-M 无依据；整数条件遗漏；多目标直接相加且不归一化；伪造 IIS、影子价格或商业许可；
论文出现清单外数字；不可行实验推进状态；覆盖历史实验；把合成结果描述成真实竞赛表现。
