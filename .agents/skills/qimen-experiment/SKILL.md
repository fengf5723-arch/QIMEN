---
name: qimen-experiment
description: "编写代码或调用五大内置引擎真实运行模型，完成基线对照、独立复核并锁定 SHA-256 结果账本。主触发：写代码求解、跑实验、修报错、跑回测、生成结果表。"
---

# 奇门·推演（求解与账本锁定）

## 1. 执行顺序与防泄漏铁律

- **先体检后运行**：首次执行用 `qimen doctor`（或快速冒烟 `qimen smoke`）确认 Python、求解器与环境无交叉污染；`data/raw/` 严格只读。
- **先基线后主模型**：按 `<BUNDLE_ROOT>/references/modeling-and-baselines.md` 先跑通同口径简单基线，再跑 5 分钟最小判别实验，通过后展开全量求解与单变量消融（每次消融仅改单一机制）。
- **折内严格隔离**：插补、编码、缩放与特征筛选仅在训练折拟合，测试集只做最终评估计分。

## 2. 自由代码与五大内置计算引擎

- **自由编写 Python / MATLAB 代码**：将定量结果表输出至 `outputs/tables/*.csv`，关键指标与运行参数保存为结构化 JSON/日志，保留随机种子与失败/否决实验记录。
- **五大内置引擎加速**（均支持 `qimen <engine> --help` 与 `run`）：
  `qimen prediction run` · `qimen optimization run` · `qimen evaluation run` · `qimen statistics run` · `qimen mechanistic run`。

## 3. 独立数值复核与账本冻结（入稿必过）

- **独立验算**：优化问题脱离求解器独立重算变量界、整数性与最大硬约束违约量，诚实区分证明最优（`OPTIMAL`）与限时可行（`FEASIBLE`），离散并列解用 `Fraction`/`Decimal` 精确复核；PDE 核查 `N` 与 `2N` 网格收敛与守恒残差；AHP 无真实来源矩阵绝不编造。
- **锁定 SHA-256 账本**：计算完成或重跑脚本后立即执行：
  ```bash
  qimen manifest collect --project <dir> --verify
  ```
  将脚本、结果表与图件指纹登记到 `outputs/results-manifest.json`（契约见 `<BUNDLE_ROOT>/schemas/result-manifest.schema.json`）。未真实运行的代码绝不声称已跑通；需放宽硬约束或更改主模型时停下请作者拍板。
