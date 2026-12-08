# 排版后端工作流

## 角色与权限边界

- `qimen-typesetter` 在 QIMEN 主链中承担**排版、编译与页面 QA 后端**角色，不拥有建模决策、结果生产或科学内容裁决权。
- 跨 Skill 策略边界遵循 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`：
  - 正式论文主线的写作与排版装配不得触发、导入或依赖外部 `humanizer`、`humanizer-zh` 或 `paper-spine`，该规则的作用域与唯一例外由 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml` 的 `external-style-skills` 统一定义。
  - 科学事实与数字来源以登记结果清单和冻结证据为准（见 `evidence-authority`），排版过程不得篡改数值、公式或结论强度（见 `external-write-scope`）。

## 三种运行模式

1. **冻结交付渲染模式（默认主链）**：
   - 接收 `$qimen-delivery` 交来的已批准冻结内容（`论文/main.tex`、`delivery/handoff-manifest.json`、`delivery/integrity-proof.json` 与 `results/final_results.json`）。
   - 执行 `scripts/checks/run_stage_gate.py --project <PROJECT_ROOT> --through step5` 完成 `--no-bootstrap` 本地编译、`check_latex_log.py` 与 `check_paper_layout_whitespace.py --frozen-content`，输出 `检查结果/cumcm_rendering.json`。
   - 运行只读验证 `scripts/checks/run_stage_gate.py --project <PROJECT_ROOT> --verify-delivery` 核验输出 SHA-256 一致性；`rendering_ready` 为真不等于 `submission_ready`。
2. **多引擎快速导出与局部排版**：
   - LaTeX / DOCX 导出与编译：库函数 `cumcm_lab.paper_agent._typeset_docx.export_markdown_bundle` 与模块 `cumcm_lab.paper_agent.typeset_formal`（无独立命令行入口）。
   - Typst 极速排版：`qimen paper export-typst <paper.md> --out <dir> --contest cumcm|huaweibei|huashubei|mathorcup|mcm-icm|apmcm`。
   - IEEE EI 会议双栏转换：`qimen conference convert`。
   - 图表需求统一交由 `$qimen-figure` 及 `cumcm_lab.figures` 的 25 个原生 Matplotlib 模板生成，不在排版后端补造图表。
3. **独立从零流程（仅用户显式要求）**：
   - 按 `references/standalone-workflow.md` 组织模板装配、编译与页面检查，仍遵守真实数据与诚实报告底线。

## 交付前核验

- 编译后必须运行 `qimen paper qa --tex <论文.tex> --pdf <论文.pdf> --contest <赛事> --strict` 与 `qimen paper visual-audit` 检查日志、字体、页边距、断引与页数上限。
- 缺编译工具时如实交付源文件并标注未编译状态，绝不伪造编译通过。
