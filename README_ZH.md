<div align="center">

<img src="docs/assets/showcase/qimen-banner.png" alt="QIMEN 奇门 — 面向 AI 智能体的证据驱动数学建模与出版级论文引擎" width="100%" />

# QIMEN · 奇门 `2.0.0`

### **「把大胆直觉，打磨成可证伪的模型、零漂移的数据与出版级论文。」**

*面向数学建模竞赛（**国赛 CUMCM · 美赛 MCM/ICM · 亚太 APMCM · MathorCup · 华为杯 · 华数杯**及动态新赛规）与工科/数学毕业论文的开源证据门控建模、五大求解引擎、出版级科研绘图与四目标排版工具链——原生适配 **Codex · Claude Code · Antigravity · DeepSeek Harness**。*

<p>
  <a href="README.md"><strong>English</strong></a> &nbsp;|&nbsp;
  <strong>简体中文</strong> &nbsp;|&nbsp;
  <a href="#端到端动态实战演示">动态演示</a> &nbsp;|&nbsp;
  <a href="#动态赛规优先-contest-profilejson">动态赛规</a> &nbsp;|&nbsp;
  <a href="#快速上手">快速上手</a> &nbsp;|&nbsp;
  <a href="#核心命令行速查">命令速查</a> &nbsp;|&nbsp;
  <a href="#13-个极简协同智能体技能">13 个技能</a> &nbsp;|&nbsp;
  <a href="docs/CONFERENCE_EXPORT.md">IEEE 会议转写</a>
</p>

<p>
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/version-v2.0.0-0EA5E9?style=flat-square" alt="Version v2.0.0" /></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-10B981?style=flat-square" alt="License Apache-2.0" /></a>
  <a href="pyproject.toml"><img src="https://img.shields.io/badge/python-3.10%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.10+" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/fengf5723-arch/QIMEN/ci.yml?branch=main&style=flat-square&label=CI" alt="CI Status" /></a>
  <a href="#13-个极简协同智能体技能"><img src="https://img.shields.io/badge/agent%20skills-13%20Skills-6366F1?style=flat-square" alt="13 Skills" /></a>
  <a href="https://github.com/fengf5723-arch/QIMEN/stargazers"><img src="https://img.shields.io/github/stars/fengf5723-arch/QIMEN?style=flat-square&logo=github&color=F59E0B" alt="GitHub Stars" /></a>
</p>

<p>
  <code>&lt;= 14,500 行精炼核心（瘦身 ~10×）</code> &nbsp;·&nbsp;
  <code>13 个极简技能 + 4 份核心卡</code> &nbsp;·&nbsp;
  <code>5 大计算引擎</code> &nbsp;·&nbsp;
  <code>25 套科研图模板</code> &nbsp;·&nbsp;
  <code>6 套 Typst + LaTeX 模板</code> &nbsp;·&nbsp;
  <code>动态赛规注入</code>
</p>

</div>

---

## 端到端动态实战演示

五道确定性工程门禁终端闭环——**`doctor`** → **`manifest collect --verify`** → **`figure audit`** → **`paper deai` & `paper qa`** → **`delivery pack` & `report`**：

<p align="center">
  <img src="docs/assets/showcase/qimen-demo-flow.gif" alt="QIMEN 五步端到端动态终端演示" width="100%" />
</p>

<p align="center">
  <sub><em>1. 环境体检（<code>qimen doctor</code>）&nbsp;·&nbsp; 2. SHA-256 账本锁定（<code>qimen manifest collect --verify</code>）&nbsp;·&nbsp; 3. 300 DPI / 灰度 / 零中文图检（<code>qimen figure audit --strict</code>）&nbsp;·&nbsp; 4. 防改反去 AI 味与三段式质检（<code>qimen paper deai</code> + <code>qimen paper qa</code>）&nbsp;·&nbsp; 5. 官方命名封卷与体检驾驶舱（<code>qimen delivery pack</code> + <code>qimen report</code>）</em></sub>
</p>

---

## 为什么升级到 QIMEN 2.0.0？

通用大模型直写数模论文最易在评委严查处翻车：**重跑代码后正文数字漂移、训练与测试集数据泄漏、复杂模型没跑赢朴素基线、通篇 AI 模板腔、黑白打印图表糊成一片、交卷前才发现 LaTeX 断引或超页。**

