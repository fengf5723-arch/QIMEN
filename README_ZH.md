<div align="center">

<img src="docs/assets/showcase/qimen-banner.png" alt="QIMEN 奇门 — 面向 AI 智能体的证据驱动数学建模与出版级论文引擎" width="100%" />

# QIMEN · 奇门

### **「把大胆直觉，打磨成可证伪的模型、零漂移的数据与出版级论文。」**

*面向数学建模竞赛（**国赛 CUMCM · 美赛 MCM/ICM · 亚太 APMCM · MathorCup · 华为杯 · 华数杯**）与工科/数学毕业论文的开源证据门控建模、多求解器验证、出版级科研绘图与多引擎排版引擎——开箱即用适配 **Codex · Claude Code · Antigravity · DeepSeek Harness**。*

<p>
  <a href="README.md"><strong>English</strong></a> &nbsp;|&nbsp;
  <strong>简体中文</strong> &nbsp;|&nbsp;
  <a href="#端到端动态实战演示">动态演示</a> &nbsp;|&nbsp;
  <a href="#快速上手">快速上手</a> &nbsp;|&nbsp;
  <a href="#真实效果展示">效果展示</a> &nbsp;|&nbsp;
  <a href="#核心命令行速查">命令速查</a> &nbsp;|&nbsp;
  <a href="#13-个协同智能体技能">13 个技能</a> &nbsp;|&nbsp;
  <a href="docs/CONFERENCE_EXPORT.md">IEEE 会议转写</a>
</p>

<p>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-v1.4.4-0EA5E9?style=flat-square" alt="Version v1.4.4" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-10B981?style=flat-square" alt="License Apache-2.0" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/fengf5723-arch/QIMEN/ci.yml?branch=main&style=flat-square&label=CI" alt="CI Status" /></a>
  <a href="#13-个协同智能体技能"><img src="https://img.shields.io/badge/agent%20skills-13%20Skills-6366F1?style=flat-square" alt="13 Skills" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/stargazers"><img src="https://img.shields.io/github/stars/fengf5723-arch/QIMEN?style=flat-square&logo=github&color=F59E0B" alt="GitHub Stars" /></a>
</p>

<p>
  <code>421 个 Python 模块</code> &nbsp;·&nbsp;
  <code>13 个技能</code> &nbsp;·&nbsp;
  <code>25 套科研图模板</code> &nbsp;·&nbsp;
  <code>6 套 Typst 竞赛模板</code> &nbsp;·&nbsp;
  <code>30 份 JSON Schema 契约</code> &nbsp;·&nbsp;
  <code>2,300+ 项自动化测试</code>
</p>

</div>

---

## 端到端动态实战演示

五道确定性工程门禁终端流程示意——**`doctor`** → **`manifest collect --verify`** → **`paper deai`** → **`paper qa`** → **`delivery pack`** 端到端全绿闭环：

<p align="center">
  <img src="docs/assets/showcase/qimen-demo-flow.gif" alt="QIMEN v1.4.4 五步端到端动态终端演示" width="100%" />
</p>

<p align="center">
  <sub><em>1. 环境与工具链自检（<code>qimen doctor</code>）&nbsp;·&nbsp; 2. SHA-256 清单冻结（<code>qimen manifest collect --verify</code>）&nbsp;·&nbsp; 3. 零漂移去 AI 味文风门禁（<code>qimen paper deai --verify-against --strict</code>）&nbsp;·&nbsp; 4. 三段式 PDF/LaTeX 质检（<code>qimen paper qa</code>）&nbsp;·&nbsp; 5. 防漂移官方封卷（<code>qimen delivery pack</code>）</em></sub>
</p>

---

## 为什么需要 QIMEN？

直接让通用大模型“帮我写一篇数模论文”，几乎必然在评委和审稿人最在意的环节翻车：**代码重跑了正文数字却忘了改、训练集和测试集悄悄数据泄漏、复杂模型其实连简单基线都没跑赢、通篇 AI 模板腔套话、黑白打印图表全糊成一片、提交前才发现 LaTeX 缺字断引或正文超页。**

