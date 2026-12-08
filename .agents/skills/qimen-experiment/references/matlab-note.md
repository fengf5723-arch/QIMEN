# MATLAB 使用说明

默认实现语言是 Python（仓库的 runner、Schema 和检查都基于 Python）。以下情况可以用 MATLAB：
队伍更熟悉 MATLAB、需要特定工具箱，或题目附带 MATLAB 代码/数据文件。

## 示例

下表只在已经决定用 MATLAB 实现或教学时按问题打开。每个目录可以整份复制到任意位置后单独运行：入口脚本用 `mfilename` 找到同目录的 `inputs/`，并把本次输出写到同目录的 `output/`。脚本不调用奇门的 Python 接口。仓库不附带这些示例的运行图和日志。

| 问题 | 入口 | 输入 | 依赖 | 适用边界 |
| --- | --- | --- | --- | --- |
| 常系数牛顿冷却 | `<BUNDLE_ROOT>/examples/matlab/ode-newton-cooling/run_newton_cooling.m` | `inputs/demo_parameters.csv`；单位栏保持 `degC`、`1/min`、`min` | MATLAB 本体，`ode45` 与 `exportgraphics`（R2020a 起） | 环境温度恒定、有解析解可核对。不估计参数，不处理空间分布、时变环境或内热源 |
| 带固定成本的容量约束选址 | `<BUNDLE_ROOT>/examples/matlab/capacitated-facility-location/run_facility_location.m` | `facilities.csv`、`customers.csv`、`transport_cost_yuan_per_tonne.csv` | Optimization Toolbox 的 `intlinprog` | 单期、需求可拆分、成本已知。无库存、路径或时间窗。`exitflag` 不是 1 时不称最优 |
| 小规模作业车间 | `<BUNDLE_ROOT>/examples/matlab/job-shop-schedule/run_job_shop_schedule.m` | `operations.csv` | Optimization Toolbox 的 `intlinprog`，`MaxTime` 30 秒 | 不可中断、无准备时间和交期。同一机器上的先后变量随工序数平方增加 |
| 预先写定的 OLS | `<BUNDLE_ROOT>/examples/matlab/ols-regression/run_ols_regression.m` | `observations.csv`、`variable_roles.csv` | Statistics and Machine Learning Toolbox：`fitlm`、`coefCI`、`coefTest`、`adtest` | 不删观测，不按 p 值删变量，不把斜率写成因果。行按编号而不是时间 |
| 等间隔序列的留出预测 | `<BUNDLE_ROOT>/examples/matlab/time-series-forecast/run_time_series_forecast.m` | `series.csv`、`split.csv`、`arima_candidate.csv` | 末值和漂移用本体；ARIMA 用 Econometrics Toolbox 的 `arima`、`estimate`、`forecast` | 最后一段留出。阶数来自输入文件。没有季节周期字段，不做 SARIMA |
| 等权与给定权重的 TOPSIS | `<BUNDLE_ROOT>/examples/matlab/topsis-evaluation/run_topsis_evaluation.m` | `indicators.csv` 写 `direction` 和 `weight`，`scores.csv` 写对象分数 | MATLAB 本体 | 方向和权重必须已经写在表里。只比较等权和这一组权重，不计算熵权、AHP 或隶属度 |
| 单队列离散事件与人员配置 | `<BUNDLE_ROOT>/examples/matlab/queue-staffing-simulation/run_queue_staffing.m` | `scenario.csv`、`staffing_levels.csv`、`sensitivity.csv` | MATLAB 本体；指数随机数用 `rand` 的逆变换 | 一个营业日、单队列、先到先服务。日等待分位数描述该日顾客；重复均值的区间描述各日汇总的波动。选出的人数只对应列出的方案和事先写明的规则 |

三类结果要分开：目录中的 `.m` 和 `inputs/` 是可以改写的示例；`inputs/SYNTHETIC.txt` 标明数据是合成的，运行生成的 `output/` 只属于这一次演示；当前赛题的结果只来自该项目已登记的实验和结果清单。示例跑通不能写成赛题已完成。

图中文字指定字体 Microsoft YaHei。数值 CSV 不依赖该字体。

## 使用前

- 先确认本机确实安装了 MATLAB 及所需工具箱，并且许可证可用（在 MATLAB 中运行 `ver` 查看）；
  没有确认前不要在方案中假定可用。
- 常用对应：线性/整数规划 `linprog` / `intlinprog`（Optimization Toolbox）；ODE `ode45`（非刚性）、`ode15s`（刚性）；
  统计 Statistics and Machine Learning Toolbox。工具箱缺失时换 Python 等价实现，并在实验记录中写明降级。

## 运行与登记

- 非交互运行：`matlab -batch "run_q1"`（R2019a 起支持）；在 PowerShell 中注意引号。
- 固定随机性：`rng(<seed>)`，种子写入实验记录。
- 记录 MATLAB 版本（`version`）与工具箱清单（`ver` 输出），与 Python 实验一样创建实验编号、保存日志、
  输出文件和退出状态；结果进入结果清单的规则不变。
- 输出用 CSV/JSON 等文本格式，便于 Python 侧校验和 `$qimen-figure` 消费；不要只留在 `.fig` 或工作区变量里。

## 注意

- 同一结论用 Python 与 MATLAB 各算一遍时，两者数字要一致或解释差异，不能各取所需。
- 求解器状态（如 `intlinprog` 的 exitflag）要映射为 optimal / feasible / time_limit / infeasible，
  不能只看“有输出”就当最优。
- 图表若用 MATLAB 绘制，按 `$qimen-figure` 的规则在 FigureSpec 中显式选择 MATLAB 后端。