**QIMEN 2.0.0** 彻底砍掉繁琐冗余的状态机仪式（核心代码从 14.2 万行精炼至 **`<= 14,500` 行**，零模块循环依赖，`< 1 KB` 根级 `AGENTS.md` + 13 个 30 行级技能卡让 AI 一眼秒懂），把算力集中在真正决定成败的**科学硬门禁与动态赛规适配**上：

| 核心维度 | 常见 AI 提示词套壳 | QIMEN `2.0.0`（AI 最简可读 · 动态赛规优先） |
| --- | --- | --- |
| **动态赛规适配** | 硬编码过时页数与命名，遇当年新规就误报 | 结合官方材料 + 联网核实最新赛规，10 行 `contest-profile.json` 或 `--contest-config` 即时覆盖语种、页数、目录、AI 声明与官方命名模板 |
| **数字溯源与零漂移** | 凭上下文记忆抄数字，深夜改代码后正文过期 | `qimen manifest collect --verify` 锁定表、图与脚本 SHA-256 到 `outputs/results-manifest.json`，`qimen paper lint` 核验模型归属 |
| **基线纪律与防泄漏** | 上来硬堆复杂模型，全表归一化偷看未来数据 | 强制同口径简单基线对照 + 5 分钟最小判别实验；折内严格插补/缩放，优化独立复算硬约束与 `Fraction`/`Decimal` 精确并列裁决，PDE 核查 `N` vs `2N` 网格收敛 |
| **科研图与版面视觉质检** | 默认配图黑白打印不可读，PDF 靠肉眼翻查 | **25 套出版级科研图模板**（`qimen figure list/render`）+ BT.601 灰度与 300 DPI / 零 CJK 审计（`qimen figure audit`）+ PDF 2×2 拼图质检（`qimen paper visual-audit`） |
| **五重硬锁去 AI 味** | 盲目改写暗改实验指标、破坏公式或吹嘘假通过率 | `qimen paper deai` 支持 `.tex`/`.md`/`.docx`（`--profile competition\|thesis`），导出 `LOCKED` 工单并用 `--verify-against --strict` 硬锁 `numbers`/`formulas`/`citations`/`crossrefs`/`claims` |
| **四目标排版与官方封卷** | 单文件 `.tex` 易断引缺字，手工压缩易带入私密缓存 | **XeLaTeX** + **6 套原创 Typst 模板** + **DOCX** + 双栏 **IEEE `IEEEtran`** 会议转换器；`qimen delivery pack --strict` 自动过滤原始数据与缓存生成官方命名包 |

---

## 动态赛规优先（`contest-profile.json`）

除内置 `cumcm`、`mcm-icm`、`apmcm`、`mathorcup`、`huaweibei`、`huashubei` 六大赛事基线外，接手任意比赛或遇到当年新规时，只需结合官方通知在项目根目录或 `outputs/` 放一份 10 行 `contest-profile.json`（或传入 `--contest-config <path>`），即可一键贯通质检、排版与封卷：

```json
{
  "contest_id": "apmcm",
  "display_name": "2026 APMCM",
  "language": "en",
  "english_only": true,
  "default_max_body_pages": 25,
  "default_max_total_pages": null,
  "recommends_toc": true,
  "placeholder_team_tokens": ["APMCM0000"],
  "book_page_policy": "apmcm_m_marker",
  "ai_declaration_policy": "placeholder_warning",
  "paper_pdf_template": "{problem}apmcm{team}.pdf"
}
```

---

## 真实效果展示

以下展示图均由 **QIMEN 自身 Python 引擎在自建合成数据上直接渲染产出**，零第三方截图、零手工修图：

<p align="center">
  <img src="docs/assets/showcase/showcase-workflow-pipeline.png" alt="QIMEN 端到端数学建模与论文出版流水线" width="100%" />
</p>

### 1. 25 套出版级科研图模板（19 基础 + 6 高密度组合模板）

涵盖 `paired-raincloud`、`cv-roc-ci`、`taylor-diagram`、`prediction-marginal-grid`、`corr-split-violin`、`shap-summary-combo` 等高信息密度构图，支持 `qimen figure list` 与 `qimen figure render` 一键调用：

<p align="center">
  <img src="docs/assets/showcase/showcase-figures-gallery.png" alt="QIMEN 25 套科研图模板画廊" width="100%" />
</p>

### 2. 零漂移去 AI 味文风门禁（`qimen paper deai`）

<p align="center">
  <img src="docs/assets/showcase/showcase-deai-gate.png" alt="QIMEN 零漂移去 AI 味门禁前后对照" width="100%" />
