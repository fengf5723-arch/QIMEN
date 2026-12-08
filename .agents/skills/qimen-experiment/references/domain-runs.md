# 分题型运行说明

只读与当前题型对应的一节；完整领域规则见 `<BUNDLE_ROOT>/references/models/`。

## 预测
`python -m cumcm_lab.cli prediction run --project <project> --config <project>/project-prediction.yaml`
- 按时间共享折、历史滞后与训练折内预处理执行；记录跳过可选依赖的原因。

## 优化
`python -m cumcm_lab.cli optimization run --project <project> --config <project>/project-optimization.yaml`
- 独立复算变量界、整数性、硬约束与目标，不信任求解器状态文本代替复核。
- bound/gap 缺失写 `UNKNOWN`；`PROVEN_GLOBAL_OPTIMUM` 须同时具备目标、决策域覆盖及排除更优区域证书；截断域 zero gap 记为 `BEST_OBSERVED`。
- `infeasible`/`unbounded`/失败时保留诊断并退回非零码，局部片段不等于 `PAPER_DRAFTED`。

## 综合评价
`cumcm-lab evaluation run --project <project> --config <project>/project-evaluation.yaml`（或 `python -m cumcm_lab.cli evaluation run ...`）
- 等权基线对照、方向/标准化与稳定性；警告按 `<BUNDLE_ROOT>/schemas/warning.schema.json` 冻结到 `warnings-snapshot.json`，未解决 `high` 警告阻断推进。

## 统计推断
`cumcm-lab statistics run --project <project> --config <project>/project-statistics.yaml`（或 `python -m cumcm_lab.cli statistics run ...`）
- 拆分前不拟合预处理；任务表图以 `<EXP>-<Q>-` 开头（`descriptive-statistics.csv` 与 `missingness-summary.csv` 除外），警告冻结到 `warnings-snapshot.json`。
- 总体概率或机会约束输出 `CERTIFIED_FEASIBLE / UNCERTAIN_BOUNDARY / INFEASIBLE`，边界不确定时按预算追加独立批次重算区间。