**QIMEN（奇门）**不是一套提示词套壳，而是一套**可执行的科学工程门禁框架**：直觉、洞察和最终判断永远归你，但每一个数据、求解器结果、图表、文风润色与成稿 PDF，都必须穿过确定性的检验卡口才能封卷。

| 核心维度 | 常见 AI 提示词套壳 | QIMEN 奇门引擎（`v1.4.4`） |
| --- | --- | --- |
| **数字溯源与零漂移** | 从对话记忆抄数字，深夜改完脚本正文悄悄过期 | 用 `results-manifest.json` 与 SHA-256 冻结表图与指标（`qimen manifest collect --verify`），论文数字逐项核验来源 |
| **基线纪律与负结果诚实** | 上来直接堆深度学习或复杂集成，不做同口径对照 | 强制先跑同口径简单基线（均值/等权/多数类/零特征进度模板），未达 `min_margin_over_baseline` 自动保留基线，并对负结果做残差归因 |
| **防数据泄漏与求解器复核** | 全表标准化造成泄漏；启发式或超时解硬写成“全局最优” | 折内严格插补/编码/缩放（支持分组与时序切分）；独立复算硬约束、最优间隙、PDE 网格收敛性与 `Fraction`/`Decimal` 精确有理数离散并列裁决 |
| **出版级多引擎排版** | 脆弱的单文件 `.tex` 片段，缺中文字体、断引、残留套话 | 四目标同步支持：**XeLaTeX** + **6 套原创 Typst 竞赛模板** + **DOCX** + 证据审计双栏 **IEEE `IEEEtran`** 会议论文转换器，原生支持英文赛带框匿名 `Policy Memo` |
| **图件与版面视觉质检** | 默认 Matplotlib 蓝红配图黑白一印分不清，PDF 靠肉眼翻页 | **25 套出版级科研图模板** + ITU-R BT.601 灰度对比度与 300 DPI / 零中文残留检查（`qimen figure audit`）+ PDF 2×2 带标视觉拼图质检（`qimen paper visual-audit`） |
| **作者主体性与思想留痕** | 模板腔话术覆盖掉团队自己的想法 | 原始直觉逐字冻结进 `idea_argument_trace`；严格区分**采用决定**、**科学证据**与**文字表达**，AI 干苦活，科学判断归人 |
| **学术去 AI 味自然度与零漂移硬锁** | 盲目“降重/改写”提示词常暗改实验数字、破坏公式，甚至虚构商业 AIGC 检测通过率 | 确定性 `qimen paper deai`（`--profile competition|thesis`）支持 `.tex` / `.md` / `.docx`（含长文本表格扫描与 Word 隐藏/删除修订跳过），排查公文骨架、密集分号长句、翻译腔与单调句长（`burstiness_cv`），输出段落级 `LOCKED` 外科改写工单，并用 `--verify-against --strict` 硬锁数字、公式、著者-出版年引文、图表交叉引用与结论强度——仅作透明学术文风诊断，绝不编造商业检测百分比 |

---

## 端到端工作流架构

从赛题原文与作者直觉出发，贯通求解器复核、出版级绘象、零漂移去 AI 味润色、四目标排版与防漂移封卷的 8 阶段闭环：

<p align="center">
  <img src="docs/assets/showcase/showcase-workflow-pipeline.png" alt="QIMEN 8 阶段端到端数学建模与论文出版架构图" width="100%" />
</p>

<details>
<summary><strong>查看文本版 Mermaid 流程图</strong></summary>

```mermaid
flowchart LR
    U["赛题原文与作者直觉"] --> S1["1-2. 选题拆题与悟理\nqimen-selection · analysis · insight"]
    S1 --> S2["3-4. 立模与多求解器推演\n多求解器 · PDE/ODE · 防泄漏 ML"]
    S2 --> S3["5. 出版级绘象与清单冻结\n25 套科研图 · BT.601 灰度 · SHA-256"]
    S3 --> S4["6. 证据绑定立论与零漂移显证\n数字溯源 · 去 AI 味门禁 · 反夸大审查"]
    S4 --> S5["7. 四目标出版排版\nXeLaTeX · 6 套 Typst · DOCX · IEEEtran"]
    S5 --> S6["8. 三段质检与防漂移封卷\n视觉拼图审计 · 干净支撑包 · 清单冻结"]
    S6 -. "证据不足或复核失败回流" .-> S2
    S6 -. "措辞与版面问题回流" .-> S4
```

