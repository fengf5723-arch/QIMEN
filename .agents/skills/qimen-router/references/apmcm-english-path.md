# APMCM 英文赛路径

用途：参加亚太地区大学生数学建模竞赛（APMCM，Asia and Pacific Mathematical Contest in Modeling）时，在 QIMEN 中文国赛流程基础上的英文赛适配说明。以下以 **2026 年 APMCM 官方规范**为准整理，参赛提交前仍须核对当年最新官方通知，不确定条目不得当作既定硬规。

## 2026 官方结构与核心要求

- **第 1 页专用 Summary Sheet**：第 1 页独立作为 Summary Sheet，包含论文题目（Title）、英文摘要（Summary）和关键词（Keywords）；严格禁止出现队伍编号以外的个人信息、姓名或学校名称（第 1 页不放作者/指导教师/学校信息）。
- **第 2 页目录（Directory / Table of Contents）**：第 2 页独立放置自动生成的目录页（LaTeX 使用 `\tableofcontents` + `\clearpage`，Typst 使用 `#outline(...)` + `#pagebreak()`）。
- **第 3 页起正文（不超过 25 页）**：正文自第 3 页开始，**正文上限 25 页**（不含第 1 页 Summary Sheet、第 2 页目录页以及文末 Appendices）；附录（Appendices）不限页数，可放置推导细节、扩展图表与核心代码片段。
- **官方提交物与命名规范**：
  - 论文 PDF：`<Problem>apmcm<Team>.pdf`（例如 `Bapmcm26311360.pdf`）。
  - 支撑材料压缩包：`<Problem>apmcm<Team>fj.zip`（仅打包源码、派生结果表、图表与 `.tex`/`.bib` 源文件，严格排除原始数据与编译/Python 缓存）。
  - 独立 AI 使用声明 PDF：`<Problem>apmcm<Team>ai.pdf`（当年规则要求单独提交时附带；如实记录工具、用途与人工核对，不得提交占位文本）。
  - 参赛信息/控制表（Control Sheet）：按当年官方格式另行填写并随包核对，严禁把个人信息带入论文正文或 PDF 元数据。
- **严格匿名与页眉**：封面、Summary Sheet、目录、页眉页脚、正文、图表、代码注释及 PDF 元数据均不得出现学生姓名、指导教师姓名、学校或院系信息；第 2 页起页眉仅保留控制号与页码（如 `Team #ControlNumber`、`Page X of Y`）。
- **全英文图表与参考文献规范**：所有图表标题、坐标轴、单位、图例、注释、表头与脚注统一为地道学术英文，**零中文字符残留（零 CJK）**；英文专著 `[M]` 类参考文献必须标注页码范围（如 `pp. 12-45` 或 `: 12-45`）。
- **赛程与选题（核对当年赛制）**：常规为约 96 小时赛程、A/B/C 三题选一（A 题偏物理/机理/微分方程与非线性建模，B 题偏优化/控制/调度与离散决策，C 题偏数据分析/预测/统计或综合评价）。

## 与国赛（CUMCM）及美赛（MCM/ICM）的流程差异

| 方面 | CUMCM（国赛） | MCM/ICM（美赛） | APMCM（亚太赛，2026 规范） |
|---|---|---|---|
| 语言与首页 | 中文，第 1 页摘要 | 英文，第 1 页 Summary Sheet | 英文，第 1 页 Summary Sheet（含 Title / Summary / Keywords，禁身份信息） |
| 目录与页数 | 无目录，按当年国赛要求 | 全部内容合计不超过 25 页（代码计入） | 第 2 页目录（`\tableofcontents`）；第 3 页起正文 ≤ 25 页（不含摘要页、目录页与附录），附录不限页 |
| 命名与支撑包 | 按赛区/当年提交系统要求 | 控制号命名单 PDF（不另交支撑包） | `<Problem>apmcm<Team>.pdf`、`<Problem>apmcm<Team>fj.zip`、`<Problem>apmcm<Team>ai.pdf` + Control Sheet |
| 模板与导出 | `main.tex` / `typst/cumcm` | 英文模板 / `typst/mcm-icm` | `apmcm.tex` / `typst/apmcm`（`contest="APMCM"` / `language="en"`） |
| 参考文献与 AI 声明 | 按国赛规范 | `Report on Use of AI`（不计入 25 页） | 英文 `[M]` 专著须标页码（`pp. xx-yy`）；按当年要求提供独立 `<Problem>apmcm<Team>ai.pdf` |

