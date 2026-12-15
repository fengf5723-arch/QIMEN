# 科研图：25 套模板选型与视觉审计红线

每张图只回答一个具体科学问题；文字或三线表已足够表达时不凑图。图表只消费 `outputs/results-manifest.json` 中已登记的真实数据，绝不在绘图阶段凭空制造数字、置信带、显著性星号或因果箭头。

## 1. 25 套洁净室科研图模板（`qimen figure list` / `render`）

- **19 套基础模板**：`trend-uncertainty`、`model-comparison`、`residual-diagnostic`、`sensitivity-robustness`、`pareto-feasible-region`、`heatmap-ranking-stability`、`structure-path-2d3d`、`mechanism-strategy`、`threshold-phase`、`search-space-compression`、`distribution`、`parameter-contour`、`scatter-fit`、`bar-chart`、`boxplot`、`trajectory`、`coverage-region`、`surface-3d`、`convergence`。
- **6 套高密度组合模板**：`paired-raincloud`（配对云雨图）、`cv-roc-ci`（多折 ROC + 均值置信带）、`taylor-diagram`（多模型泰勒图）、`prediction-marginal-grid`（真值-预测边际联合图）、`corr-split-violin`（下三角相关热图 + 分组半小提琴）、`shap-summary-combo`（平均 `|SHAP|` 柱图 + 蜂群图）。

```bash
qimen figure list [--json]
qimen figure render --template <id> --data <data.json> --out <figures/fig1> [--profile single_column|double_column] [--dpi 300] [--formats png pdf svg] [--language zh|en] [--grayscale-preview]
```

## 2. 按论证角色选图

| 论证目标 | 首选模板组合 |
| --- | --- |
| 预测精度与误差结构 | `trend-uncertainty` → `residual-diagnostic` / `prediction-marginal-grid` |
| 最优方案、可行域与稳健性 | `parameter-contour` / `pareto-feasible-region` → `sensitivity-robustness` |
| 多模型与同口径基线对照 | `model-comparison`、`bar-chart`、`cv-roc-ci`、`taylor-diagram` |
| 评价权重扰动与排名稳定 | `heatmap-ranking-stability`（禁止把雷达图围成面积当作总分） |
| 分布差异、相关性与特征归因 | `paired-raincloud`、`boxplot`、`corr-split-violin`、`shap-summary-combo` |
| 物理轨迹、相变阈值与收敛 | `trajectory`、`coverage-region`、`threshold-phase`、`convergence`、`search-space-compression` |
| 机制架构与空间路径 | `mechanism-strategy`、`structure-path-2d3d`（定量图与矢量架构示意图严格分流） |

优先用 2D 等高线或切面把约束边界与极值讲透；仅当第三维确有独立几何/物理意义且不遮挡读数时才用 `surface-3d`。

## 3. 确定性视觉审计红线（`qimen figure audit`）

无论是模板出图还是自定义 Python / MATLAB 脚本出图，入稿前必须执行：

```bash
qimen figure audit <dir>/figures --min-dpi 300 [--english-only] --strict
```

1. **分辨率与排版尺寸**：位图输出 `>= 300 DPI`，关闭 `autolayout` 漂移，缩放到论文实际栏宽后字号、轴标题单位、图例与面板色条清晰无重叠。
2. **ITU-R BT.601 黑白打印灰度可读性**：转为灰度后色阶与多条曲线必须结合线型、标记或纹理仍可明确区分（可用 `--grayscale-preview` 导出 `<stem>.grayscale.png` 核验）。
3. **语种与英文赛零 CJK 残留**：中文赛默认规范中文标签；英文赛（MCM/ICM、APMCM 或 `english_only: true`）开启 `--english-only`，强制图题、轴标签、图例、文件名、PNG 元数据及 SVG/PDF 文本零中文字符。
4. **题型图注诚实度**：预测图必标训练/测试时间分界与基线；优化图区分可行解、松弛界与已证明最优解；确定性单次运行严禁伪造误差棒；空间示意坐标须明示“示意”，不得冒充真实地理测绘坐标。
