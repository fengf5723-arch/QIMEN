---
name: qimen-router
description: "安排数学建模项目的整体流程和比赛时间，新题衔接文献启发与人机选模，复用已有工作。主触发：开始建模、继续上次项目、72小时怎么分配、安排比赛流程；明确的单项任务直接用专业入口。"
---

# 奇门·门枢

## 做什么

把请求送到最合适的入口，并在当前授权内推进到用户要的结果。
单项任务直接处理，不强制走完整建模流程；比赛以完成各问和可靠验证为先。

## 需要什么输入

用户请求、题目或已有项目目录；有已有记录才读取，保留有效决定与结果。
只读当前任务所需材料。毕业论文走仓库的毕业论文入口，不套用竞赛问答和时间表。

## 做到什么程度算完

| 用户要做的事 | 主入口 |
|---|---|
| 比较赛题、选哪一题 | qimen-selection |
| 读题、拆小问 | qimen-analysis |
| 数学结构、论文启发、把想法数学化 | qimen-insight |
| 检查数据、比较建模路线、设计模型与验证 | qimen-modeling |
| 写代码、运行、修报错 | qimen-experiment |
| 画图、改科学图 | qimen-figure |
| 写论文、摘要、改正文 | qimen-argument |
| 现有段落的措辞建议 | qimen-trust |
| 检查论文错误 | qimen-review |
| 整理和打包材料 | qimen-delivery |
| 排版、编译、页面检查 | qimen-typesetter |
| 教学、训练、复盘 | qimen-coach |

收到新的完整赛题或开放建模请求，默认衔接 `qimen-analysis → qimen-modeling`：先把题读对，再按立模中的文献启发流程主动检索相关研究，给出基线、少量不同路线、推荐理由与值得共同判断的问题。立模动手算之前，先把题面中的先后顺序、容量边界和时间切分核对成简明约束清单，防止漏写现实约束导致求解器给出伪最优解。结构推导和作者直觉按需交 `qimen-insight`，再把判断与验证结果带回选模。
用户已表达“每题找论文和新观点”的偏好，无需每次询问是否联网找灵感；检索使用公开、抽象的结构关键词，活跃赛题的私密附件和未公开方案保留本地。局部修图、计算、润色或明确限定范围的请求不重新启动此流程。
继续项目优先读取已有候选、检索和作者决定；只在新机制、反例、数据或未决分叉出现时补查与提问，保留被否决路线及原因。
需要查看比赛进度时，Windows 可用 `<BUNDLE_ROOT>/qimen-local.cmd timeline <项目目录> --text`；记录某一步可用同一入口的 `trace --help` 查看参数。其他环境用绑定当前 bundle 的 Python 调用 `-m cumcm_lab.qimen_cli`。进度记录是可选的，已有项目无需补造历史记录。

读题交付逐问要求，实验交付可复现结果，绘图消费已登记证据，审查只定位问题；提交合规由审查与交付入口按当年规则核对。交接时说明已检查内容、证据位置和缺项，不把完成上游任务当成下游已通过。