</p>

```bash
qimen paper deai paper/draft.tex --profile competition --emit-brief outputs/deai-brief.md --language auto
qimen paper deai paper/polished.tex --profile competition --verify-against paper/draft.tex --output outputs/deai-report.json --strict
```

### 3. 黑白打印灰度审查 & PDF 2×2 拼版视觉质检 & 离线进度看板

<table>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>彩色 vs. ITU-R BT.601 灰度可读性质检</strong></p>
      <img src="docs/assets/showcase/showcase-grayscale-qa.png" alt="QIMEN 灰度可读性质检" width="100%" />
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>PDF 2×2 带标视觉拼图质检</strong></p>
      <img src="docs/assets/showcase/showcase-visual-audit.png" alt="QIMEN PDF 2x2 视觉质检联络表" width="100%" />
    </td>
  </tr>
</table>

<p align="center">
  <img src="docs/assets/showcase/showcase-timeline.png" alt="QIMEN 零 JS 8 阶段进度看板" width="100%" />
</p>

---

## 快速上手

### 方式 A — Windows 一键全栈安装（PowerShell）

```powershell
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
.\install.ps1 -FullStack
.\qimen-local.cmd doctor --strict
.\qimen-local.cmd smoke
```

### 方式 B — macOS / Linux / 跨平台标准安装（Python 3.10+）

```bash
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
./install.sh --full-stack     # 或手动安装：python -m venv .venv && source .venv/bin/activate && pip install -e ".[modeling]"
source .venv/bin/activate
qimen doctor
qimen smoke
```

### 零 TeX 最小合成示例与仓库一键体检

```bash
python -B examples/minimal/run_smoke.py
python -B scripts/check_repo.py
```

### 即插即用接入 AI 编程智能体

仓库根目录内置 `< 1 KB` **[AGENTS.md](AGENTS.md)**（及 **[CLAUDE.md](CLAUDE.md)**）、`.agents/skills/qimen-*` **13 个技能卡**与 `references/*.md` **4 份百行核心参考卡**，在 **Codex · Claude Code · Antigravity · DeepSeek Harness** 中打开即可自动发现。

---

## 核心命令行速查

QIMEN 2.0.0 统一收口到清晰的 `qimen`（兼容别名 `cumcm-lab`）、`thesis` 与 `conference` 入口：

| 类别 | 命令（`v2.0.0`） |
| --- | --- |
| **环境与冒烟** | `qimen doctor [--strict] [--json]` &nbsp;·&nbsp; `qimen smoke` |
| **五步门禁 ① 锁结果账本** | `qimen manifest collect --project <dir>` &nbsp;·&nbsp; `qimen manifest collect --project <dir> --verify` |
| **五步门禁 ② 25 套科研图与审计** | `qimen figure list` &nbsp;·&nbsp; `qimen figure render --template <id> --data <a.json> --out <fig>` &nbsp;·&nbsp; `qimen figure audit <dir>/figures --min-dpi 300 [--english-only] --strict` |
| **五步门禁 ③ 五重硬锁去 AI 味** | `qimen paper deai <draft> --profile competition\|thesis --emit-brief <brief.md>` &nbsp;·&nbsp; `qimen paper deai <new> --verify-against <draft> --strict` |
| **五步门禁 ④ 三段式论文质检** | `qimen paper qa --project <dir> --tex <main.tex> --pdf <main.pdf> [--contest <id>] [--contest-config <json>] --strict` *（亦支持单跑 `paper check` / `paper lint` / `paper visual-audit`）* |
| **五步门禁 ⑤ 官方封卷与体检报告** | `qimen delivery pack --project <dir> --contest <id> --problem-code <P> --team-number <T> --strict` &nbsp;·&nbsp; `qimen report --project <dir> --run` |
| **多引擎排版与会议转写** | `qimen paper export-typst` / `export-latex` / `export-docx` / `to-conference` &nbsp;·&nbsp; `qimen conference convert` / `audit` |
| **五大标准题型计算引擎** | `qimen prediction run` &nbsp;·&nbsp; `qimen optimization run` &nbsp;·&nbsp; `qimen evaluation run` &nbsp;·&nbsp; `qimen statistics run` &nbsp;·&nbsp; `qimen mechanistic run` *（均支持 `--help`）* |
| **离线进度看板与留痕** | `qimen timeline <dir> [--session auto]` &nbsp;·&nbsp; `qimen trace <dir> --skill <name> --event start\|end` |
| **独立毕业论文轨（`thesis`）** | `thesis init --project <dir> --type engineering\|mathematics` &nbsp;·&nbsp; `thesis derive --expression <expr>` &nbsp;·&nbsp; `thesis build --project <dir>` &nbsp;·&nbsp; `thesis status --project <dir>` |

