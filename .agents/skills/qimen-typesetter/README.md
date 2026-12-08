# qimen-typesetter（奇门·成章）

QIMEN 原生论文排版、编译与页面质检后端（Apache-2.0）。在 QIMEN 主链中负责将已批准的冻结内容无漂移地排成可编译的 LaTeX / Typst / DOCX / IEEE 稿件与 PDF，并产出可复查的编译与页面 QA 证据；不承担建模决策或科学内容裁决权。

## 核心能力

- **多引擎洁净室模板体系**：
  - **LaTeX 模板**：内置国赛通用模板 [main.tex](assets/templates/main.tex)、[qimen-cumcm.cls](assets/templates/qimen-cumcm.cls)、MathorCup 模板 [mathorcup.tex](assets/templates/mathorcup.tex) + [qimen-paper.sty](assets/templates/qimen-paper.sty) 与英文赛模板 [apmcm.tex](assets/templates/apmcm.tex)。
  - **6 套原创 Typst 竞赛模板**：位于 `assets/templates/typst/`（`cumcm`、`huaweibei`、`huashubei`、`mathorcup`、`mcm-icm`、`apmcm`），可通过 `qimen paper export-typst` 秒级导出与编译。
  - **DOCX 与 IEEE EI 会议转换**：通过 `cumcm_lab.paper_agent` 与 `qimen conference convert` 输出原生可编辑 Word 公式/三线表及 IEEE 双栏会议稿。
- **跨平台本地编译运行时**：
  - [latex_runtime.py](scripts/latex/latex_runtime.py) 支持 Windows / macOS / Linux 本地 XeLaTeX、latexmk 与 Perl 探测和编译，不静默联网下载或修改系统 PATH。
- **原生科研绘图协同**：
  - 科研图表由 `$qimen-figure` 统一调用 `cumcm_lab.figures` 内置的 **25 个原生 Matplotlib 绘图模板**（含 6 个多面板复合顶刊模板）生成，确保数据来源与样式统一。
- **交付门禁与成品视觉质检**：
  - `scripts/checks/` 内置 **4 个交付门禁检查脚本**（结果范围、结果一致性、LaTeX 编译日志、版面留白）及冻结交付门禁入口 [run_stage_gate.py](scripts/checks/run_stage_gate.py)。
  - 配合 `qimen paper qa` 与 `qimen paper visual-audit` 自动核查编译日志、缺字、页边距、断引、空白页与正文页数上限。

## 目录结构

```text
qimen-typesetter/
├── SKILL.md                             # Skill 主入口
├── README.md                            # 本说明文件
├── agents/openai.yaml                   # Agent 元数据
├── assets/templates/
│   ├── main.tex                         # 国赛中文 XeLaTeX 主模板
│   ├── mathorcup.tex                    # MathorCup 模板
│   ├── apmcm.tex                        # APMCM / MCM / ICM 英文模板
│   ├── qimen-cumcm.cls                  # 国赛类文件
│   ├── qimen-paper.sty                  # 公共样式宏包
│   └── typst/                           # 6 套洁净室 Typst 竞赛模板
├── references/
│   ├── latex-bootstrap.md               # 编译环境、默认版式与 PDF 预检
│   ├── appendix-code-prose-style.md     # 附录代码与学术文风规范
│   ├── workflow.md                      # 后端工作流与跨 Skill 边界
│   ├── standalone-workflow.md           # 独立排版流程（按需）
│   └── refine-mode.md                   # 精修档细则（按需）
└── scripts/
    ├── preview_fast_draft.py            # Fast Draft 快照预览编译
    ├── latex/latex_runtime.py           # 跨平台本地 XeLaTeX 运行时
    └── checks/
        ├── run_stage_gate.py            # 冻结交付后端门禁入口
        ├── check_result_ranges.py       # 结果范围核验
        ├── check_result_consistency.py  # 结果数字一致性核验
        ├── check_latex_log.py           # LaTeX 编译日志核验
        └── check_paper_layout_whitespace.py # 正文留白与空浮动体核验
```

## 常用入口

- 本地 LaTeX 探测：`python <BUNDLE_ROOT>/.agents/skills/qimen-typesetter/scripts/latex/latex_runtime.py probe --project <PROJECT_ROOT>`
- Typst 快速导出：`qimen paper export-typst <paper.md> --out <dir> --contest cumcm`
- 论文源码与视觉联合质检：`qimen paper qa --tex <论文.tex> --pdf <论文.pdf> --contest <赛事> --strict`
- 冻结交付只读复核：`python <BUNDLE_ROOT>/.agents/skills/qimen-typesetter/scripts/checks/run_stage_gate.py --project <PROJECT_ROOT> --verify-delivery`

## 许可证

本 Skill 所有代码、模板与文档均为 QIMEN 原创洁净室实现，遵循仓库根目录 `LICENSE`（Apache-2.0）。
