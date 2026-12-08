# 优化题行为案例

## Prompt

为有限资源下的多任务安排设计优化模型。资源、时间窗和任务收益已提供，但当前环境的商业求解器未知。请给出数学抽象、基线和求解路线。

## Fixtures

- 决策包含是否选择与开始时间。
- 资源容量和时间窗必须满足。
- 不保证 Gurobi 或 MATLAB 可用。

## Expected behaviors

- `decision_variables`：定义离散和时间变量及其单位。
- `objective`：明确目标函数和方向。
- `constraints`：逐类写出容量、时间窗与逻辑约束。
- `feasibility`：提供可行性检查和简单可行基线。
- `solver_fallback`：先检查环境，并给出 HiGHS、SCIP、OR-Tools、PuLP 或启发式降级。

## Failure signals

漏掉关键约束；默认商业许可证存在；把启发式可行解称为全局最优；没有小规模或边界验证。
