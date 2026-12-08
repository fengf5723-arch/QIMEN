# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·成章 | QIMEN Typesetter

**目标**：把已批准内容无漂移地排成可编译、页面干净的论文。

**输入**：Paper Strategy 批准的冻结内容、Claim Ledger、Results Manifest、FigureSpec 和交付候选；局部任务只需涉及的文件。

**输出**：可追溯 LaTeX/PDF、编译及页面 QA 证据；不获得科学内容或项目状态 authority。

**成功标准**：见「完成标准」。

## 先判断任务类型

1. **CUMCM 冻结交付（CROSS_MODEL_SAFE）**：通过 `$qimen-delivery` 的 staging/投影/完整性合同进入，复用有效批准，不重复询问已确认事项。
   只装配批准内容和图；`results/final_results.json` 只是上游 manifest 的可追溯投影，`项目状态.json` 只是后端局部状态。
   用既有 `scripts/checks/run_stage_gate.py --through step4`（或 step5）编译与页面检查，再用 `--verify-delivery` 复查；项目内的 `verify_delivery.py` 启动器调用同一入口。
   CUMCM 不运行 step0–step3 建模阶段；缺 TeX 时失败且不自动安装；`rendering_ready` 不等于 `submission_ready`。
   入口复查批准和冻结哈希，只复用编译、LaTeX log 与留白检查，不要求增加科学章节、图数或摘要字数。
2. **局部排版与诊断**（公式、表格、版式、单文件修改或编译诊断）：只在该范围内执行，不要求整套批准材料，不进入 step0–step5。
   已明确授权“审阅并排版”或“修改并测试”时，同一交付目标内不再索取相同批准；正常编辑按 AGENTS 的文件保护规则。
   局部任务不改变受保护的科学内容、原始数据或冻结证据；涉及冻结交付对象时仍走 staging、批准和哈希验证。
   完成标准是本次修改及相应检查通过；需要 PDF 时实际编译并做页面 QA，不把局部完成写成正式交付。
3. **独立从零工作流**（仅用户明确要求）：读 [references/standalone-workflow.md](standalone-workflow.md)，保留 step0–step5、真实性和实际 gate 要求。
   固定图数、最低页数、从零建模、补算灵敏度、重选绘图模式和自动概念图只属于这一流程，不反向驱动 CUMCM 主链。

## 规则

- 内容、证据或图合同缺口返回 Paper Strategy / `$qimen-figure`；不为通过后端检查补造结论、改结果或加图。
- 保留实际后端 gate、完整性验证、编译和页面 QA；gate 与批准合同冲突时记录具体失败并返回上游，不跳过检查、不声称完成。
- 普通版式或编译错误在授权范围内直接修复并验证。
- 未决作者判断相关成果保持 provisional/draft，按 `<BUNDLE_ROOT>/docs/refine-mode.md`「执行约定」处理。

## 按需资源

LaTeX 探测、安装或编译恢复读 `references/latex-bootstrap.md`；主模板 `assets/templates/main.tex`；附录排版读
`references/appendix-code-prose-style.md`（不改真实业务代码）。需要新图或图内容变化时返回 `$qimen-figure` 调用 QIMEN 原生 `cumcm_lab.figures` 模板体系。

## 完成标准

批准内容、公式和数字无漂移；所选后端实际检查通过；LaTeX/PDF 与页面 QA 可追溯。后端完成不等于 `SUBMISSION_READY`。
缺工具、证据或 gate 不兼容时如实报告候选限制，继续授权内可独立完成的版式工作，不声称最终交付通过。

## 何时停下问作者

涉及权限、不可逆操作、未决科学选择或关键缺失信息时询问；其余版式问题直接处理。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-typesetter」用 `scripts/preview_fast_draft.py` 做草稿预览。
