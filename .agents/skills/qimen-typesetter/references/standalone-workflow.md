# 独立排版流程（按需读取）

仅当用户明确要求脱离冻结交付主链、直接从现有素材独立装配与排版整篇论文时启用本指南；日常冻结交付与局部修错以 `SKILL.md` 和 `references/workflow.md` 为准。

## 核心纪律

- **真实证据与零漂移**：论文中所有数据、表格与图均须来自项目真实计算结果（如 `results/final_results.json` 或 `outputs/results-manifest.json`），不得编造数字、补造实验或篡改结论边界。
- **跨 Skill 策略绑定**：正式论文主线的写作与排版装配不得触发、导入或依赖外部 `humanizer`、`humanizer-zh` 或 `paper-spine`，作用域与唯一例外统一由 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml` 的 `external-style-skills` 定义，本文件不另行规定。
- **图表来源统一**：科研数据图统一通过 `$qimen-figure` 调用 QIMEN 原生 `cumcm_lab.figures`（25 个 Matplotlib 模板）生成并导出高清向量/位图，不在排版阶段凭空插图。
- **诚实工具状态**：本地缺少 XeLaTeX 或 Typst 时，交付完整可编译源文件并在报告中写明缺失工具与未完成检查，不静默联网安装，不假称编译通过。

## 推荐执行步骤

1. **环境探测与模板选型**：
   - 运行 `scripts/latex/latex_runtime.py probe --project <PROJECT_ROOT>` 确认本机 XeLaTeX/latexmk/Perl 状态，或确认本机 `typst` 可用性。
   - 按赛事选择模板：中文国赛用 `assets/templates/main.tex`（或 `assets/templates/typst/cumcm/template.typ`）、MathorCup 用 `assets/templates/mathorcup.tex` + `qimen-paper.sty`、APMCM/MCM/ICM 用 `assets/templates/apmcm.tex` 或对应 Typst 模板。
2. **结构装配与交叉引用**：
   - 保持摘要第 1 页完整落版（含 `\label{abstract:end}`），正文用 `\label{body:start}` 与 `\label{body:end}` 标注边界，附录另起页并用 `\label{appendix:start}` 标注。
   - 统一公式编号、三线表样式、图表题注与 `\cite` 文献引用。
   - 附录代码与学术文风规范见 `references/appendix-code-prose-style.md`。
3. **编译与质量门禁**：
   - 使用 `scripts/latex/latex_runtime.py compile --no-bootstrap --project <PROJECT_ROOT>` 或 `qimen paper export-typst` 执行实际编译。
   - `scripts/checks/run_stage_gate.py` 统一调用 `check_latex_log.py` 与 `check_paper_layout_whitespace.py`；`scripts/checks/check_result_ranges.py` 与 `scripts/checks/check_result_consistency.py` 需单独运行。
   - 运行 `qimen paper qa` 与 `qimen paper visual-audit` 检查编译日志、字体嵌入、页边距、空白页及实际页数边界。
4. **交付整理**：
   - 确认源文件、PDF 成品、检查报告与支撑代码清单一致；正式竞赛封卷交由 `$qimen-delivery` 的 `qimen delivery pack` 完成。
