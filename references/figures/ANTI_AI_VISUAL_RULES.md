# Anti-AI Visual Rules

> 检测和压制"AI 生成感"的检查清单。Anti-AI Visual Critic 的规则来源；
> 审图提示词由 `src/cumcm_lab/visual_evidence/critic.py` 生成，不单独维护副本。
> 原则：检查的目的不是挑剔风格，而是防止装饰掩盖"图是否在讲数学"。

## A. 装饰风险（出现即扣分，出现于数据图即 HIGH）

| 检查项 | 判定 |
| --- | --- |
| 渐变 / 发光 / 大面积阴影 | 数据图中禁止；示意图背景禁止 |
| 过度圆角、商业 UI 卡片 | 禁止 |
| 科技装饰元素、无含义图标 | 禁止 |
| 假 3D（透视不承载信息） | 禁止；3D 仅当几何本身是结论 |
| 海报式大标题、Dashboard 化 | 禁止 |
| 无意义多色（>5 语义色） | 禁止；语义色须全篇一致 |

## B. 信息风险

| 检查项 | 判定 |
| --- | --- |
| 主结论不一眼可见 | CHANGE：加直接标注或简化 |
| 信息过载（>2 个并列结论） | CHANGE：拆分或合并到附录 |
| 颜色承担过多含义 | CHANGE：形状/线型/标签冗余编码 |
| 图例过多或远离数据 | CHANGE |
| 无必要背景网格 | REMOVE |
| 与正文重复 / 与其他图重复 | REMOVE 或 MERGE |
| 图把表格复读一遍 | REMOVE，除非展示表格没有的规律 |

## C. 学术风险（任一出现即不可冻结）

| 检查项 | 判定 |
| --- | --- |
| 坐标轴单位缺失 | MISSING |
| 变量/符号未定义 | MISSING |
| 坐标尺度误导（截断、非线性未声明） | CHANGE + 图注说明 |
| y 轴截断无说明 | CHANGE |
| 样本点与拟合线混淆 | CHANGE：双编码区分 |
| 不确定区间缺失（登记重复存在时） | MISSING |
| 不确定区间伪造（无登记重复） | REMOVE（硬规则） |
| 图中数字与正文/结果清单不一致 | 退回，冻结前必须一致 |

## D. 判定输出

检查后输出结构化 `FIGURE_VERDICT`（schema：`schemas/figure-critique.schema.json`）：

- `CLAIM`：图实际支撑的结论；与声明 claim 偏离时优先修图而不是改 claim。
- `KEEP / REMOVE / CHANGE / MISSING`：具体到元素。
- `PAPER_VALUE`：HIGH 支撑核心论证 / MEDIUM 辅助 / LOW 建议删除或降级附录。
- `AI_STYLE_RISK`：LOW / MEDIUM / HIGH。
- `EVIDENCE_CLARITY`：0–100，评委不读正文时能读出结论的程度。
- `EXEMPLAR_LEVEL`：BELOW / CLOSE / STRONG，相对优秀论文**原则级**水准。
- `BENCHMARK`：十维分数（claim_clarity、mathematical_relevance、
  information_density、figure_type_suitability、annotation_quality、
  academic_consistency、paper_integration、ai_style_risk_inverse、
  reproducibility、exemplar_similarity，各 0–10）。

## E. 修复纪律

- 最多 3 轮修复（`MAX_VISUAL_REPAIR_ROUNDS = 3`）。
- 每轮必须指明"本轮解决了什么"；连续两轮只有轻微美化即停。
- 删除优先于美化：无法回答"这张图证明什么"的图，REMOVE 而不是重画得更好看。
