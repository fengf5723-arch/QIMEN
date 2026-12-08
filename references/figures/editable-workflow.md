# Editable scientific figure workflow v1

本文件保留 V1 兼容接口。真实候选图片导入、比较选择和重建请接续
[visual-candidates-v2.md](visual-candidates-v2.md)；下文“当前接口”均指 V1 旧入口。

用于思想总览、数学结构和示意/结果综合图。简单数据图继续使用既有绘图路线。
这是局部候选制作流程，不替代 FigureSpec、Results Manifest、作者采用或交付批准。

## 四层职责与中间表示

| 层 | 输入 | 输出 / 实现 |
|---|---|---|
| figure-intent | 已有图意图、科学内容、版面目标 | intent.json：message、reader_task、original_idea、required_objects、required_relations、do_not_omit、acceptance、page_target、science_source |
| figure-concept | intent、可选参考说明 | concepts.json：1–2 个实际位置方案，阅读方向、视觉重点、借鉴说明；宿主选择/调整为一个 concept.json |
| figure-build | intent、选定 concept、绑定哈希的 science.json | figure.svg、build.json；具名元素与关系组、来源指针和哈希 |
| figure-review | 上述输入与实际输出 | figure.pdf、preview.png、page.pdf、page.png、review.json；自动检查与真实审图明确分开 |

`cumcm_lab.figures.figure_workflow` 负责 intent/concept/命令入口，
`editable_svg` 负责基于源内容的构建，`figure_review` 负责渲染、页尺度检查与审阅记录。

源内容 `science.json` 保存 title/subtitle/footer/caption、objects、relations。
每个 object 有稳定 ID、kind、label 和 provenance；v1 的 kind 为 node / geometry / plot。
geometry 保存 domain 和有 ID 的点、线、圆、多边形、折线、标签；坐标按统一比例尺映射。
plot 保存已有模板名与真实运行输出的数据。样例复用 convergence 模板，不添加推断或区间。
relations 保存 source/target 与可选 label。

构图 `concept.json` 只提供 elements[id]=[x,y,width,height]、relations[id].via/label_at、
width/height/width_mm 以及阅读方向。文字、科学边、坐标及结果不能从参考图或构图覆盖。
所有主要对象为具名 SVG group；箭头有独立 path，节点移动后重新计算连接端点。
综合图内的 Matplotlib SVG 以独立面板组合，保留文本并为内部 ID 加前缀。

## 正常使用方式

Python 环境需已有 QIMEN 建模依赖，以及可选 `figure-workflow` 依赖组。
CairoSVG 还需要本机可用的 Cairo；本实现没有安装器或隐式下载。
当前字体路线使用 Microsoft YaHei 与 DejaVu Sans，适配本轮 Windows 环境；
实际缺字、布局和数学文字仍须看渲染图核对，不宣称跨平台字体已验收。

1. 宿主先完成真实内容整理，绑定 `science_source.path` 和 SHA-256，说明图的表达任务。
   只选本图需要的科学对象；required_objects/relations 必须与该源文件一致。
   `layout_hints.layers` 给出对象阅读层次，不预先伪造任何研究结论。
2. 生成候选（路径由调用方选择，示例中的尖括号是位置变量）：

   `python -m cumcm_lab.figures.figure_workflow concept --intent <intent.json> --output <concept目录>`

   可加 `--reference <reference.json>`。参考元数据含 description、borrow；可选
   preferred_orientation=horizontal/vertical 影响候选排序。元数据哈希会保留。
   当前接口不识别图片像素、不调用模型、不复制图中数字。宿主若确实使用 Image/Nature
   草图，先核对实际结果，再提供构图说明；记录实际调用，不把接口可用写成模型已接通。
3. 选取一份候选，按真实内容调整位置和箭头路径，保存单个 `selected-concept.json`。
   概念方案本身不是已验收成图，长标签要通过分行或布局修订解决。

   `python -m cumcm_lab.figures.figure_workflow build --intent <intent.json> --concept <selected-concept.json> --output <新构建目录>`

   构建目录必须不存在；保存输入快照，不覆盖旧图或正式采用图。
4. 实际渲染：

   `python -m cumcm_lab.figures.figure_workflow review --intent <intent.json> --output <构建目录>`

   自动检查源哈希、对象/关系、SVG 再生成一致性、可编辑文本、位图、重叠框、
   导出完整性、最终尺寸字体与裁切。科学结论本身仍需针对源定义检查。
5. 宿主打开 preview.png 和 page.png，检查每个科学对象、箭头、文字、层级与缩小效果。
   `PENDING_RENDERED_INSPECTION` 不能当作视觉通过。实际检查后，调用
   `record_rendered_review(output, reviewer=..., observations=...)`，四项观察为
   science / visual / editability / paper_page；记录绑定当前源输入和成品哈希。
6. 如有问题，最多两轮局部修订，每轮新建目录。修改标签应回到科学源/显示文字，
   修改位置与箭头路线应回到 concept；不直接在终图上掩盖源内容问题。
   必须实际改一次标签/模块位置/箭头，再生成、渲染、复核。无进展则报告具体缺口。

## 三类实际样例

`python <BUNDLE_ROOT>/examples/figure-workflow/run_examples.py --output <新的工作目录>`

- A：f(x)=x² 的固定步长猜想，通过实际两组迭代和递推证明收缩为 0<α<1。
  图用分支关系与成立区间共同表达推理，不归因于作者新发现。
- B：三角形可行域 x≥0、y≥0、x+y≤1 与最大化 x+2y 的最优顶点；坐标精确、比例尺一致。
- C：真实执行 12 步梯度更新，既有数据模板绘图；所有迭代值由闭式解独立复核。

每例包含源输入、构图候选、选定方案、final/edited 的 SVG/PDF/PNG/论文页、
自动检查和实际修改说明。数值来自教学算例的真实执行，不冒充正式比赛实验。
样例自动运行后视觉审阅保持待办，须由看过图的宿主完成，不能自动填满评审字段。

## 第一版边界

- 三类声明的图形对象；不实现复杂插画、图片分割、任意照片矢量化。
- 当前 SVG 不接受任何嵌入位图；需要复杂局部位图时如实报告未支持，不能整图包 PNG。
- source fidelity 检查证明“图来自这些材料”，不证明材料的科学结论正确。
- page.pdf 是明确标注的 A4 候选验收页；正式论文中的浮动位置和整篇布局仍须走已有交付检查。
- REVIEWED_CANDIDATE 是本地产物描述，不写系统状态、不授予 SUBMISSION_READY。
- 不新增模型服务、Skill 数量、外部 provider 或研究状态机。

## 参考来源

借鉴 [PaperVizAgent](https://github.com/google-research/papervizagent) 的构图规划、
[AutoFigure-Edit](https://github.com/ResearAI/AutoFigure-Edit) 的参考到重建流程；未复制其代码。
Nature Figure 的草图与最终尺寸审查原则已用于本地边界设计，未修改该外部技能。
