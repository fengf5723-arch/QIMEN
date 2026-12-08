# LaTeX 与 Typst 编译环境及默认论文版式

## 跨平台工具探测原则

- QIMEN 仅探测用户本机已安装的排版工具，**绝不静默联网下载或修改系统级 PATH**。
- LaTeX 编译支持 Windows、macOS 与 Linux 本地安装的 TeX Live、MacTeX 或 MiKTeX（需具备 `xelatex`，推荐同时具备 `latexmk` 与 Perl）。
- 可通过环境变量显式指定工具位置：
  - `QIMEN_LATEX_BIN`：指向 `xelatex` 可执行文件或其所在 `bin` 目录。
  - `QIMEN_PERL_BIN`：指向 `perl` 可执行文件或其所在目录（仅在当前进程内补充 `PATH`）。
  - `QIMEN_TYPST_BIN`：指向本机 `typst` 可执行文件（用于 `qimen paper export-typst` 快速排版）。

## 探测与编译命令

在项目根目录运行只读探测（缺少 TeX 时返回 `available: false` 与安装指引，不阻断前期建模）：

```bash
python <BUNDLE_ROOT>/.agents/skills/qimen-typesetter/scripts/latex/latex_runtime.py probe --project <PROJECT_ROOT>
```

验证本机 XeLaTeX 最小编译能力：

```bash
python <BUNDLE_ROOT>/.agents/skills/qimen-typesetter/scripts/latex/latex_runtime.py doctor --project <PROJECT_ROOT>
```

执行论文编译（冻结交付模式下传入 `--no-bootstrap`，仅复用本机工具）：

```bash
python <BUNDLE_ROOT>/.agents/skills/qimen-typesetter/scripts/latex/latex_runtime.py compile --no-bootstrap --project <PROJECT_ROOT> --tex <PROJECT_ROOT>/论文/main.tex
```

若本机未安装 LaTeX，也可优先使用轻量 Typst 引擎导出并编译：

```bash
qimen paper export-typst <paper.md> --out <dir> --contest cumcm
```

## 模板选用与内容分离

### 默认论文版式

未指定其他模板时，中文数学建模论文默认采用以下版式参数（具体赛事仍以当年官方通知为准）：

- **页面**：A4 纸张，四边页边距 2.5cm，页码居中；正文宋体 12pt，西文 Times New Roman，首行缩进 2 字符，1.25 倍行距，段后不额外留空行。
- **标题**：论文题目黑体 16pt 居中；一级标题黑体 14pt 居中；二级、三级标题黑体 12pt 左对齐；标题与首段保持同页不孤悬。
- **图表与公式**：图题与表题宋体 11pt 居中，表格采用三线表（`\toprule`、`\midrule`、`\bottomrule`），不加竖线与多余灰底；关键承重公式编号并右对齐。
- **Word 与 LaTeX 一致性**：导出 Word（`.docx`）时保持相同的字体层级、三线表风格与原生可编辑公式，不以截图冒充公式或表格。

### 模板与内容解耦

- 主模板位于 `<SKILL_ROOT>/assets/templates/main.tex`（国赛中文）、`mathorcup.tex` + `qimen-paper.sty`（MathorCup）、`apmcm.tex`（英文赛）、`qimen-cumcm.cls`（类文件），以及 `<SKILL_ROOT>/assets/templates/typst/` 下的 6 套洁净室 Typst 模板。
- 长论文可按小问拆分章节文件并通过 `\input`（LaTeX）或 `#include`（Typst）装配，样式集中在主模板维护，不改变已冻结的科学内容与数值。

## 成稿引用与 PDF 预检

交付 PDF 前围绕当前实际源文件与编译成品执行以下核验，不依赖过期日志或口头判断：

1. **交叉引用与文献闭合**：检查主文件及全部 `\input` 文件，核对 `\cite` 与文献条目一一对应、`\label` 唯一且 `\ref` / `\eqref` 无未定义引用。
2. **编译日志核查**：运行 `qimen paper qa --tex <论文.tex> --pdf <论文.pdf> --contest <赛事> --strict` 或 `python -m cumcm_lab.paper_check <论文.tex>`，排查缺字、字体警告、超宽溢出与未更新交叉引用。
3. **实页视觉检查**：运行 `qimen paper visual-audit <论文.pdf> --out <目录> --grid 2x2 [--max-pages N] [--max-body-pages M] --strict` 生成逐页图与拼版联络表，核验空白页、页边距侵入、图表截断、页数边界与匿名性。
4. **缺工具诚实报告**：缺少 XeLaTeX、Typst 或 PDF 渲染工具时，保留可编辑源文件并明确列出未完成的检查项，不宣称已通过编译或可提交。
