# CUMCM Unseen Benchmark 基础设施

用途：对「此前没有针对性开发过」的赛题做端到端能力测试，回答——Skill 能否跑通、卡在哪、为什么卡、是否需要人工接管、哪个模块失败、是否发生模型路线切换、结果是否通过验证、消耗多少预算、修改后旧能力是否退化。

本目录**不**包含自动解题逻辑。runner 只负责建目录、写元数据、记录状态/失败/人工接管并生成 summary。

## 目录结构

```
benchmarks/
  README.md            本文件
  schema/              benchmark-case / benchmark-run / failure-taxonomy 契约
  cases/               每道 benchmark 赛题一个 JSON（按 benchmark-case.schema.json）
  runs/                每次 benchmark 运行一个子目录（run.json / failures.jsonl / interventions.jsonl / summary.json）
  reports/             跨 run 汇总报告（人工或脚本生成）
```

## 关键契约

- `schema/benchmark-case.schema.json`：case 定义（case_id、来源、年份、类别、是否 unseen、预算、状态）。
- `schema/benchmark-run.schema.json`：run 记录（9 个阶段状态、候选/选定模型、路线切换数、失败计数、人工接管、实验计数、final_status）。
- `schema/failure-taxonomy.json`：16 类失败分类与每条失败记录的 8 个字段。

运行时代码：`src/cumcm_lab/benchmark/`（纯标准库，无第三方依赖）。
测试：`tests/test_benchmark_model.py`、`tests/test_benchmark_runner.py`、`tests/test_benchmark_budget.py`。

## 约束

- run 目录一经创建不可覆盖；finalize 后记录不可修改（与 experiments 相同的不可变历史原则）。
- final_status 只允许枚举中的机器状态；不使用「国一/国二」等竞赛结果作为机器状态。
- 预算容器（`CompetitionBudget`）的默认值一律为 `TBD_BY_ARCHITECT`，由 v0.8.0 架构决策者确定。
- token/quota 等无法可靠获取的资源指标标记 `NOT AVAILABLE`，不伪造。

## 快速校验所有 case

```bash
python -m src.cumcm_lab.benchmark.runner   # 校验 benchmarks/cases/*.json
```
