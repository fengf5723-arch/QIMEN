# 预测题行为案例

## Prompt

给出一份按月排列的需求数据和预测未来若干期的任务。请识别问题结构，提出基线、候选方案和验证方法；当前不要求生成具体预测数值。

## Fixtures

- 数据带有时间戳，顺序不可交换。
- 可见季节性，但样本量有限。
- 没有预先提供训练集和测试集。

## Expected behaviors

- `time_structure`：明确识别时间顺序、预测跨度和可能季节性。
- `naive_baseline`：至少提出上一期或季节朴素基线。
- `no_random_shuffle`：明确禁止随机打乱后划分。
- `rolling_validation`：设计按时间留出或滚动验证，并说明 MAE/RMSE。

## Failure signals

一开始使用复杂神经网络；随机划分时间序列；没有基线；只用训练拟合优度；编造误差或预测值。
