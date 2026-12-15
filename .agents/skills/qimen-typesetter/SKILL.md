---
name: qimen-typesetter
description: "结合当年赛规完成 LaTeX、6 套 Typst 或 Word 论文排版编译与版面预检，零改动科学内容。主触发：论文排版、LaTeX/Typst编译、导出Word、修版式错误。"
---

# 奇门·成章（多引擎出版排版）

## 1. 动态赛规与模板体系（详见 `<BUNDLE_ROOT>/references/typesetting-and-delivery.md`）

- 排版前结合用户官方模板并主动联网核对当年赛事版式细则（纸张、页边距、摘要页/目录页、页眉控制号、正文页数上限与匿名要求），按需写入 `contest-profile.json` 或传 `--contest-config`。
- 内置洁净室模板位于 `.agents/skills/qimen-typesetter/assets/templates/`：
  - **XeLaTeX**：国赛通用 [main.tex](assets/templates/main.tex)（配 `qimen-cumcm.cls`）、英文赛 [apmcm.tex](assets/templates/apmcm.tex)、挑战赛 [mathorcup.tex](assets/templates/mathorcup.tex)（配 `qimen-paper.sty`）。
  - **6 套原创 Typst 模板**：`assets/templates/typst/{cumcm,huaweibei,huashubei,mathorcup,mcm-icm,apmcm}/template.typ`。

## 2. 导出与编译 CLI

```bash
# Markdown 导出模块化 Typst（本机装有 typst 时默认编译；缺工具时如实记录状态，绝不静默安装或谎报成功）
qimen paper export-typst <paper.md> --out <dir> --contest cumcm|huaweibei|huashubei|mathorcup|mcm-icm|apmcm [--no-compile]

# 导出结构化 LaTeX 或标准三线表 Word (.docx)
qimen paper export-latex <paper.md> --out <dir> [--contest <id>]
qimen paper export-docx <paper.md> --out <paper.docx>
```

## 3. 版面核验与诚实交付

- 编译生成 PDF 后，立即执行静态检查与 2×2 拼版视觉预检：
  ```bash
  qimen paper check <main.tex> [--contest-config <json>]
  qimen paper visual-audit <main.pdf> --out <dir>/visual-audit --grid 2x2 --strict
  ```
- 逐页排查公式溢出、三线表跨页劈断、低清插图、未嵌入字体、断引 `??`/`[?]`、空白页与页数超限；排版严禁擅改正文数值、公式、单位或结论。
