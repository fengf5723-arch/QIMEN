# QIMEN 与 thesis：双轨隔离与调用指南（2.0.0）

QIMEN 2.0.0 在同一代码仓内提供两条**严格隔离、互不串味**的工作流：面向数学建模竞赛与日常训练的 **`qimen`**，以及面向工科与数学本硕毕业论文的 **`thesis`**（学科规范见 [THESIS.md](../THESIS.md)）。

## 1. 命令行与源码调用入口

已安装虚拟环境时直接调用 `qimen`（兼容别名 `cumcm-lab`）、`thesis` 与 `conference`；未安装时可在仓库根目录直接通过源码启动器或 `PYTHONPATH=src` 调用（所有用户项目目录必须建在源码仓之外）：

```powershell
$env:PYTHONPATH = Join-Path $PWD 'src'
$env:PYTHONDONTWRITEBYTECODE = '1'

# 竞赛轨：环境自检、冒烟与默认五步封卷主线
python -m cumcm_lab.qimen_cli doctor
python -m cumcm_lab.qimen_cli smoke

# 毕业论文轨：初始化、常规符号推导、章节构建与状态核查
python -m cumcm_lab.thesis init --project "<外部目录>/my-thesis" --type engineering
python -m cumcm_lab.thesis derive --expression "(x+1)**2" --variable x
python -m cumcm_lab.thesis build --project "<外部目录>/my-thesis"
python -m cumcm_lab.thesis status --project "<外部目录>/my-thesis"
```

（Windows 下亦可直接使用根目录 `qimen-source.cmd` 与 `thesis-source.cmd`。）

## 2. 双轨边界与目录隔离

| 维度 | 竞赛轨（`qimen`） | 毕业论文轨（`thesis`） |
| --- | --- | --- |
| **适用场景** | 国赛、美赛、亚太赛、MathorCup、华为杯、华数杯及各类新赛题 | 工科设计/实验学位论文、数学推导/证明学位论文 |
| **规则与版式注入** | 项目根或 `outputs/` 下的 `contest-profile.json`（或 `--contest-config`） | `thesis-project.json`、`config/thesis.json` 与 `school_format` 学校模板 |
| **计算与推导** | 自由 Python/MATLAB 脚本 + 五大内置引擎（`prediction`/`optimization`/`evaluation`/`statistics`/`mechanistic`） | 作者研究材料驱动 + `thesis derive` SymPy 多项式/求导辅助（数学论文不强制数值实验） |
| **写作与去 AI 门禁** | `qimen paper lint` + `qimen paper deai --profile competition` | 学科章节构建 + `qimen paper deai --profile thesis` + 真实人工证明/改写签核 |
| **排版与最终交付** | XeLaTeX / 6 套 Typst / DOCX / IEEE 双栏会议 + `qimen paper qa` + `qimen delivery pack` | 高校官方 LaTeX/DOCX 模板绑定（未配置时保留 `UNCONFIGURED`）、多 `run_id` 版本演进 |

初始化与打包默认拒绝覆盖已有非空目录；`thesis` 绝不注入竞赛 72 小时倒计时、A/B/C 题号或小问评分模板，`qimen` 也不读取 `thesis-project.json`。

## 3. 竞赛轨（`qimen`）：动态赛规 + 五步查账封卷闭环

1. **动态赛规注入**：结合官方竞赛通知与联网核实的当年规则，按需写 10 行 `contest-profile.json` 覆盖语种、页数上限、目录、AI 声明与 PDF 命名模板（详见 [排版与封卷参考卡](../references/typesetting-and-delivery.md)）。
2. **自由代码主干 + 五大引擎加速**：任意赛题均可自由编写脚本求解，标准子问题可调用 `qimen prediction|optimization|evaluation|statistics|mechanistic run` 获得同口径简单基线与防泄漏验证（详见 [建模与基线参考卡](../references/modeling-and-baselines.md)）。
3. **五步查账封卷**：
   - `qimen doctor`：核查 Python 依赖与本地编译工具链；
   - `qimen manifest collect --project <dir> --verify`：将表、图、脚本 SHA-256 指纹锁入 `outputs/results-manifest.json`；
   - `qimen figure list|render|audit`：调用 25 套科研图模板并核验 `>= 300 DPI`、灰度对比度与英文赛零中文（见 [科研图参考卡](../references/figure-and-visual-rules.md)）；
   - `qimen paper deai` & `qimen paper qa`：五重硬锁防改反去 AI 味（见 [写作与去 AI 参考卡](../references/writing-and-deai.md)）与三段式 LaTeX/PDF 视觉审计；
   - `qimen delivery pack` & `qimen report`（辅以 `qimen timeline` / `qimen trace` 看板）：生成官方命名交付包、干净支撑 ZIP 与单文件离线体检报告；赛后可经 `qimen conference convert|audit` 派生 IEEE 双栏会议草稿（见 [会议转写说明](CONFERENCE_EXPORT.md)）。

## 4. 毕业论文轨（`thesis`）：学校模板与人工审查红线

- **材料与多轮修订**：研究问题、定义/需求、推导与实验记录保存在项目 `materials.json`；每次 `thesis build --run-id <id>` 生成独立快照（`--no-render` 仅生成候选文稿而不伪造导出成功），`thesis status` 追踪前提变更对各章节结论的影响。
- **学校格式诚实绑定**：在 `school_format.docx_template` 或 `school_format.latex_template`（含 `{{TITLE}}`、`{{BODY}}`）接入高校模板；缺编译器或未配置学校模板时如实保留草稿状态。
- **人工学术责任**：非平凡定理证明须绑定真实人类审查记录（`HUMAN_PROOF_REVIEW`），跨章节深度改写须经人工复核（`HUMAN_REWRITE_REVIEW`）；工具链只做确定性溯源与文风体检，绝不代签学术结论。