</details>

---

## 真实效果展示

下方全部图片均为 **QIMEN 自身 Python 引擎在干净合成数据上实时渲染的 100% 原创输出**——无第三方截图、无手工修图。

### 1. 出版级多面板组合科研图（`25` 套 Matplotlib 模板）
内置 19 套经典科学图模板 + 6 套原创高密度组合图模板（`paired-raincloud`、`cv-roc-ci`、`taylor-diagram`、`prediction-marginal-grid`、`corr-split-violin`、`shap-summary-combo`），锁定 `figure.autolayout=False` 杜绝宿主机配置干扰，原生支持中/英双语学术字体与规范字号。

<p align="center">
  <img src="docs/assets/showcase/showcase-figures-gallery.png" alt="QIMEN 25 套出版级科研图模板效果合集" width="100%" />
</p>

### 2. 零漂移学术去 AI 味文风门禁（`qimen paper deai`）
由 `src/cumcm_lab/paper_strategy/deai_audit.py` 与 `_deai_docx_and_anchors.py` 驱动，支持 `--profile competition|thesis` 审计中/英文 `.tex`、`.md` 与 `.docx` 稿件（自动跳过 Word 隐藏/删除修订并扫描长文本表格单元）中的公文分点骨架、密集全角分号、高频 AI 套话、翻译腔、单调句长节律（`burstiness_cv`）及过度声称（`language_lint`），生成含 `LOCKED` 保护段的改写工单，并在改写后强制执行 **5 项科学硬保真锁**（`numbers`、`formulas`、`citations` 含著者-出版年、`crossrefs`、`claims`）。

<p align="center">
  <img src="docs/assets/showcase/showcase-deai-gate.png" alt="QIMEN 零漂移学术去 AI 味文风门禁前后对比与五重科学硬锁展示" width="100%" />
</p>

```bash
# 1）诊断 AI 模板腔与句长节律，生成含 LOCKED 保护段的改写工单
qimen paper deai paper/draft.tex --profile competition --emit-brief outputs/deai-brief.md --language auto

# 2）对照未改动原稿校验改写稿（.tex/.md/.docx，强制执行 5 项科学硬保真锁）
qimen paper deai paper/polished.tex --profile competition --verify-against paper/draft.tex --output outputs/deai-report.json --strict
```

> **诚实边界说明：** `style_risk_score` 仅为确定性的词汇、结构与句长节律（`burstiness_cv`）学术文风指标；它**绝不**编造商业 AIGC 检测器百分比，也**绝不**宣称可绕过任何第三方检测工具。

### 3. 黑白打印灰度质检 与 PDF 2×2 视觉拼图审计