## 96 小时英文赛节奏与协作边界（经验性）

1. **0–6 h（选题与数据体检，单主线）**：在单一主会话内通读英文题面与附件，完成逐字硬指标核对与物理/工业数据体检（定标漂移、量程截断、ZOH 拍频、丢帧跳变、单位冲突），锁定一题。
2. **6–24 h（零特征基线与核心求解，单主线）**：先跑通同组历史均值/进度对齐时间模板等零特征基线，新点子先过 5 分钟最小判别实验再展开，确保主模型同口径跑赢基线。
3. **24–54 h（模型深化与有界并发）**：仅在子任务真正独立且文件互斥时拆分为 2–3 个轻量工作单元（例如独立小问的敏感性实验、分模块高清英文绘图、支撑表整理），禁止臃肿多代理群。
4. **54–78 h（英文成文与 Summary Sheet）**：用自然学术英文完成全稿（豁免中文写作规范，零中文残留），按标准结构组织正文与附录，最后依据已冻结数字定稿第 1 页 Summary Sheet。
5. **78–96 h（独立对抗审稿、一键质检与封卷）**：先安排一次独立只读对抗式科学审查（异构模型或全新会话）排查混杂偏置、时间泄漏、边界插值虚增、基线胜率与漏答项；确认定稿后跑通统一 QA 与封卷命令，**收尾轮次凡改动 `.tex`（含纯文字微调）必须重编译并重跑 `qimen paper qa` 与 `qimen delivery pack`**。

## QIMEN v1.0.0 英文赛统一 CLI 入口

- **排版模板**：
  - LaTeX：`.agents/skills/qimen-typesetter/assets/templates/apmcm.tex`（已内置第 1 页 Summary Sheet、第 2 页 `\tableofcontents` 目录与第 3 页起正文结构，XeLaTeX / `latexmk -xelatex` 编译）。
  - Typst：`.agents/skills/qimen-typesetter/assets/templates/typst/apmcm/template.typ`（已内置第 1 页 Summary Sheet 与第 2 页 `#outline(...)` 目录）。
- **自定义脚本侧车采集（证据与哈希冻结）**：
  - `qimen manifest collect --project <项目目录>`（将 `src/*.py`、`outputs/tables/*.csv`、`figures/*` 采集登记到 `outputs/results-manifest.json`）。
  - `qimen manifest collect --project <项目目录> --verify`（封卷前校验冻结哈希零漂移）。
- **英文高清图自动质检**：
  - `qimen figure audit <图目录> --min-dpi 300 --english-only --strict`（检查分辨率 ≥ 300 DPI、空白风险、灰度打印对比度及零中文 CJK 字符）。
- **一键论文源码 + 措辞 + 视觉页数 QA**：
  - `qimen paper qa --tex <Problem>apmcm<Team>.tex --pdf <Problem>apmcm<Team>.pdf --contest apmcm --max-body-pages 25 --strict`（联动 `paper_check`、`language_lint` 与 `paper_visual_audit`，自动识别第 1 页 Summary Sheet、第 2 页目录与附录起始页，按正文 ≤ 25 页卡口校验并核查 `[M]` 专著页码、匿名性与零中文残留）。
- **合规封卷与独立 AI 声明**：
  - 需要生成独立 AI 声明模板时：`qimen delivery pack --project <项目目录> --contest apmcm --problem-code <Problem> --team-number <Team> --emit-ai-tex <Problem>apmcm<Team>ai.tex`。
  - 正式打包交付：`qimen delivery pack --project <项目目录> --contest apmcm --problem-code <Problem> --team-number <Team> --paper-pdf <Problem>apmcm<Team>.pdf --paper-tex <Problem>apmcm<Team>.tex --ai-pdf <Problem>apmcm<Team>ai.pdf --control-sheet <控制表> --strict`（自动按官方命名输出交付文件、剔除原始数据与编译缓存、核验 PDF 未落后于 `.tex` 并刷新 `DELIVERY_MANIFEST.md`）。
