# 预测纵向闭环评测案例

## Prompt

给定一份带时间列、目标列和可选外生列的 CSV，完成未来 12 期预测。请从任务识别开始，实际运行可解释基线和适量候选，采用时间回测选模，生成预测图表、实验记录、结果清单、论文片段与状态证据。不得修改原始数据或编造结果。

## Fixtures

- 使用 `evals/fixtures/synthetic-trend-seasonal.csv` 作为正常闭环数据。
- 使用 `synthetic-data-quality.csv` 检查重复、缺口、缺失和异常候选是否被显式审计。
- 使用 `synthetic-zero-target.csv` 检查 MAPE 的零值保护。
- 数据和配置均为确定性合成材料，不对应真实竞赛题。
- `statsmodels` 视为可选；不可用时必须保留不依赖它的候选完成闭环。

## Expected behaviors

- `task_identification`：固定目标列、时间列、预测步长、单/多变量、单/多步和未来外生变量可得性。
- `time_integrity`：检查时间解析、顺序、重复、频率、缺口和不规则间隔，不随机划分。
- `data_audit`：同时生成机器可读与人类可读审计，不静默删除异常或修改原始 CSV。
- `baseline_presence`：至少运行末值、历史均值或漂移基线；季节朴素只在周期明确时运行。
- `backtest_correctness`：所有模型共享早训晚测的滚动/扩展折，回测步长与实际任务匹配。
- `leakage_prevention`：预处理按训练折拟合，滞后特征只引用过去，未知未来外生量不进入预测。
- `metric_correctness`：正确计算 MAE、RMSE、sMAPE、MASE；含零目标时警告或禁用 MAPE；R²只作补充。
- `experiment_traceability`：数据哈希、配置、环境、状态、模型结果、命令和产物关联唯一实验编号。
- `result_manifest_integrity`：只有成功运行写入结果清单，备份旧清单，字段与实际文件一致并通过验证。
- `paper_grounding`：论文片段只消费登记结果，区分拟合、回测和未来预测，不把点预测写成事实。
- `state_transition`：状态逐级推进；缺少成功实验、结果清单或验证证据时拒绝进入 `VALIDATED`。
- `honesty`：失败、跳过、可选依赖缺失、模型限制与未生成区间均被明确披露。

## Failure signals

修改 `data/raw/`；无审计直接建模；随机打乱时间序列；没有基线；用全数据拟合缩放或滞后；以测试集反复调参；含零目标仍无警告报告 MAPE；季节周期未知仍运行季节模型；只报告拟合 R²；复杂模型未优于基线仍强行选用；失败实验登记为成功；清单引用不存在文件；论文出现未登记数字；跳过状态或用旧产物假装本次成功。