<table>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>彩色 vs. ITU-R BT.601 黑白打印可读性质检</strong></p>
      <img src="docs/assets/showcase/showcase-grayscale-qa.png" alt="QIMEN ITU-R BT.601 灰度打印可读性质检" width="100%" />
      <p>通过 <code>export_figure(..., grayscale_preview=True)</code> 与 <code>qimen figure audit</code> 自动核查 300+ DPI 分辨率、空白/平淡图风险、色图与同轴多曲线灰度亮度区分度，并在美赛/亚太赛强制拦截中文字符残留（零 CJK）。</p>
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>PDF 逐页渲染与 2×2 带标视觉质检拼图单</strong></p>
      <img src="docs/assets/showcase/showcase-visual-audit.png" alt="QIMEN PDF 2x2 带标视觉质检拼图单" width="100%" />
      <p><code>qimen paper visual-audit</code> 与 <code>qimen paper qa</code> 自动为每页打上 <code>[OK]</code>/<code>[WARN]</code>/<code>[FAIL]</code> 标签，精准揪出 <code>??</code> / <code>[?]</code> / <code>\ref{</code> 断引碎片、页边距侵入、Standard-14 未嵌入字体与正文页数上限超限（如 2026 APMCM 扣除摘要/目录/附录后正文 ≤ 25 页）。</p>
    </td>
  </tr>
</table>

### 4. 零 JS 离线 8 阶段 × 分问闭环看板（`qimen timeline`）
自动汇总命令行留痕、项目真实表图产出以及 **Codex / Antigravity / DeepSeek Harness** 三端会话记录，按 `Q1..Qn` 逐问跟踪「基线 · 结果 · 验证 · 配图 · 入文」闭环状态——生成单个离线 HTML 文件，**零 JavaScript、零外部 CDN**。

<p align="center">
  <img src="docs/assets/showcase/showcase-timeline.png" alt="QIMEN 零 JS 离线 8 阶段与分问闭环看板" width="100%" />
</p>

---

## 快速上手

### 方式 A — Windows 一键全栈安装（PowerShell，推荐竞赛实战）

自动在独立 `.venv` 中安装 `.[modeling,solvers,figure-workflow]`、执行 `pip check`，并自动探测本机 MiKTeX / TeX Live 与 Git Perl 写入进程级入口（不污染系统全局 `PATH`）：

```powershell
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
.\install.ps1 -FullStack
.\qimen-local.cmd doctor --strict
```

### 方式 B — macOS / Linux / 跨平台标准安装（Python 3.10+）

```bash
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
./install.sh --full-stack                 # 或手动创建虚拟环境：python -m venv .venv && source .venv/bin/activate && pip install -e ".[modeling]"
source .venv/bin/activate
qimen doctor
```

### 零 TeX 跑通第一个自建合成 Demo

无需安装 TeX，也无需准备外部数据，直接在 4 天确定性仓库补货示例上体验「交接单校验 → 基线对照 → 方案运行 → 消融验证」完整闭环：

```powershell
# Windows PowerShell（自动写入仓库外的临时目录）
$demoProject = Join-Path $env:TEMP 'qimen-demo'
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project $demoProject --prepare-only
.\.venv\Scripts\qimen.exe solve --profile innovation_structure --project $demoProject --modeling-handoff (Join-Path $demoProject 'handoff.yaml') --handoff-validate-only
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project $demoProject --results-only
Get-Content -Encoding UTF8 (Join-Path $demoProject '用户结果/02_实验结果/结果摘要.md')
```

<details>
<summary>macOS / Linux Bash 复制即用命令</summary>

```bash
python examples/sequential_inventory/run_demo.py --project /tmp/qimen-demo --prepare-only
qimen solve --profile innovation_structure --project /tmp/qimen-demo --modeling-handoff /tmp/qimen-demo/handoff.yaml --handoff-validate-only
python examples/sequential_inventory/run_demo.py --project /tmp/qimen-demo --results-only
cat /tmp/qimen-demo/用户结果/02_实验结果/结果摘要.md
```

</details>

打开生成的 `结果摘要.md`，即可看到可复现的真实结果：固定补货基线总费用 **`22`**、按需补货方案 **`10`**、移除按需调整的消融实验 **`22`**（同时诚实标注结论仅限这 4 天合成数据且未做需求扰动稳健性测试）。

### 即插即用接入主流 AI 编程智能体

仓库根目录已内置 **[AGENTS.md](AGENTS.md)**、**[CLAUDE.md](CLAUDE.md)** 与 `.agents/skills/` 下的 **13 个技能**，打开项目即可自动识别：

| 智能体宿主 | 自动接入方式 | `qimen timeline` 进度看板回放 |
| --- | --- | --- |
| **Codex** | 自动读取 `AGENTS.md` + `.agents/skills/qimen-*` | 原生支持 `--session auto` 自动匹配 |
| **Claude Code** | 自动读取 `CLAUDE.md` → `AGENTS.md` + `.agents/skills/qimen-*` | 支持 CLI 自动留痕（`qimen-trace.jsonl`） |
| **Antigravity** | 自动发现 `.agents/skills/qimen-*` + `AGENTS.md` | 原生支持 `--session auto` 自动匹配 |
| **DeepSeek Harness (`dsh`)** | 加载 `AGENTS.md` + `.agents/skills/qimen-*` | 原生支持 `--session auto` 自动匹配 |

> **直接复制这句开场白给你的智能体：** *“请读取 `AGENTS.md` 并通过 `qimen-router` 调度。这是我的赛题、数据和初步直觉——请先保留我的原始假设，体检数据陷阱，建立同口径简单基线后再验证改进模型，所有正文数字必须绑定到 `outputs/results-manifest.json`。”*

---

## 核心命令行速查

奇门采用**「一主一辅」**参赛路径设计，开局无需在多套子命令之间纠结：

- **① 默认主路径（自由代码 + 5 步查账封卷门禁，通吃所有赛题）**：按赛题机理自由编写 Python 或 MATLAB 求解代码产出 CSV 结果表与图表，随后穿过五道核心门禁——`qimen doctor`（体检工具链）→ `qimen manifest collect --verify`（冻结并核验表图 SHA-256 账本）→ `qimen figure audit`（核查 300 DPI、黑白打印灰度与零中文残留）→ `qimen paper deai` & `qimen paper qa`（防改反去 AI 味硬锁与三段式 PDF/LaTeX 质检）→ `qimen delivery pack` & `qimen report`（官方命名打包与离线交卷体检驾驶舱）。
- **② 标准题型内置加速引擎（按需选用）**：若赛题小问恰好属于标准时间序列预测、线性/混合整数规划、多指标综合评价或统计推断，可直接调用 `qimen prediction run`、`qimen optimization run`、`qimen evaluation run` 或 `qimen statistics run` 获得开箱即用的同口径基线对照与防泄漏切分；工科与数学毕业论文始终独立走 `thesis` 入口。

| 使用场景 | 命令（`v1.4.4` 实测可用） |
| --- | --- |
| **1. 环境与工具链自检** | `qimen doctor` *（严格/JSON 输出：`qimen doctor --strict --json`）* |
| **2. 自定义脚本清单冻结与漂移核验** | `qimen manifest collect --project ./my-project` &nbsp;/&nbsp; `qimen manifest collect --project ./my-project --verify` |
| **3. 科研图分辨率、灰度与零中文质检** | `qimen figure audit outputs/figures --min-dpi 300 --english-only --strict` |
| **4a. 零漂移学术去 AI 味诊断与硬锁校验** | `qimen paper deai paper/draft.tex --profile competition --emit-brief outputs/deai-brief.md` &nbsp;/&nbsp; `qimen paper deai paper/polished.tex --verify-against paper/draft.tex --strict` |
| **4b. 三段式一键论文质检** *（格式/引用 + 语言审查 + PDF 视觉审计）* | `qimen paper qa --tex paper/main.tex --pdf paper/main.pdf --contest apmcm --max-body-pages 25 --strict` |
| **5a. 赛事官方命名封卷、支撑压缩包与匿名 AI 声明** | `qimen delivery pack --project ./my-project --contest apmcm --problem-code B --team-number 260001 --emit-ai-tex paper/ai_declaration.tex --strict` |
| **5b. 离线单文件网页版「论文交卷体检驾驶舱」** | `qimen report --project ./my-project --run` *（生成零外链 `outputs/qimen-report.html`，含红框越界标注与 SHA-256 数据账本）* |
| **按需：四大标准题型内置加速引擎** | `qimen prediction run` / `qimen optimization run` / `qimen evaluation run` / `qimen statistics run` *（附 `--project ./my-project --config ...`）* |
| **扩展：PDF 2×2 带标视觉拼图与字体/边距审查** | `qimen paper visual-audit paper/main.pdf --out outputs/visual-audit --grid 2x2 --max-body-pages 25 --require-embedded-fonts --html` |
| **扩展：模块化原创 Typst 导出** *（支持 6 大竞赛模板）* | `qimen paper export-typst paper/draft.md --out outputs/typst-paper --contest apmcm --problem-code B --team-number 260001` |
| **扩展：零 JS 8 阶段 × 分问实时进度看板** | `qimen timeline ./my-project --session auto --watch 5` |
| **扩展：竞赛论文转双栏 IEEE `IEEEtran` 会议论文** | `qimen conference convert --source ./my-project --output ./ieee-paper` &nbsp;/&nbsp; `qimen conference audit --dir ./ieee-paper --json` |

---

## 13 个协同智能体技能

`.agents/skills/` 下的 **13 个技能** 各司其职，所有确定性科学计算、检验与排版均由 `src/cumcm_lab/` 统一承接，不在 Skill 文档里拼凑易错的散装脚本：

| 序号 | 技能 ID | 奇门雅称 | 所属阶段 | 核心职责 |
| :-: | --- | --- | --- | --- |
| 1 | `qimen-router` | 奇门·门枢 | 总控调度 | 识别任务并路由到对应专业入口，统筹 72 小时竞赛节奏与有界并发 |
| 2 | `qimen-selection` | 奇门·择势 | 赛前选题 | 结合题面、附件与队伍技术栈评估 A/B/C 题可验证风险（不预测奖项） |
| 3 | `qimen-analysis` | 奇门·观象 | 拆题体检 | 逐字拆解小问硬指标，排查五大物理/工业数据陷阱，区分事实与假设 |
| 4 | `qimen-insight` | 奇门·悟理 | 直觉共创 | 用大白话把作者原始灵感打磨成有条件、可证伪的候选模型与判别方向 |
| 5 | `qimen-modeling` | 奇门·立模 | 建模设计 | 衔接历史题与文献启发，强制先过零特征模板基线门与 5 分钟判别实验门 |
| 6 | `qimen-experiment` | 奇门·推演 | 实验复核 | 驱动多求解器真实运行，独立复算可行性、最优间隙与精确有理数并列裁决 |
| 7 | `qimen-figure` | 奇门·绘象 | 科研出图 | 调度 25 套出版级科研图模板、BT.601 灰度质检与英文赛零中文约束 |
| 8 | `qimen-argument` | 奇门·立论 | 论文撰写 | 依据真实清单按「痛点→机制→公式→增益→边界」脊柱起草与统稿 |
| 9 | `qimen-trust` | 奇门·显证 | 摘要润色 | 在不改数字、公式、引用与结论强度的前提下优化摘要、结果与政策备忘录表达，并执行零漂移去 AI 味自然度润色（`qimen paper deai`） |
| 10 | `qimen-review` | 奇门·验章 | 双层审稿 | 严格分离确定性格式门禁（`qimen paper qa`）与独立只读对抗式科学审稿 |
| 11 | `qimen-typesetter` | 奇门·成章 | 出版排版 | 统筹 XeLaTeX、6 套原创 Typst 模板与 DOCX 排版编译与公式表格精修 |
| 12 | `qimen-delivery` | 奇门·封卷 | 打包交付 | 按官方命名生成交付包、剔除原始大文件与缓存、防漂移冻结清单与 IEEE 转写 |
| 13 | `qimen-coach` | 奇门·传习 | 训练带教 | 讲解建模方法、基线设计、统计检验原理，并带队完成赛后复盘与迁移练习 |

<details>
<summary><strong>展开查看：多求解器计算栈、25 套科研图模板与 7 套 MATLAB 合成示例</strong></summary>

- **优化求解与精确复核（`src/cumcm_lab/optimization/`、`mechanistic/`）**：
  - 支持 **SciPy HiGHS**（默认）、**OR-Tools**（`pywraplp` GLOP/SCIP/CBC 与 CP-SAT 排程）、**PuLP**（HiGHS/CBC）、**CVXPY**（QP/SOCP/凸规划）及原生 **HiGHSpy**。
  - 强制独立复算边界、整数性与硬约束，诚实区分零间隙 `OPTIMAL` 与非零间隙 `FEASIBLE`，并用 `Fraction`/`Decimal` 精确有理数裁决消除离散枚举/动态规划的浮点求和漂移。
- **机理仿真与不确定性传播（`src/cumcm_lab/mechanistic/`）**：
  - 1D 输运-扩散-反应守恒有限体积 MOL PDE 求解器（Dirichlet/Neumann/Robin 边界、`N` vs. `2N` 网格收敛与质量守恒校验）、ODE 刚性校核与 SVD 参数可识别性标定、Owen 扰动 Sobol 全局灵敏度（`S1`/`ST`）、对偶变量蒙特卡洛（Student-t 与 Wilson 区间）。
- **防泄漏机器学习与综合评价（`src/cumcm_lab/statistics/`、`evaluation/`、`prediction/`）**：
  - 折内严格插补、编码与标准化（支持 `StratifiedKFold`、`GroupKFold`、`StratifiedGroupKFold`、`TimeSeriesSplit`）；自动与 `majority_class` / `logistic_l2` 基线对照；Bootstrap ARI 聚类稳定性选优；熵权法、CRITIC、TOPSIS、AHP（无显式来源矩阵失败关闭）与 DEA CCR（保留等权基线）。
- **25 套出版级 Matplotlib 科研图模板（`src/cumcm_lab/figures/`）**：
  - **19 套核心模板**：`trend-uncertainty`、`model-comparison`、`residual-diagnostic`、`sensitivity-robustness`、`pareto-feasible-region`、`heatmap-ranking-stability`、`structure-path-2d3d`、`mechanism-strategy`、`threshold-phase`、`search-space-compression`、`distribution`、`parameter-contour`、`scatter-fit`、`bar-chart`、`boxplot`、`trajectory`、`coverage-region`、`surface-3d`、`convergence`。
  - **6 套原创多面板组合模板**：`paired-raincloud`、`cv-roc-ci`、`taylor-diagram`、`prediction-marginal-grid`、`corr-split-violin`、`shap-summary-combo`。
- **7 套自建合成 MATLAB 参考工作流（`examples/matlab/`）**：选址优化、车间作业调度、牛顿冷却 ODE、OLS 回归、排队排班仿真、时间序列预测、TOPSIS 综合评价。

</details>

---

## 双轨架构：数学建模竞赛（`qimen`）+ 工科/数学毕业论文（`thesis`）

两套工作流共用底层证据核验核心，但项目状态、模板与审查标准**严格隔离，互不串味**（详见 **[THESIS.md](THESIS.md)** 与 **[docs/TWO_SYSTEMS.md](docs/TWO_SYSTEMS.md)**）：

| 工作流轨道 | 命令行入口 | 适用场景 | 原生交付目标与核心机制 |
| --- | --- | --- | --- |
| **竞赛轨** | `qimen` | **国赛 CUMCM · 美赛 MCM/ICM · 亚太 APMCM · MathorCup · 华为杯 · 华数杯** | XeLaTeX + **6 套原创 Typst 模板** + DOCX + **IEEE `IEEEtran`** 会议转换器；官方命名封卷（`<Problem>apmcm<Team>.pdf`/`fj.zip`/`ai.pdf`）、正文页数上限门禁、带框匿名 `Policy Memo` 及 `129` 条国赛历史题元数据索引 |
| **毕业论文轨** | `thesis` | **工科 / 数学本硕毕业论文**（`--type engineering` / `--type mathematics`） | SymPy 常规推导（`thesis derive`）、`HUMAN_PROOF_REVIEW` 证明审查与 `HUMAN_REWRITE_REVIEW` 忠实改写记录、学校自定义 LaTeX/DOCX 模板绑定、长周期多 run 修订留痕——绝不套用竞赛小问模板或计时器 |

---

## 四条不可妥协的科学底线

每一条 QIMEN 工作流都受 **[AGENTS.md](AGENTS.md)** 中的四条硬底线约束：

1. **逐问有据可答**：每个小问都给出明确答案和对应计算结果；局部工作如实声明覆盖范围与未完成项。
2. **强制基线对照**：任何复杂模型必须与同口径简单基线（均值、等权、多数类或零特征进度模板）正面比较，并说明增加复杂度的理由。
3. **数字图件零漂移**：论文中的每个数字与图表都能回溯到 `outputs/results-manifest.json` 和真实运行日志；未运行不写成已运行，未验证不写成已验证。
4. **结论严禁夸大与编造**：相关不写成因果，启发式/限时解不写成全局最优；绝不编造数据、文献、专家打分矩阵或作者观点。

> **诚实边界声明：** QIMEN 是科学严谨性工程护栏，不是“自动拿国一”的魔法按钮。它**不会**替代人类科研判断、不会在无人工审查下认证非平凡数学证明，也不对审稿录用或 EI 检索作任何承诺。外部工具（`xelatex`、`typst`、`MATLAB`、`OriginPro`）仅做如实探测，绝不静默安装；历史赛题目录仅含 `129` 条结构化题面元数据索引，不包含任何第三方原始 PDF 或私密附件。

---

## 文档导航

| 读者角色 | 推荐入口 |
| --- | --- |
| **第一次上手** | [从这里开始](docs/beginner/00_START_HERE.md) · [第一次运行](docs/beginner/02_FIRST_RUN.md) · [读懂实验结果](docs/beginner/05_READ_RESULTS.md) · [生成论文示例](docs/beginner/06_BUILD_PAPER.md) · [常见错误与 FAQ](docs/beginner/07_COMMON_ERRORS.md) |
| **建模与写作进阶** | [竞赛与毕业论文双系统](docs/TWO_SYSTEMS.md) · [IEEE 英文会议论文转写](docs/CONFERENCE_EXPORT.md) · [ChatGPT + QIMEN 协作](docs/CHATGPT_WITH_QIMEN.md) · [精修交付档说明](docs/refine-mode.md) · [中文建模交接单](templates/建模交接单.md) |
| **工程架构与维护** | [系统架构](docs/architecture.md) · [发布验证状态](docs/RELEASE_STATUS.md) · [完整产品参考](docs/advanced/PRODUCT_REFERENCE.md) · [开发者文档](docs/developer/README.md) · [版本更新记录](CHANGELOG.md) |

---

## 路线图

- [ ] **PyPI 正式发包（`pip install qimen`）**：随 GitHub Releases 同步发布签名 wheel 与源码包。
- [ ] **盲测对照基准套件**：发布未见合成题与公开赛题的配对 A/B 基准，量化 QIMEN 门禁对防泄漏与数字保真度的收益。
- [ ] **更多学术会议/期刊转写目标**：在现有 IEEE `IEEEtran` 证据审计转换器之外扩展 Springer LNCS 与 Elsevier 模板。
- [ ] **跨宿主 MCP 实时观测连接器**：提供原生 MCP 工具直接查询 `results-manifest.json`、视觉拼图报告与实时进度流。

---

## 参与贡献

欢迎任何形式的贡献——无论是新的原创科研图模板、求解器适配器、竞赛排版模板、文档改进还是 Bug 反馈！

- 跨平台开发环境、测试命令与 PR 规范请查看 **[CONTRIBUTING.md](CONTRIBUTING.md)**。
- 请遵守社区 **[行为准则](CODE_OF_CONDUCT.md)**，安全与竞赛隐私披露见 **[SECURITY.md](SECURITY.md)**。
- 发现问题或有新模板建议？欢迎提交 [GitHub Issue](https://github.com/fengf5723-arch/QIMEN/issues)。

---

## 引用格式（BibTeX）

如果 QIMEN 帮助了你的数学建模竞赛、可复现研究或学术排版流程，可在 GitHub 右侧点击 **"Cite this repository"**（基于 **[CITATION.cff](CITATION.cff)**）或使用以下 BibTeX 引用：

```bibtex
@software{qimen2026,
  title   = {QIMEN: Evidence-Driven Mathematical Modeling, Verification, and Publication Engine for AI Agents},
  author  = {QIMEN Contributors},
  year    = {2026},
  version = {1.4.4},
  license = {Apache-2.0},
  url     = {https://github.com/fengf5723-arch/QIMEN}
}
```

---

## Star History

<a href="https://star-history.com/#fengf5723-arch/QIMEN&Date">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="https://api.star-history.com/svg?repos=fengf5723-arch/QIMEN&type=Date&theme=dark" />
    <source media="(prefers-color-scheme: light)" srcset="https://api.star-history.com/svg?repos=fengf5723-arch/QIMEN&type=Date" />
    <img alt="Star History Chart" src="https://api.star-history.com/svg?repos=fengf5723-arch/QIMEN&type=Date" width="100%" />
  </picture>
</a>

---

## 开源许可

本项目基于 **Apache License 2.0** 协议开源。详见 **[LICENSE](LICENSE)**、**[NOTICE](NOTICE)** 与 **[THIRD_PARTY_NOTICE.md](THIRD_PARTY_NOTICE.md)**。
