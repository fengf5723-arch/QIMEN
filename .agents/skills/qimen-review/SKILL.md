---
name: qimen-review
description: "执行三段式确定性论文质检与独立对抗式科学审稿，输出带精确位置的问题与复验清单。主触发：审稿、查错、提交前检查、核对论文数字与页数。"
---

# 奇门·验章（三段质检与对抗审稿）

## 1. 只读审查原则与动态赛规对标

- 审稿只定位并报告问题、严重级别与修复复验办法，不静默偷改原稿；需补实验、重画图或改写正文时明确移交对应阶段。
- 先结合官方通知与联网核实的当年赛规确认 `contest-profile.json`（或 `--contest-config`）中的页数上限、语种、匿名规范与必交组件。

## 2. 第一层：确定性三段式门禁（`qimen paper qa`）

串联源码/引文/占位符静态检查（`paper check`）、数字溯源与反夸大语言核查（`paper lint`）及 PDF 2×2 联络表视觉审计（`paper visual-audit`）：

```bash
qimen manifest collect --project <dir> --verify
qimen figure audit <dir>/figures --strict
qimen paper qa --project <dir> --tex <main.tex> --pdf <main.pdf> [--contest <id>] [--contest-config <json>] --strict
qimen report --project <dir> --run
```

重点阻断：`outputs/results-manifest.json` 哈希漂移、模型指标张冠李戴、断引 `??`/`[?]`、页边距侵入、空白页、未嵌入字体、英文赛中文残留及正文超页（细则见 `<BUNDLE_ROOT>/references/typesetting-and-delivery.md`）。

## 3. 第二层：独立对抗式科学审稿（详见 `<BUNDLE_ROOT>/references/writing-and-deai.md`）

1. **答题与方法硬伤**：逐问核查是否漏答子要求、时间/分组切分是否数据泄漏、复杂模型是否真跑赢同口径简单基线、优化约束是否独立验算、相关/可行是否被夸大为因果/全局最优。
2. **反向提纲阅读**：不看预设大纲，仅凭实际正文、摘要、节首与主图表核查核心数值答案是否被埋没、推导是否跳步、图表是否先引后出现且自我闭环。
3. **闭环标准**：分别汇报“确定性门禁状态”“科学硬伤清单”与“赛规满足度”；缺关键证据或 `paper qa` 未过绝不判定可交卷。
