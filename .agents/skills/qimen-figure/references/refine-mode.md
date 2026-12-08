# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·绘象 | QIMEN Figure

**目标**：每张正式图回答一个评委会问的问题，且只展示已登记的证据。

**输入**：结果清单、源实验/冻结接口、警告快照和 Claim Ledger（先验证；图不是科学数字的来源）；
`<BUNDLE_ROOT>/references/figures/reviewer-memory.md`、`<BUNDLE_ROOT>/references/figures/competition-figure-principles.md`、
`<BUNDLE_ROOT>/references/figures/chart-selection.md`；
选定模态后再读 `<BUNDLE_ROOT>/references/figures/template-library.md`，做 QA 时读 `<BUNDLE_ROOT>/references/figures/qa-contract.md`。

**输出**：逐图 FigureSpec、源哈希、渲染入口、SVG/PDF/PNG、QA 报告、图注、纸面 PDF 检查和评审记录，成套可追溯。
图数据与输出属于 `<PROJECT_ROOT>`，临时渲染只写 `<WORKSPACE_ROOT>`。

**成功标准**：所有图的结论与结果清单证据等级相同；未知未来 FigureSpec 版本或冻结源哈希不一致时失败关闭。

## 决策规则

- 先建 `FigureIntent`，执行五项 Figure Value Test 和 `detect_result_type()`，再运行 Figure Planner；五项均为 false 时输出
  `NO_FIGURE_NEEDED`。不按字数、章节或固定图数补图——固定数量只是上限。
- 任一面板缺登记证据时删除该面板或暂停；不补造误差带、显著性、可行域、路径、排序或机制。
- 确定性/优化结果不加自动误差棒、CI 与 p 值；随机仿真只用登记重复；显著性标注只消费真实统计推断。
- 预测图展示时间边界、基线、区间或明确点预测，不泄漏时间；优化图区分已评估点、可行域、bound/gap 与全局最优，启发式和 time limit 不升级；
  综合评价图要有等权或登记基线与排名稳定性边界，权重不等于绝对重要性；统计图效应量和区间优先，不自动删异常点，相关图不画成因果机制；
  3D 透视不能代替距离、接触或可行性证书。

## 做法

1. `<BUNDLE_ROOT>/scripts/plan_figures.py` 生成候选、S/A/B/C 优先级与拒绝理由。`Beautify Mode` 保持图表类型，`Redesign Mode` 按数据与数学语义选型、可改变类型。
2. 从 `<BUNDLE_ROOT>/templates/figure-spec.json` 建逐图 FigureSpec，用 `<BUNDLE_ROOT>/scripts/validate_figure_spec.py` 校验；进入渲染或冻结时验证源哈希。
3. 默认 Matplotlib：`<BUNDLE_ROOT>/scripts/render_figure_template.py` 只消费 FigureSpec 已登记并通过哈希校验的 JSON 面板快照。
   MATLAB、draw.io 或 academic SVG 在 FigureSpec 中显式选择；渲染、预览、导出和 QA 中途不换后端。
4. 统一语义色、可编辑 SVG 文本、PDF 和高分辨率 PNG，按单栏/双栏/整页最终尺寸设计。自动 QA 后把图放进真实论文 PDF，在页尺度检查字体、拥挤、留白、图注、色条和图例。
5. 正式替换旧图前做同一量规、匿名顺序的新旧图对比，登记评审意见和修改闭环。

## 构图到可编辑 SVG（总览 / 数学结构 / 综合图）

需要探索构图、参考图片重建或制作综合科研图时，读取
`<BUNDLE_ROOT>/references/figures/editable-workflow.md`，执行 figure-intent → figure-concept → figure-build → figure-review。
复用已有 FigureIntent 的表达目标与科学依据，不另立 Claim、证据或批准权威。
构图候选只决定布局；所有文字、关系、几何与数据从绑定的源内容读取。
需要图片候选时再读 `<BUNDLE_ROOT>/references/figures/visual-candidates-v2.md`：
通过 `cumcm_lab.figures.figure_candidates` 导入真实候选图/描述和元数据，逐一比较并登记选择及淘汰理由。
宿主实际审图后提供布局坐标；构建会消费选定布局并保存图像、元数据、选择和逐对象来源哈希。
代码本身不调用图像模型；只有保留真实宿主调用与图片证据时才能报告宿主已生成候选，不得称为全自动内嵌 Image。
用真实 SVG 与论文页预览审查，最多两轮局部修订；保存源输入、候选、修改记录和哈希绑定的审图意见。
通过本流程只形成已审查候选图，正式采用仍使用既有 FigureSpec、来源和交付门禁。
简单数据图继续按上述直接绘图路线处理；academic SVG 旧入口继续承担简单节点关系图。

## 数学直觉接口

Mathematical Abstraction、Structure Discovery、Innovation Router 或 Guess–Prove–Verify 发现可视结构时，可调用
`cumcm_lab.figures.visualization_candidate_from_structure` 生成 advisory `VisualizationCandidate`：保留结构状态、源证明/实验和 `user_original_idea`，
不新增项目 Gate，不把候选升级为创新；已登记证据覆盖 FigureIntent 后才进入 FigureSpec。

## 何时停下问作者

要替换作者已选的正式图、删除承重面板，或某问没有任何可画的登记证据时。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-figure」执行。
