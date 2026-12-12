---
name: qimen-modeling
description: "审查数据、检索相近研究，与作者比较建模路线并设计简单基线和独立验证。主触发：建模、选模型、找论文灵感、比较方案、建立优化模型；实现运行交实验入口。"
---

# 奇门·立模

## 做什么与输入

从题目目标、信息与约束建立数学模型，保留忠实简单基线并比较 2–3 个机制不同的候选；原始数据只读。
- 选路线读 `<BUNDLE_ROOT>/references/models/model-selection.md`，文献启发读 [人机共创](../qimen-insight/references/human-insight-loop.md)。
- 分题型查 [各题型模型与诊断](references/domain-branches.md) 与 [常见题型方法](references/problem-type-playbooks.md)；设计完成后可用 [经验检查项](references/experience-card-checks.md) 对照验证缺口。
- 题面转模型协同入口：`qimen-local.cmd modeling run`（或 `-m cumcm_lab.qimen_cli modeling run`），详见 `<BUNDLE_ROOT>/docs/TWO_SYSTEMS.md`。

## 选线与最小判别门

1. 明确核心困难，区分数学模型与求解算法；硬约束写成精确不等式并用边界例子验算。
2. 文献启发提取可迁移机制并核对假设与适用边界；既找支持证据也检查相反解释。
3. 排除泄漏未来信息、不可得数据或无法检验的路线；保留简单基线，实际采用以本题验证结果为准。
   - 预测时逐列核实起点可用性。未来特征表须含同名日期列，逐期对应。先查首末日期，再核对回测与正式预测的训练窗口。按题号引用各实验的验证文件。
4. 大规模展开前按 `<BUNDLE_ROOT>/references/validation/model-validation.md` 先做最小判别实验（见 [各题型模型与诊断](references/domain-branches.md) 两道门槛）。
5. 仅在目标解释、作者已选模型或不可代填参数存在实质分歧时停下给备选、差异和建议。

## 完成标准

- 每问给出数学模型、同口径基线、淘汰/保留理由、关键假设、求解入口与独立验证方案（优化独立重算约束与目标）。
- 预处理与调参只看训练数据；设计、已运行、已验证三者分开，无可靠增益时采用简单方案。

默认轻量档；明说“精修/正式交付”再读 [精修细则](references/refine-mode.md)。

## 进度记录

开始与结束本阶段时运行 `<BUNDLE_ROOT>/qimen-local.cmd trace <PROJECT_ROOT> --skill qimen-modeling --event start|end --note "<简述>"`。
