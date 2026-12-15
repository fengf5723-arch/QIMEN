---
name: qimen-figure
description: "基于已冻结结果清单调用 25 套科研图模板或自定义绘图，并通过 300 DPI、灰度与零中文严格审计。主触发：画论文图、改科研图、25套模板选型、图表质检。"
---

# 奇门·绘象（科研绘图与视觉质检）

## 1. 证据绑定与语种赛规

- 只消费 `outputs/results-manifest.json` 中已核实的实验数据，绝不在绘图环节编造数值、伪造确定性结果的误差棒或添加未经检验的显著性标记；文字或表格已足够清晰时不硬凑图。
- 按当年赛规或 `contest-profile.json` 决定语种：中文赛默认规范中文标签；英文赛（MCM/ICM、APMCM 或 `english_only: true`）所有图题、轴标签、图例、注释与文件名必须全英文且零中文（零 CJK）残留。

## 2. 25 套科研图模板与矢量架构分流（详见 `<BUNDLE_ROOT>/references/figure-and-visual-rules.md`）

- **定量数据图（19 基础 + 6 高密度组合模板）**：涵盖 `trend-uncertainty`、`residual-diagnostic`、`pareto-feasible-region`、`sensitivity-robustness`、`heatmap-ranking-stability` 及 `paired-raincloud`、`cv-roc-ci`、`taylor-diagram`、`prediction-marginal-grid`、`corr-split-violin`、`shap-summary-combo` 等：
  ```bash
  qimen figure list
  qimen figure render --template <id> --data <data.json> --out <dir>/figures/<name> --dpi 300 --grayscale-preview [--language zh|en]
  ```
- **非数据路线/机制示意图**：使用 `mechanism-strategy` 模板或可编辑矢量 SVG/Draw.io 导出，严禁用低清截图充当架构图；优先 2D 呈现约束与极值，不滥用遮挡读数的 3D 图。

## 3. 出图必过门禁（`qimen figure audit`）

所有模板图或自定义 Python / MATLAB 图件导出后，必须执行并全绿通过：

```bash
qimen figure audit <dir>/figures --min-dpi 300 [--english-only] --strict
qimen manifest collect --project <dir> --verify
```

逐张核查：`>= 300 DPI`、无空白/平淡图、ITU-R BT.601 黑白打印灰度可区分（结合线型/标记/纹理）、英文赛零 CJK 残留，以及缩放到论文实际栏宽后无文字重叠与裁切。
