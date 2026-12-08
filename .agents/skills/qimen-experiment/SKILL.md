---
name: qimen-experiment
description: "实现并实际运行已有模型，修复程序错误，保存日志和可复现结果。主触发：写代码跑一下、运行模型、修复报错、跑回测、用MATLAB跑、生成结果表。"
---

# 奇门·推演

## 做什么与输入

实现并真实运行已有模型，保存可复现证据：
- 先跑同口径简单基线，再用最小对照核对候选与口径后扩大实验。
- 预处理（插补、缩放、筛选、归一化）仅在训练集拟合；测试集只用于最终计分。
- 运行入口查 [各题型命令](references/domain-runs.md)，MATLAB 看 [实现说明](references/matlab-note.md)，判别实验见 `<BUNDLE_ROOT>/references/validation/model-validation.md`。
- 可续跑预测/优化入口：`qimen-local.cmd prediction run --agent` / `optimization run --agent`（或 `python -m cumcm_lab.qimen_cli`），详见 `<BUNDLE_ROOT>/docs/TWO_SYSTEMS.md`。

## 完成标准

- 每次运行保存独立编号、配置/数据哈希、种子、命令、退出码、日志与产物；失败也登记，不覆盖历史。
- 消融一次只改单一决策；未改进保留基线并写明原因；离散并列裁决用相对容差或精确 `Fraction` 邻域复核（`select_discrete_optimum` / `verify_discrete_optimum_neighborhood`）。
- 只有通过复核的结果进入 `outputs/results-manifest.json`；未运行绝不称成功。
- 需改变已选模型、放宽硬约束或删历史实验时停下问作者；常规报错修复与重跑继续。

默认轻量档；明说“精修/正式交付”再读 [精修细则](references/refine-mode.md)。

## 进度记录

开始与结束本阶段时运行 `<BUNDLE_ROOT>/qimen-local.cmd trace <PROJECT_ROOT> --skill qimen-experiment --event start|end --note "<简述>"`。
