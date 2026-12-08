---
name: qimen-typesetter
description: "处理已有论文的公式、表格、页面格式和实际编译，保留科学内容。主触发：排版、LaTeX编译报错、调公式格式、生成PDF、页面检查。"
---

# 奇门·成章

## 做什么

排好已有论文的公式、表格、图注与页面，修复编译错误并生成实际可读的文件。
默认直接处理用户交来的稿件；局部排版不要求整套问答、交接清单或正式批准材料。

## 需要什么输入

当前稿件、图片、模板、输出格式与已有格式要求；有冻结内容时保持其科学内容不变。
参赛提交版的格式验收以本届官方规则为依据，保留出处与核对日期；参考文献数量、正文页数等限制须有规则或用户明确要求支持。模板默认值与经验建议不当作赛事硬性要求。
编译环境看 [编译说明](references/latex-bootstrap.md)，附录看 [代码和文字排版](references/appendix-code-prose-style.md)。
主模板是 [论文模板](assets/templates/main.tex)。用户明确要求从零工作流时才读 [独立流程](references/standalone-workflow.md)。
MathorCup 大数据竞赛可参考 [2026 年模板](assets/templates/mathorcup.tex)和同目录的 `qimen-paper.sty`，编译前复制到论文目录；提交前核对本届官方规则。检查最终 PDF 可用 bundle 独立 Python 运行 `<BUNDLE_ROOT>/scripts/check_pdf_format.py --pdf <论文.pdf>`，该检查器适用 2026 年规则，不代替当年规则核验。
APMCM 等英文赛可使用 [APMCM 英文模板](assets/templates/apmcm.tex)（含第 1 页 Summary Sheet、控制号页眉与 AI 使用声明占位，提交前核对当年官方通知）；中文技术文档写作规范仅适用于中文稿件，英文赛稿件按英文学术格式与 `paper_check`（`check_apmcm_layout`）检查。
需要快速编译或纯 Typst 排版时，可通过 CLI `qimen paper export-typst <paper.md> --out <dir> --contest cumcm|huaweibei|huashubei|mathorcup|mcm-icm|apmcm [--engine typst|latex] [--compile | --no-compile]`（亦兼容 `--markdown` / `--output-dir`），或 Python 入口 `cumcm_lab.paper_agent._typeset_docx.export_markdown_bundle(..., engine="typst")`（默认在探测到本机 `typst` 时自动编译，传入 `--no-compile` 或 `compile_pdf=False` 仅导出源码工程）。`assets/templates/typst/` 下提供 6 套原创洁净室模板：`cumcm`（严格遵循 2026 国赛电子版无目录、第 1 页摘要、一级标题中文编号与居中页码）、`huaweibei`（华为杯研赛）、`huashubei`（华数杯）、`mathorcup`（含队号赛道页首与目录页）、`mcm-icm`（美赛英文 Summary Sheet）、`apmcm`（亚太赛英文 Summary Sheet 与 `#qimen-memo` 备忘录框）。Typst 仅探测用户已安装的本地可执行文件（`QIMEN_TYPST_BIN` 或 `PATH` 中的 `typst`），绝不静默下载安装；缺少 `typst` 时在 `typst-build.json` 中如实写明缺工具状态与安装提示（绝不假称编译通过），并保留可编译的模块化 `main.typ` / `sections/*.typ` / `typst-project.json`。
需要自动检查 LaTeX 源稿、编译日志和 PDF 时，用 bundle 独立 Python 运行 `-m cumcm_lab.paper_check <论文.tex>`；Windows 默认解释器为 `<BUNDLE_ROOT>/.venv/Scripts/python.exe`，也可查 `<BUNDLE_ROOT>/runtime-local.json`。检查结果仍需结合实际赛题和页面复核。
未指定其他版式时，国赛使用[默认论文版式](references/latex-bootstrap.md#默认论文版式)；Word 与 LaTeX 保持相同的字体层级、页边距和图表风格。美赛及用户指定模板按对应要求处理。
选择或拆分模板时看 [模板选用](references/latex-bootstrap.md#模板选用与内容分离)，交付 PDF 前按 [引用与预检](references/latex-bootstrap.md#成稿引用与-pdf-预检) 检查本次源稿及实际输出，不因此启动完整独立流程。
写正文、结论或导出 PDF、Word 前，若本机存在可选个人写作规范（如 `$env:USERPROFILE\.codex\refs\中文技术文档写作规范.md`）则读取并遵循；不存在时直接按 QIMEN 内置中文学术写作与排版标准继续，不因缺少本机文件而阻塞；方案、推导、代码工作不读该文件。Word 交付检查按 [封卷的按需入口](../qimen-delivery/SKILL.md#按需-word-成稿检查) 执行。

## 做到什么程度算完

保存修改后的源文件、实际编译日志和输出，按最终页尺寸检查溢出、空白、字号、图表和交叉引用。
数字、公式、单位和结论不能因排版改变；缺内容或新图需求交回写作或绘图任务。
缺编译工具时交付已完成源文件并说明未生成的输出，不把没编译说成已成功。
自动检查因内部经验限制失败时，保留原始失败结果，说明该限制的来源及与官方规则的冲突；不为通过内部限制删减必要引用，也不把此类失败直接写成赛事违规。工具缺失或检查未执行时如实说明缺项，不编写通过结论。
本次版式问题处理完且相应检查通过就结束，不按固定图数或页数补内容。
正式冻结材料仍走已有交付与完整性检查，不以普通排版结果冒充正式认证。

默认比赛轻量档；用户明说“精修/正式交付”时才按需读取 [精修细则](references/refine-mode.md)。
其中的作者问答、三层稿、交接证明与状态流程不作为普通任务的开工条件；调用现有工具仍遵守其实际检查。

## 什么时候停下来问作者

需要改变科学解释、覆盖受保护的冻结材料、付费安装或对外提交时。
普通版式与编译修复按已有授权继续，已经明确的格式选择不重复询问。

## 进度记录

开始与结束本阶段时，用 `<BUNDLE_ROOT>/qimen-local.cmd trace <PROJECT_ROOT> --skill qimen-typesetter --event start|end --outputs "<编译产物>" --note "<简述>"` 记录状态并触发成品核验（自动刷新项目时间线看板）。
