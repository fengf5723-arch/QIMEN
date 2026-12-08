# QIMEN `v1.0.0` Open-Source Launch & Star-Growth Playbook

> **Ground-Truth Policy**: Every number, command, capability, and limitation in this playbook is strictly grounded in QIMEN `v1.0.0`'s verified codebase (`421` Python modules, `256` test files (`253` `test_*.py` suites, `2,300+` automated tests), `13` Agent Skills, `30` JSON Schemas, `25` Matplotlib figure templates, `6` Typst contest templates, `129` CUMCM historical metadata records, Apache-2.0). Never invent fake awards, fake benchmarks, fake commercial AIGC detector percentages, or bypass claims when adapting copy.

Related references: [README.md](../README.md) · [README_ZH.md](../README_ZH.md) · [CHANGELOG.md](../CHANGELOG.md) · [RELEASE_STATUS.md](RELEASE_STATUS.md)

---

## 1. GitHub Repository Settings (Copy-Paste Ready)

### Repository `About` Description (155 chars, <= 160 limit)

```text
Evidence-driven mathematical modeling & publication engine for AI agents: 13 skills, baseline gates, 25 figure templates, LaTeX/Typst/IEEE & visual PDF QA.
```

### Website URL

```text
https://github.com/fengf5723-arch/QIMEN#readme
```

### 15 High-Traffic GitHub Topics

```text
mathematical-modeling, ai-agents, agent-skills, scientific-computing, reproducible-research, scientific-visualization, latex, typst, codex, claude-code, cumcm, mcm-icm, academic-writing, optimization, python
```

### Social Preview Image

Upload `docs/assets/showcase/social-preview.png` (`1280×640`) under **Settings → General → Social preview** so every share on X, Reddit, WeChat, Zhihu, and Slack displays a crisp preview card.

---

## 2. GitHub `v1.0.0` Release Notes (Ready to Publish)

### English Release Notes