摘要、完整候选论文和修改现有稿分别按 [立论的按需写作入口](../qimen-argument/SKILL.md#需要什么输入) 读取已有说明；科学核验仍然有效，不因此加载整套正式交付。

说明本轮入口、已完成内容、结果位置和实际缺项；交接不等于结束用户的连续任务。
默认比赛轻量档，不强制先填问答、建三层稿或交接清单；先有逐问答案、基线和可信实验，再写论文。
继续已有任务先读 `status` 的最近运行和成果：摘要措辞用现有 `incremental.refresh_candidate(section_updates=...)` 核对事实，不重求解；图的布局或面板文字用 `incremental.refresh_figure_layout` 和已有 FigureSpec 重渲染，不改数据。
数据变化先重审数据，再按已知依赖运行受影响实验，旧审查失效、旧成果保留；没有依赖映射时说明无法可靠选择实验，不声称已自动增量求解。中断用 `build_paper(resume=True, run_id=...)` 读取原检查点，完成步骤不重跑；无求解器内部断点时从最近完整步骤重跑，不承诺任意位置续算。
时间安排可看 [72 小时建议](references/cumcm-72h-playbook.md)，美赛差异看 [MCM/ICM 英文赛说明](references/mcm-icm-english-path.md)，亚太赛与 2026 英文赛规范看 [APMCM 英文赛路径](references/apmcm-english-path.md)。
参赛执行遵循「默认自由代码主干 + 按需内置题型引擎」的主次分工：
- **默认主路径（自由代码 + 5 步查账封卷门禁，通吃所有赛题）**：团队或智能体按赛题自由编写 Python/MATLAB 求解脚本（如 `src/*.py` 产出 `outputs/tables/*.csv` 与 `figures/*.png`），依次用 5 道核心命令守住交付底线：`qimen doctor`（体检环境）→ `qimen manifest collect --project <项目目录> --verify`（登记并锁死表图 SHA-256 摘要）→ `qimen figure audit <图目录> [--english-only]`（核查 300 DPI、黑白灰度对比与零中文残留）→ `qimen paper deai` 与 `qimen paper qa --tex <论文.tex> --pdf <论文.pdf> --contest <赛事> [--max-body-pages <正文页数上限>] --strict`（去 AI 味防改反硬锁与三段式 PDF 质检）→ `qimen delivery pack --project <项目目录> --contest <赛事>` 与 `qimen report --project <项目目录>`（官方命名封卷与离线体检驾驶舱）。
- **标准题型内置加速引擎（按需选用）**：当子问题属于标准时间序列预测、线性/混合整数规划、多指标综合评价或常规统计检验时，可直接调用 `qimen prediction run`、`qimen optimization run`、`qimen evaluation run` 或 `qimen statistics run` 复用内置同口径基线与防泄漏切分；毕业论文独立走 `thesis` 入口。
竞赛库路径可以用环境变量 `QIMEN_COMPETITION_LIBRARY` 指定，命令参数指定的路径优先。
历史题库用法看 [竞赛库说明](references/competition-library.md)；题库缺失仍继续当前题目，不把旧结果当本题证据。

默认比赛轻量档；用户明说“精修/正式交付”时才按需读取 [精修细则](references/refine-mode.md)。
其中的作者问答、三层稿、交接证明与状态流程不作为普通任务的开工条件；调用现有工具仍遵守其实际检查。

## 协作与并行节律

- **前期单主线收口**：读题、数据体检、立模与基线对照保持在单一主会话中完成，确保全题假设、变量口径与数据陷阱理解一致，不提前拆分。
- **有界并发（2–3 路互斥）**：仅当子任务真正独立且文件所有权严格互斥时（如独立小问的敏感性实验、分模块图表绘制与排版校验），才拆分为 2–3 个轻量工作单元；禁止为普通任务拉起臃肿的多代理群。
- **封卷前独立只读对抗审稿**：冻结定稿与打包前，安排一次独立只读审查（采用异构模型或全新审稿会话），专查混杂偏置、时间泄漏、基线胜率与题面逐字漏项，只输出可定位问题清单与复验建议，由主线统一复核后修订。

## 什么时候停下来问作者

范围、题目选择、关键科学解释或权限确实需要新决定时，先准备候选与建议。
只暂停依赖该决定的工作，其余已授权分析与可逆准备继续；不重复索取已有明确决定。

## 进度记录

阶段切换或汇总进度时，用 `<BUNDLE_ROOT>/qimen-local.cmd trace <PROJECT_ROOT> --skill qimen-router --event start|end --note "<简述>"` 留痕并自动刷新时间线看板；需要回放宿主会话时运行 `<BUNDLE_ROOT>/qimen-local.cmd timeline <PROJECT_ROOT> --session auto`。