---

## 13 个极简协同智能体技能

每个 `SKILL.md` 均精炼至 **25–45 行**，零状态机废话，所有确定性计算与检验均由 `src/cumcm_lab/` 承载：

| # | 技能 ID | 名称 | 核心职责 |
| :-: | --- | --- | --- |
| 1 | `qimen-router` | 奇门·门枢 | 总控分流、动态赛规接入、五步查账主线与有界并发统筹 |
| 2 | `qimen-selection` | 奇门·择势 | 联网核实当年赛规，结合队伍能力评估候选题基线与完赛风险 |
| 3 | `qimen-analysis` | 奇门·观象 | 拆解逐问硬指标与交付约束，排查五大物理/工业数据初检陷阱 |
| 4 | `qimen-insight` | 奇门·悟理 | 公开文献结构启发，用大白话将作者原始直觉转为可证伪数学假设 |
| 5 | `qimen-modeling` | 奇门·立模 | 强制同口径简单基线门与 5 分钟最小判别实验门，设计防泄漏验证 |
| 6 | `qimen-experiment` | 奇门·推演 | 驱动自由代码或五大内置引擎求解、独立复核约束并锁定 SHA-256 账本 |
| 7 | `qimen-figure` | 奇门·绘象 | 调度 25 套出版级科研图模板，执行 300 DPI、灰度与零中文严格审计 |
| 8 | `qimen-argument` | 奇门·立论 | 按五步论证脊柱与冻结账本起草正文、评委视角摘要与量化政策备忘录 |
| 9 | `qimen-trust` | 奇门·显证 | 在五重科学保真硬锁下优化表达并执行 `qimen paper deai` 去模板腔 |
| 10 | `qimen-typesetter` | 奇门·成章 | 统筹 XeLaTeX、6 套原创 Typst 模板与 DOCX 排版编译及版面预检 |
| 11 | `qimen-review` | 奇门·验章 | 结合 `qimen paper qa` 三段式门禁与独立只读对抗式科学审稿定位硬伤 |
| 12 | `qimen-delivery` | 奇门·封卷 | 官方命名防漂移打包、干净支撑 ZIP 过滤、离线体检报告与 IEEE 转写 |
| 13 | `qimen-coach` | 奇门·传习 | 建模方法教学、基线与检验原理解析及赛后迁移复盘 |

---

## 文档与核心参考卡导航

| 类别 | 文档入口 |
| --- | --- |
| **总则与双轨指南** | [AGENTS.md](AGENTS.md) · [毕业论文指南（THESIS.md）](THESIS.md) · [竞赛与毕业论文双轨说明](docs/TWO_SYSTEMS.md) · [IEEE 英文会议论文转写](docs/CONFERENCE_EXPORT.md) |
| **4 份核心参考卡** | [建模、基线与防泄漏](references/modeling-and-baselines.md) · [25 套科研图与视觉红线](references/figure-and-visual-rules.md) · [写作与五重硬锁去 AI 味](references/writing-and-deai.md) · [多引擎排版与动态赛规封卷](references/typesetting-and-delivery.md) · [技能路由索引](references/routing-index.yaml) |
| **工程架构与治理** | [系统架构（2.0.0）](docs/architecture.md) · [结果清单 Schema](schemas/result-manifest.schema.json) · [一站式仓级门禁](scripts/check_repo.py) · [贡献指南](CONTRIBUTING.md) · [更新日志](CHANGELOG.md) |

---

## 引用格式（BibTeX）

```bibtex
@software{qimen2026,
  title   = {QIMEN: Evidence-Driven Mathematical Modeling, Verification, and Publication Engine for AI Agents},
  author  = {QIMEN Contributors},
  year    = {2026},
  version = {2.0.0},
  license = {Apache-2.0},
  url     = {https://github.com/fengf5723-arch/QIMEN}
}
```

---

## 开源许可

本项目基于 **Apache License 2.0** 协议开源。详见 **[LICENSE](LICENSE)**、**[NOTICE](NOTICE)** 与 **[THIRD_PARTY_NOTICE.md](THIRD_PARTY_NOTICE.md)**。