```markdown
## QIMEN v1.0.0 — First Public Apache-2.0 Open-Source Release

**QIMEN (奇门)** is an evidence-driven mathematical modeling, scientific verification, and publication engine built for human + AI agent collaboration (plug-and-play with **Codex**, **Claude Code**, **Antigravity**, and **DeepSeek Harness**).

> **Turn bold intuition into falsifiable models, verifiable numbers, and publication-ready papers.**

### Highlights in `v1.0.0`

- **Apache-2.0 Open-Source, Standalone Wheel & Fast Startup**: Full Apache-2.0 licensing (`LICENSE`, `NOTICE`, `THIRD_PARTY_NOTICE.md`), clean-room cross-platform XeLaTeX/Typst/DOCX typesetting stack, standalone `pip install` wheel support (embedding runtime schemas, figure patterns, and contest templates with built-in `qimen doctor` & `qimen smoke`), PEP 562 lazy loading (15×–35× faster CLI/package startup), `install.sh` + `install.ps1` cross-platform setup, original synthetic visual showcase assets (`docs/assets/showcase/`), and Windows + Ubuntu (`Python 3.10–3.13` + `ruff`) CI/Release workflows.
- **Zero-Drift Anti-AI-ese Academic Style Gate (`qimen paper deai`)**: Deterministic EN/ZH audit (`src/cumcm_lab/paper_strategy/deai_audit.py` + `_deai_docx_and_anchors.py`) across `.tex` / `.md` / `.docx` (skipping hidden/deleted Word runs and scanning long table-cell prose) with `--profile competition|thesis`, paragraph-level `LOCKED` surgical briefs, and **5 hard post-rewrite preservation locks** (`numbers`, `formulas`, `citations` including author-year locks, `crossrefs`, `claims`) via `--verify-against --strict`. Transparent style indicator only — never fabricates commercial AIGC detector percentages or claims to bypass external screening tools.
- **Unified Paper QA & Anti-Drift Delivery CLI**:
  - `qimen paper qa`: 3-stage deterministic QA combining `paper_check` (LaTeX/template/citation checks), `language_lint` (anti-overclaim & scientific wording audit), and `paper_visual_audit` (page-by-page PDF rendering, margin/font/markup debris checks, blocking page/body-page limits, and 2×2 labeled contact sheets).
  - `qimen manifest collect --verify`: Captures custom-script outputs (`outputs/tables/*.csv`, figures, scripts) into schema-validated `sidecar_artifacts` with SHA-256 drift verification.
  - `qimen figure audit`: Deterministic QA checking DPI >= 300, blank/flat risk, ITU-R BT.601 grayscale readability, and zero CJK residue for English venues.
  - `qimen delivery pack`: Clean official contest packaging (`CUMCM` / `MCM-ICM` / `APMCM` / `MathorCup`), PDF freshness anti-drift check, and `--emit-ai-tex` anonymous AI disclosure template.
- **2026 APMCM Official Structure Alignment**: Page 1 Summary Sheet, Page 2 Directory/Contents (`apmcm.tex` & `typst/apmcm/template.typ`), Page 3+ Main Body <= 25 pages excluding front matter and unlimited Appendices (`--max-body-pages 25`), `[M]` book reference page checks, and framed anonymous `Policy Memo` across XeLaTeX PDF and DOCX.
- **Publication-Grade Visuals, Typst & IEEE Export**:
  - `25` publication-grade Matplotlib figure templates (including 6 composite multi-panel templates) with ITU-R BT.601 colormap + pairwise line-series grayscale readability checks.
  - `6` clean-room Typst contest templates (`cumcm`, `mcm-icm`, `apmcm`, `mathorcup`, `huaweibei`, `huashubei`) verified across 76/76 math conversion test formulas on Typst `0.13.7` and `0.15.2`.
  - Standalone competition-to-IEEE two-column English conference converter (`qimen conference convert` / `qimen conference audit`) with synced `references.bib` and claim-evidence ledger.
- **Real-Time Zero-JS Progress Dashboard**: `qimen timeline` generates an offline 8-stage × per-question (`Q1..Qn`) HTML checkpoint dashboard with zero JavaScript or CDN dependencies.

### Quick Install

```bash
git clone https://github.com/fengf5723-arch/QIMEN.git
cd QIMEN
python -m venv .venv
# Linux / macOS: source .venv/bin/activate
# Windows:       .\.venv\Scripts\Activate.ps1
pip install -e ".[modeling]"
qimen smoke
```

### Honest Scope & Engineering Boundaries

- Human authors remain responsible for scientific assumptions, model trade-offs, and contest-specific judgment calls.
- `qimen paper deai` provides a deterministic lexical & sentence-rhythm (`burstiness_cv`) indicator plus hard scientific preservation locks only; it never fabricates commercial AIGC percentages or claims to bypass external screening tools.
- Optional host binaries (`xelatex`, `pdflatex`, `latexmk`, `perl`, `typst`, `MATLAB`, `OriginPro`) are discovered on demand and never silently installed.
- See `docs/RELEASE_STATUS.md` for full verified test scope and uncovered scenarios (including unseen live blind A/B pairings).
```

### 中文版 Release Notes（可直接附在同一 Release 下半部分）

```markdown
---

## 中文发布说明 · QIMEN v1.0.0 首次 Apache-2.0 公开开源

**QIMEN（奇门）** 是一套面向人机协同的数学建模、科学验证与学术出版引擎（原生兼容 **Codex**、**Claude Code**、**Antigravity** 与 **DeepSeek Harness**），核心定位是：**把作者的大胆直觉，打磨成可证伪的模型、零漂移的数据与出版级论文。**

### 核心亮点

1. **纯净 Apache-2.0 开源、独立 Wheel 开箱即用与 15×–35× 懒加载提速**：补齐完整 `LICENSE` / `NOTICE` / `THIRD_PARTY_NOTICE.md`，完成洁净室排版重构、独立 `.whl` 运行资产打包（内置 `qimen doctor` / `qimen smoke` 与核心模板/Schema）、PEP 562 懒加载秒开、`install.sh` + `install.ps1` 双平台脚本及 Windows + Ubuntu (`Python 3.10–3.13` + `ruff`) 双平台 CI，并原生生成 5 步动态终端演示 GIF（`qimen-demo-flow.gif`）、8 阶段全链路架构图（`showcase-workflow-pipeline.png`）与去 AI 味前后对比图（`showcase-deai-gate.png`）。
2. **零漂移学术去 AI 味自然度门禁（`qimen paper deai`）**：确定性扫描 `.tex`/`.md`/`.docx`（自动跳过 Word 隐藏/删除修订并覆盖长表单元格文本）的中/英高频套话、公文分点骨架、翻译腔、密集分号与单调句长（`burstiness_cv`），支持 `--profile competition|thesis` 双档与段落级 `LOCKED` 外科改写工单，改写后以 `--verify-against --strict` 强锁 100% 数字、公式、文献引用（含著者-出版年）、图表交叉引用与结论强度；严格坚持诚实边界，仅作透明学术文风指标，绝不编造商业 AIGC 检测百分比或宣称绕过外部检测。
3. **一键三段式论文门禁与防漂移封卷 CLI**：
   - `qimen paper qa`：串联 LaTeX/模板/引用校验、过度声称语言审查与 PDF 逐页渲染视觉审计（输出带 `[OK]`/`[WARN]`/`[FAIL]` 标贴的 2×2 拼图单，支持正文页数硬限）。
   - `qimen manifest collect --verify`：为自定义建模脚本产物登记 SHA-256 冻结清单，防止“改了代码忘改论文数字”。
   - `qimen figure audit`：自动核查图件 DPI >= 300、空白/低对比度风险、ITU-R BT.601 黑白打印灰度区分度与英文赛零中文残留。
   - `qimen delivery pack`：按赛事命名自动打包干净支撑材料（排除原始数据与编译缓存）、校验 PDF 新鲜度并支持 `--emit-ai-tex` 生成独立匿名 AI 使用声明模板。
4. **2026 APMCM 官方规范对齐与双排版引擎**：内建 6 套洁净室 Typst 模板（国赛/美赛/亚太杯/MathorCup/华为杯/华数杯）、XeLaTeX/DOCX 带框政策备忘录（`Policy Memo`），以及竞赛论文转 IEEE 双栏英文会议论文工具（`qimen conference convert`）。
5. **25 套出版级科研图模板 + 零 JS 进度看板**：内置 6 套多面板组合图与灰度亮度核验；`qimen timeline` 实时输出 8 阶段 × 分小问（`Q1..Qn`）离线 HTML 进度总览。

> **诚实边界**：QIMEN 负责工程严谨性、基线纪律、防数据泄漏、零漂移校验与学术自然度诊断（`qimen paper deai` 仅作确定性文风指标，不宣称商业 AIGC 检测通过率），核心灵感、科学假设与重大模型取舍仍由作者把关；不承诺任何赛事获奖或期刊/会议录用。详见 `docs/RELEASE_STATUS.md`。
```

---

## 3. Ready-to-Post Multi-Platform Launch Copy

### (a) 知乎深度专栏文章（技术长文 · 高收藏高转 Star）

**备选标题（推荐前两个）**：
1. 《我开源了一套给 AI Agent 用的数学建模与论文验证引擎：如何根治大模型“编数字、忘基线、AI 模板腔与乱排版”？》
2. 《开源 QIMEN 奇门 v1.0.0：421 个模块、13 个技能、25 套科研图模板 + 零漂移去 AI 味门禁，让 AI 写数模论文不再靠“玄学 Prompt”》

**正文模板**：

> **开篇直击痛点**
>
> 过去一年，很多同学尝试直接用 ChatGPT / Claude / Codex 辅助打国赛、美赛、亚太杯，甚至写工科/数学毕业论文。用过的人几乎都踩过同一批坑：
>
> 1. **数字漂移（Number Drift）**：代码跑出 `RMSE = 4.12`，正文里写着 `3.89`，摘要里还留着上一版的 `4.05`；
> 2. **只有炫技没有基线**：一上来就堆 Transformer / 复杂启发式算法，却连最简单的历史均值、等权打分或线性规划基线都没在同口径下跑赢；
> 3. **悄悄数据泄漏与不可行解**：时序预测随机切分、标准化在交叉验证外全量拟合、优化求解器超时给个可行解却在正文大谈“全局最优”；
> 4. **交稿前 3 小时排版崩盘**：LaTeX 断引 `[?]`、图件黑白打印糊成一团、超正文页数上限、支撑材料里混进几百 MB 缓存与原始数据。
>
> Prompt 写得再长，也挡不住大模型在长对话里“记混数字”和“顺嘴吹牛”。真正能治本的，不是更长的提示词，而是**把确定性的验证门禁、证据清单与排版审计做成真正的工程引擎**。
>
> 今天，我把打磨了多个版本的 **QIMEN（奇门）v1.0.0** 以 **Apache-2.0** 协议完整开源：
> 👉 GitHub：`https://github.com/fengf5723-arch/QIMEN`
>
> ---
>
> **一、QIMEN 不是“全自动代写机”，而是人机协同的科研工程底座**
>
> QIMEN 的设计哲学只有一句话：**「把大胆直觉，打磨成可证伪的模型、零漂移的数据与出版级论文。」**
>
> 灵感、关键假设与重大取舍始终属于作者；QIMEN 通过 **13 个协作型 Agent 技能**（原生适配 Codex、Claude Code、Antigravity、DeepSeek Harness）与 **421 个 Python 模块**，把最容易出错的科学工程环节全部加上确定性护栏：
>
> - **四条不可退让的科学底线**：
>   1. 每个小问都有闭环答案与证据路径，未完成明确说明；
>   2. 复杂模型必须与同口径简单基线正面比较，跑不赢就诚实保留基线或做残差归因；
>   3. 论文数字与图表必须溯源到 `outputs/results-manifest.json`，未运行绝不写成已运行；
>   4. 相关不写成因果，超时/启发式解不写成全局最优，绝不编造文献或数据。
>
> ---
>
> **二、v1.0.0 六个最硬核的工程特性（全部可独立 CLI 运行）**
>
> 1. **零漂移学术去 AI 味文风门禁（`qimen paper deai`）**：普通“帮我润色/降 AI 味”提示词最怕改着改着把 `RMSE = 0.0412` 改丢、把公式改坏或把相关写成因果。QIMEN 用确定性规则扫描中英高频 AI 套话、翻译腔、僵硬连接词、清单式散文与单调句长（`burstiness_cv`），输出改写工单（`--emit-brief`），改写后通过 `--verify-against <原稿> --strict` 强锁 **5 项科学硬锚点**（数字、公式、文献引用、图表交叉引用、结论强度）。需要坦诚说明：它只做透明的学术文风与节奏诊断，绝不编造商业 AIGC 检测百分比，也不宣称绕过任何外部检测系统。
> 2. **三段式论文一键联合门禁（`qimen paper qa`）**：一条命令依次跑完 LaTeX 语法/引用/模板规则校验（`paper_check`）、科学语言防过度声称审计（`language_lint`），以及 PDF 逐页渲染视觉质检（`paper_visual_audit`）——自动抓取空白页、文字层未渲染源码（`**...**`、`[?]`）、页边距侵入、未嵌入字体与正文页数上限，并生成带 `[OK]`/`[WARN]`/`[FAIL]` 标贴的 2×2 拼图单。
> 3. **防数字漂移伴生清单（`qimen manifest collect --verify`）**：就算你用自己的自定义脚本跑实验，也能一键给结果表、图件与脚本打上 SHA-256 冻结指纹，交付前复查是否发生漂移。
> 4. **25 套出版级科研图模板 + 黑白打印灰度质检（`qimen figure audit`）**：内置雨云图、带 95% CI 的交叉验证 ROC、泰勒图、边际预测诊断网格、半小提琴相关矩阵、SHAP 组合图等 6 套高密度多面板模板；强制按 ITU-R BT.601 检查色图与同轴多曲线的灰度亮度区分度，以及 DPI >= 300 和英文赛零中文残留。
> 5. **LaTeX + Typst + DOCX + IEEE 会议论文全链路**：内置 6 套洁净室 Typst 竞赛模板（国赛/美赛/亚太杯/MathorCup/华为杯/华数杯，公式转换在 Typst 0.13.7/0.15.2 双版 76/76 实测零报错），支持 2026 APMCM 官方页数与带框 `Policy Memo` 排版；赛后还能用 `qimen conference convert` 把竞赛成果重构为双栏 `IEEEtran` 会议论文骨架与同步 `references.bib`。
> 6. **零 JS 实时进度看板 + 防翻车封卷（`qimen timeline` & `qimen delivery pack`）**：离线生成 8 阶段 × 分小问（`Q1..Qn`）HTML 闭环进度墙；封卷自动过滤缓存/原始数据、核验 PDF 新鲜度并支持 `--emit-ai-tex` 生成匿名 AI 使用声明模板。
>
> *（推荐插入 7 组官方原创可视化素材：开篇放动态终端演示 `docs/assets/showcase/qimen-demo-flow.gif`，架构节放 `docs/assets/showcase/showcase-workflow-pipeline.png`，特性节依次放 `docs/assets/showcase/showcase-deai-gate.png`、`docs/assets/showcase/showcase-figures-gallery.png`、`docs/assets/showcase/showcase-grayscale-qa.png`、`docs/assets/showcase/showcase-visual-audit.png`、`docs/assets/showcase/showcase-timeline.png`）*
>
> ---
>
> **三、30 秒上手体验（macOS / Linux / Windows 通用）**
>
> ```bash
> git clone https://github.com/fengf5723-arch/QIMEN.git
> cd QIMEN
> python -m venv .venv
> pip install -e ".[modeling]"
> qimen smoke
> ```
>
> 想先看一次完整对照与消融演示，可以直接运行自带的自建仓库补货示例（`examples/sequential_inventory/run_demo.py`），无需配置 TeX 环境。
>
> ---
>
> **四、坦诚交代边界（我们不吹牛）**
>
> - QIMEN 是工具与工程护栏，**不能替代你的数学洞察**，也不保证任何赛事获奖或论文录用；
> - `qimen paper deai` 仅提供确定性的学术文风与句长节奏（`burstiness_cv`）诊断及五重保真硬锁，不编造商业 AIGC 检测百分比，也不宣称绕过任何第三方检测工具；
> - 尚未完成大规模未见真题的受控盲测 A/B 对照（已在 `docs/RELEASE_STATUS.md` 如实写明）；
> - 本机外部工具（XeLaTeX、Typst、MATLAB 等）均按需探测，绝不静默篡改你的系统环境。
>
> 如果你也在做数学建模、可复现科研或 AI Agent 工程化，欢迎去 GitHub 点个 Star 试跑，也欢迎提交新图件模板、竞赛模板或边界测试 PR！
> 👉 `https://github.com/fengf5723-arch/QIMEN`

---

### (b) 小红书图文爆款笔记（高互动、强视觉、直接照发）

**标题备选（<= 20 字，高点击）**：
- `开源了！把AI数模防瞎编工具做成引擎🔥`
- `数模/科研党救星！开源一套零漂移论文质检神器`
- `告别AI乱编数据！我开源了奇门数模引擎(Apache2)`

**配图顺序（共 8 张，全部使用仓库原创生成图，零版权风险；若发 6 图可保留前 6 张）**：
1. **封面图**：`docs/assets/showcase/social-preview.png`（深蓝极客风卡片，清晰展示标题与核心标签）
2. **图 2（全局架构）**：`docs/assets/showcase/showcase-workflow-pipeline.png`（8 阶段全链路工作流架构图——配字：从拆题立模到防漂移封卷，一眼看懂全流程）
3. **图 3（去 AI 味硬锁）**：`docs/assets/showcase/showcase-deai-gate.png`（去 AI 味前后对比 + 5 项科学硬保真锁——配字：清掉 AI 套话翻译腔，同时硬锁 100% 数字/公式/引用不漂移）
4. **图 4（颜值杀器）**：`docs/assets/showcase/showcase-figures-gallery.png`（6 套顶刊风组合图拼盘——配字：25 套科研图模板，拒绝默认蓝红折线图）
5. **图 5（干货反差）**：`docs/assets/showcase/showcase-grayscale-qa.png`（彩色 vs BT.601 灰度对比——配字：自动验黑白打印，再也不怕评委打印糊成一团）
6. **图 6（硬核质检）**：`docs/assets/showcase/showcase-visual-audit.png`（2×2 PDF 带标 `[OK]`/`[WARN]` 审计拼图——配字：交稿前一键抓空白页、超页、断引、溢边距）
7. **图 7（团队神器）**：`docs/assets/showcase/showcase-timeline.png`（8 阶段 × Q1..Qn 进度看板——配字：72 小时通宵不再乱套，每问闭环一目了然）
8. **图 8（开源名片）**：`docs/assets/showcase/qimen-banner.png`（结尾放项目地址 + 一行安装命令；发视频号/B站动态时还可直接配 `docs/assets/showcase/qimen-demo-flow.gif`）

**小红书正文**：

> 写过国赛/美赛/亚太杯或者毕业论文的宝子，是不是经常被 AI 气到半夜崩溃👇
> ❌ 代码跑完一个数，正文里 AI 顺手给你编另一个数
> ❌ 上来就硬上复杂算法，结果还没简单基准高
> ❌ 满篇“值得注意的是/赋能/delve into”的 AI 腔，一改写还把公式数字改错
> ❌ 交稿前发现黑白打印图全糊了、PDF 多出一页空白、引用全是 `[?]`
>
> 忍不了了，干脆把这套自己打磨的 **QIMEN 奇门 v1.0.0** 以 **Apache-2.0 完全免费开源**！
>
> 它不是“一键代写水文机”，也不是什么“包过检测黑科技”，而是**给 Codex / Claude Code / DeepSeek 装上的科研护栏引擎**：
> ✅ **零数字漂移**：论文数字强绑定 `results-manifest.json` 和 SHA-256 哈希，改代码忘改文立刻抓出来
> ✅ **零漂移去 AI 味润色（`qimen paper deai`）**：清掉中英 AI 套话、翻译腔与单调句长，改完强制锁定 100% 数字/公式/文献引用/结论强度（仅做学术文风自然度质检，不吹虚构检测百分比！）
> ✅ **25 套出版级科研图模板**：雨云图、泰勒图、SHAP 组合图、ROC 置信带…自动检查 300 DPI 和黑白打印灰度区分度
> ✅ **PDF 视觉质检拼图**：一行 `qimen paper qa` 抓空白页、超页、断引 `[?]`、未嵌入字体、页边距裁切
> ✅ **LaTeX + Typst + Word + IEEE 四端打通**：内置国赛/美赛/亚太杯/华为杯/MathorCup/华数杯 6 套模板，赛后还能一键转 IEEE 会议骨架
> ✅ **防翻车一键封卷**：自动踢掉缓存与原始数据，顺带生成规范匿名 AI 使用声明模板
>
> 开源地址在 GitHub 搜：`fengf5723-arch/QIMEN`（完全开源，Windows/macOS/Linux 都能跑，不卖课不引流，纯用爱发电求个 Star 🌟）
>
> 评论区留言你最痛的数模/排版翻车经历，下个版本优先安排修复！

**推荐标签（8–10 个）**：
`#数学建模` `#美赛` `#国赛数模` `#科研绘图` `#LaTeX` `#Typst` `#开源项目` `#AIAgent` `#学术论文` `#GitHub宝藏`

---

### (c) 微信公众号 / 数模社团与高校社群推文

**标题**：`开源推荐 | QIMEN 奇门 v1.0.0：面向人机协同的数学建模、科学验证与出版质检引擎（Apache-2.0）`

**社群短转发版（微信群 / QQ 群 10 秒读完版）**：

> 给大家分享一个刚以 **Apache-2.0** 开源的数学建模工程引擎 **QIMEN（奇门）v1.0.0**：
> `https://github.com/fengf5723-arch/QIMEN`
>
> 专门解决用 AI 辅助建模/写论文时最常见的四大翻车点——**论文数字与实验对不上、缺少同口径基线对照、科研图黑白打印糊掉、交稿前排版/超页/支撑材料出错**。
>
> 核心工具链支持跨平台直接跑 CLI，也能直接挂载到 Codex / Claude Code / DeepSeek Harness：
> - 13 个建模到交付协作技能 + 421 个科学计算与验证模块
> - `qimen paper deai`（零漂移去 AI 味学术自然度审计 + 5 项数字/公式/引用/交叉引用/结论强度硬锁，仅作透明文风指标、不宣称绕过商业检测）
> - 25 套出版级 Matplotlib 图模板 + `qimen figure audit`（300 DPI / 灰度区分度 / 英文赛零中文校验）
> - 6 套洁净室 Typst 模板 + XeLaTeX/DOCX + `qimen conference convert`（竞赛论文转 IEEE 骨架）
> - `qimen paper qa`（三段式排版/语言/PDF 拼图审计）+ `qimen delivery pack`（干净打包 + AI 声明模板）
>
> 提醒：纯开源工程工具，核心建模思路和结论判断仍由参赛队员负责，欢迎数模队友和科研同学试用提建议、点个 Star 支持！

**公众号长文结构建议**：
1. 痛点共鸣（72 小时竞赛的“最后 6 小时崩溃现场”）+ 首屏插入动态演示 `docs/assets/showcase/qimen-demo-flow.gif`
2. 8 阶段全链路架构与四条科学底线（直接复用 `docs/assets/showcase/showcase-workflow-pipeline.png` + `qimen-banner.png`）
3. 五大核心工作流实拍图展示（去 AI 味五重硬锁 → 图模板拼盘 → 灰度质检 → PDF 2×2 审计拼图 → 8 阶段看板）
4. 3 分钟安装与 `qimen smoke` 验证指南（附 Windows & macOS/Linux 命令）
5. 诚实边界说明 & 欢迎共建 PR（引导点击“阅读原文”直达 GitHub）

---

### (d) V2EX / Linux.do 极客分享帖（克制、重工程细节、零营销腔）

**发帖节点**：V2EX `分享创造` (`/go/create`) · Linux.do `开发调优 / 开源分享`

**标题**：`[开源] QIMEN v1.0.0 —— 给 AI Agent 用的数学建模、防数据泄漏与论文视觉质检引擎 (Apache-2.0)`

**正文**：

> 折腾了好几个月，把自己在数学建模和学术排版里攒的一整套确定性工具链与 Agent Skills 做了洁净室清理，以 Apache-2.0 协议放到了 GitHub：
>
> Repo: `https://github.com/fengf5723-arch/QIMEN`
>
> ### 为什么做这个？
> 用 Codex / Claude Code / DeepSeek 做科学计算和写论文时，LLM 最擅长的是写胶水代码和起草文字，最容易翻车的是：
> 1. 论文正文数字和代码输出漂移（改完脚本忘了改摘要或表 2）；
> 2. 跳过简单基线或悄悄引入数据泄漏（折外做标准化、时序随机 shuffle、优化超时解硬吹全局最优）；
> 3. 排版和图件靠肉眼扫，漏掉 `[?]` 断引、Standard-14 未嵌入字体、超正文页数上限、或红绿曲线黑白打印等亮度撞色。
>
> 靠 Prompt 约束长上下文基本不可靠，所以把确定性检查下沉到了 Python 引擎（`421` 个模块、`256` 个测试文件、`2,300+` 项自动化测试、`30` 份 JSON Schema），上层用 `13` 个 `.agents/skills/` 技能编排（兼容 Codex / Claude Code / Antigravity / DeepSeek Harness）。
>
> ### 几个可以直接独立调用的 CLI（哪怕不打数模，科研写论文也能用）
> - `qimen paper deai paper/polished.tex --verify-against paper/draft.tex --strict`：确定性中英学术文风与句长节奏（`burstiness_cv`）去 AI 味门禁，先定位高频套话/翻译腔/清单式散文并输出改写工单（`--emit-brief`），改写后硬锁 5 项锚点（数字、LaTeX 公式、文献引用、图表交叉引用、反过度声称）。明确非商业 AIGC 检测绕过工具，只给透明可复现的文风指标。
> - `qimen paper qa --tex paper.tex --pdf paper.pdf`：串联 LaTeX 静态/日志检查 + 过度声称语言审查 + PyMuPDF 逐页渲染审计（输出带 `[OK]`/`[WARN]`/`[FAIL]` 标贴的 2×2 拼图单，检出空白页、溢边距、豆腐块、未渲染源码碎片、未嵌入字体与正文页限）。
> - `qimen figure audit ./figures --min-dpi 300`：检查图件 DPI、空白/平淡图、ITU-R BT.601 灰度对比度与英文稿零 CJK 残留。
> - `qimen manifest collect --project . --verify`：给自定义脚本产物算 SHA-256 冻结清单并做防漂移核验。
> - `qimen paper export-typst` / `qimen conference convert`：LaTeX 公式转 Typst（Typst 0.13.7/0.15.2 双版 76/76 配方实测通过，内置 6 套竞赛模板），以及把竞赛草稿转成双栏 `IEEEtran` + 同步 `references.bib` + 证据台账。
> - `qimen timeline`：零 JS / 零 CDN 的纯静态 HTML 8 阶段 × 分小问闭环进度板。
>
> ### 工程取舍与诚实说明
> - 全部测试与示例图使用自建合成数据，不包含任何带版权赛题 PDF 或第三方截图；
> - 外部工具（XeLaTeX / Typst / Perl / MATLAB）只探测不静默安装；
> - 目前主要是 Windows 实测闭环 + 刚配好 Ubuntu/Windows 双平台 GitHub Actions CI，欢迎 Linux/macOS 佬友实测反馈坑点！

---

### (e) X (Twitter) Thread & Reddit English Launch Posts

#### X (Twitter) 6-Tweet Thread (Ready to Post)

- **Tweet 1 (Hook + Attach `docs/assets/showcase/qimen-demo-flow.gif` or `social-preview.png`)**:
  > AI coding agents are great at writing scripts, but terrible at scientific rigor—they drift numbers between code and LaTeX, skip baselines, write robotic AI-ese prose, and miss broken PDF layouts.
  >
  > Today I'm open-sourcing **QIMEN v1.0.0** (Apache-2.0): an evidence-driven mathematical modeling & publication engine for AI agents. Watch all 5 gates turn green 👇
  >
  > 🧵 https://github.com/fengf5723-arch/QIMEN

- **Tweet 2 (Full 8-Stage Pipeline + Zero-Drift Anti-AI-ese Gate — Attach `docs/assets/showcase/showcase-workflow-pipeline.png` & `docs/assets/showcase/showcase-deai-gate.png`)**:
  > 1/ New zero-drift Anti-AI-ese academic style gate (`qimen paper deai`):
  > • Audits EN/ZH AI cliches, translationese, rigid connectors, bullet-colon prose & sentence-length burstiness (`burstiness_cv`)
  > • Enforces 5 hard post-rewrite locks via `--verify-against --strict`: numbers, LaTeX formulas, citations, cross-refs & claim strength
  > • Strictly honest: transparent style indicator only — zero fake commercial AIGC percentages or bypass claims

- **Tweet 3 (Figure Templates + Grayscale QA — Attach `docs/assets/showcase/showcase-figures-gallery.png` & `docs/assets/showcase/showcase-grayscale-qa.png`)**:
  > 2/ Publication-grade visuals with deterministic QA:
  > • 25 Matplotlib templates (incl. raincloud, CV-ROC w/ 95% t-CI, Taylor diagram, split-violin correlation, SHAP combo)
  > • ITU-R BT.601 grayscale luminance checks for both colormaps AND pairwise line series
  > • `qimen figure audit` verifies >=300 DPI & zero non-ASCII leaks

- **Tweet 4 (Visual PDF QA — Attach `docs/assets/showcase/showcase-visual-audit.png`)**:
  > 3/ Catch layout bugs before submission with `qimen paper qa`:
  > • LaTeX / BibTeX / template checks + anti-overclaim language linter
  > • PyMuPDF page-by-page audit catching blank pages, margin intrusions, unrendered `**` / `[?]` debris, non-embedded Standard-14 fonts & body-page limits
  > • Outputs labeled 2×2 `[OK]`/`[WARN]`/`[FAIL]` contact sheets so agents inspect visually without blowing up context

- **Tweet 5 (Zero-Drift Manifest + Typst + IEEE + Timeline — Attach `docs/assets/showcase/showcase-timeline.png`)**:
  > 4/ Built for real reproducible workflows:
  > • `qimen manifest collect --verify`: SHA-256 drift checks tying paper numbers to `results-manifest.json`
  > • 6 clean-room Typst templates (76/76 math formulas tested on Typst 0.13.7 & 0.15.2) + XeLaTeX + DOCX + competition-to-IEEE (`IEEEtran`) converter
  > • Zero-JS offline HTML progress dashboard (`qimen timeline`)

- **Tweet 6 (Agent-Native + Honest Boundaries + CTA)**:
  > 5/ Works as a standalone Python CLI (`pip install -e ".[modeling]"`) OR as 13 coordinated Agent Skills for Codex, Claude Code, Antigravity & DeepSeek Harness.
  >
  > Humans keep ownership of intuition & assumptions—QIMEN enforces baselines, feasibility checks, and zero-drift evidence.
  >
  > Apache-2.0, 421 modules, 256 test files (2,300+ automated tests). Try `qimen smoke` & ⭐ if useful:
  > https://github.com/fengf5723-arch/QIMEN

#### Reddit Launch Post (`r/LocalLLaMA`, `r/LaTeX`, `r/MachineLearning` [P] Project)

> **Title (`r/MachineLearning`)**: `[P] QIMEN v1.0.0 (Apache-2.0): Evidence-driven mathematical modeling, baseline verification, and LaTeX/Typst/IEEE visual QA engine for AI agents`
>
> **Title (`r/LaTeX` / `r/LocalLLaMA`)**: `Open-sourced QIMEN v1.0.0 (Apache-2.0): Deterministic LaTeX/Typst/PDF visual QA, zero-drift manifest checks, and 13 agent skills for reproducible modeling papers`
>
> **Body**:
>
> Hi everyone — I just open-sourced **QIMEN v1.0.0** under **Apache-2.0**:
> **Repo**: https://github.com/fengf5723-arch/QIMEN
>
> ### Motivation
> When pairing coding agents (Codex, Claude Code, DeepSeek, etc.) with scientific modeling and paper writing, prompt-only workflows reliably fail in four ways:
> 1. **Number drift**: scripts get rerun, but numbers in LaTeX tables/abstracts silently go stale.
> 2. **Missing baselines & data leakage**: complex models get pitched without same-protocol naive/equal-weight baselines, or preprocessing leaks across CV/time splits.
> 3. **Overclaiming**: heuristic or time-limited MILP solutions get described as "globally optimal," or correlations as causal.
> 4. **Broken typesetting & print readability**: unresolved `[?]` citations, non-embedded Standard-14 fonts, margin intrusions, or red/green curves that collapse to identical luminance in grayscale print.
>
> ### What QIMEN Does
> QIMEN separates deterministic verification (`421` Python modules, `256` test files / `2,300+` automated tests, `30` JSON Schemas) from agent orchestration (`13` skills under `.agents/skills/`):
> - **Evidence & Baseline Enforcement**: Multi-solver optimization (SciPy HiGHS + optional OR-Tools/PuLP/CVXPY/highspy) with independent constraint/feasibility validation, leak-free tabular ML with mandatory majority/logistic baselines, 1D FVM PDE + Owen Sobol sensitivity, and `qimen manifest collect --verify` SHA-256 anti-drift checks against `outputs/results-manifest.json`.
> - **Zero-Drift Anti-AI-ese Academic Style Gate (`qimen paper deai`)**: Deterministic EN/ZH style & rhythm (`burstiness_cv`) audit flagging AI cliches, translationese, rigid connectors, bullet-colon prose, repetitive starters, and overclaims (`language_lint`), paired with `--verify-against --strict` **5 hard scientific preservation locks** (`numbers`, `formulas`, `citations`, `crossrefs`, `claims`). Transparent style indicator only — never fabricates commercial AIGC percentages or claims to bypass external detectors.
> - **Three-Stage Paper QA (`qimen paper qa`)**: Combines static LaTeX/citation/template validation (`paper_check`), scientific anti-overclaim linting (`language_lint`), and PyMuPDF visual auditing (`paper_visual_audit` — blank pages, margin clipping, text-layer markup debris, font embedding, body-page limits, and labeled 2×2 contact sheets).
> - **25 Publication-Grade Matplotlib Templates + `qimen figure audit`**: Includes 6 composite multi-panel templates (raincloud, CV-ROC with 95% Student-t CI, Taylor diagram, marginal prediction grid, split-violin correlation, SHAP combo) and ITU-R BT.601 grayscale readability checks across both colormaps and pairwise line series.
> - **Multi-Format Typesetting**: XeLaTeX, DOCX, 6 clean-room Typst templates (math converter tested on 76/76 formulas across Typst 0.13.7 & 0.15.2), and a standalone `qimen conference convert` tool that restructures drafts into two-column `IEEEtran` LaTeX with synced `references.bib` and a claim-evidence ledger.
>
> ### Honest Limitations
> - It is an engineering & verification harness, **not** an autonomous paper-mill: human authors still design assumptions and approve model trade-offs.
> - `qimen paper deai` is a deterministic academic style & rhythm indicator with hard anchor locks, **not** an AIGC detector bypass tool and never emits commercial detector probabilities.
> - External binaries (`xelatex`, `typst`, `MATLAB`) are optional and never silently installed.
> - Controlled blind A/B trials on unseen raw contest attachments have not been run yet (documented transparently in `docs/RELEASE_STATUS.md`).
>
> Feedback, cross-platform Linux/macOS reports, and PRs are very welcome!

---

## 4. Post-Launch 7-Day Star-Growth Checklist

### Day 0 — Pre-Push Polish & Release Sanity (Before Sharing Any Link)
- [ ] Push `main` and verify GitHub Actions **CI badge is 100% GREEN** across `ubuntu-latest` (`Python 3.10`, `3.11`, `3.13`) & `windows-latest` (`Python 3.11`, `3.13`).
- [ ] Confirm GitHub detects **`Apache-2.0 license`** in the repository sidebar automatically.
- [ ] Set **About** description (<= 160 chars), **15 Topics**, and upload `docs/assets/showcase/social-preview.png`.
- [ ] Tag and push `v1.0.0` (`git tag -a v1.0.0 -m "QIMEN v1.0.0"` → `git push origin v1.0.0`), verify `.github/workflows/release.yml` attaches `.whl`, `.tar.gz`, portable `.zip`, and `SHA256SUMS-v1.0.0.txt`, then paste the Section 2 bilingual release notes.
- [ ] Enable **GitHub Discussions** (Welcome + Show & Tell + Q&A categories) so students ask modeling questions there instead of cluttering Issues.

### Day 1 — Core Developer & Chinese Technical Launch
- [ ] **09:30–11:00 CST**: Publish the **V2EX `/go/create`** and **Linux.do** posts (developer early adopters give the fastest initial stars and bug reports).
- [ ] **12:00–13:30 CST**: Publish the **知乎深度专栏文章** (attach `qimen-demo-flow.gif`, `showcase-workflow-pipeline.png`, `showcase-deai-gate.png`, and the 4 core showcase PNGs + link GitHub in top & bottom paragraphs).
- [ ] **20:00–21:30 CST**: Publish the **小红书图文笔记** (6–8 image carousel in Section 3b order) and share the short summary in university math-modeling clubs / QQ / WeChat groups.
- [ ] Respond within 30 minutes to every comment/question with honest, specific answers and direct CLI examples.

### Day 2 — English Technical Launch & Show HN
- [ ] **Show HN Timing**: Post **`Show HN: QIMEN – Evidence-driven mathematical modeling, zero-drift style locks, and PDF visual QA for AI agents`** on Tuesday–Thursday **13:00–15:00 UTC** (08:00–10:00 US Eastern / 21:00–23:00 CST). Keep the first author comment concise, technical, and honest about limitations (HN rewards transparent engineering boundaries and hates hype).
- [ ] Post the **X (Twitter) 6-Tweet Thread** immediately after Show HN with `docs/assets/showcase/qimen-demo-flow.gif`, `showcase-workflow-pipeline.png`, `showcase-deai-gate.png`, and the core showcase PNGs attached.
- [ ] Post to **`r/LaTeX`** (focus on `qimen paper qa`, `qimen paper deai` zero-drift LaTeX formula/citation locks, 2×2 visual audit contact sheets, Standard-14 font embedding, and LaTeX-to-Typst math conversion) and **`r/LocalLLaMA`** (focus on deterministic verification guardrails & 13 Agent Skills for coding agents).

### Day 3 — Demo Clip Distribution & Quick-Win Issue Triage
- [ ] Share the pre-rendered 5-step animated terminal demo (`docs/assets/showcase/qimen-demo-flow.gif`, already embedded at the top of `README.md` / `README_ZH.md`) as a short reply/video clip on X, Zhihu comments, and Bilibili/WeChat Channels showing all 5 gates (`doctor` → `manifest collect --verify` → `paper deai` → `paper qa` → `delivery pack`) turning green.
- [ ] Cross-link the before/after Anti-AI-ese showcase (`docs/assets/showcase/showcase-deai-gate.png`) in GitHub Discussions with a live reproducible walkthrough on synthetic `.tex` text.
- [ ] Label 3–5 beginner-friendly improvements as `good first issue` (e.g., additional Matplotlib templates, macOS Homebrew TeX discovery tests, new contest Typst templates, additional bilingual style-rule tests).

### Day 4–5 — Awesome Lists PR Targets (High Long-Tail Discovery)
Submit clean, single-line, guideline-compliant PRs (only after CI is green and license/README are live!) to relevant curated lists:
- [ ] `e2b-dev/awesome-ai-agents` / `kyrolabs/awesome-agents` (Scientific & reproducible modeling agent framework)
- [ ] `hesreallyhim/awesome-claude-code` & Codex/Agent-Skills curated lists (13 coordinated `.agents/skills/` for modeling & publication)
- [ ] `qjcg/awesome-typst` (6 clean-room academic/contest Typst templates + LaTeX-to-Typst math converter)
- [ ] `luong-komorebi/Awesome-Linux-Software` / `vinta/awesome-python` (once PyPI release & sustained community traction meet list criteria)
- [ ] `academic/awesome-open-research` / reproducible scientific Python / LaTeX tooling lists

### Day 6–7 — Momentum Consolidation & `v1.0.1` Fast Patch
- [ ] Triage all Day 1–5 GitHub Issues, especially Linux/macOS path/font edge cases reported by new users.
- [ ] Ship a fast, responsive **`v1.0.1`** patch release thanking early reporters/contributors by handle—fast first-week maintainer responsiveness dramatically boosts star-to-contributor conversion.
- [ ] Publish a short Day-7 retrospective update (in GitHub Discussions + Zhihu comment + X quote-tweet) summarizing real community feedback and the `v1.1.0` roadmap.
