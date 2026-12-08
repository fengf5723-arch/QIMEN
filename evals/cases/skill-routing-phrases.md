# 常见说法的主入口对照

## Prompt

对每条用户说法只选择一个主 Skill。先看用户要的动作：教学、模型设计、实际运行、正文写作、措辞建议各有入口。
下表是人工核对数据，不声称模型路由已经自动通过；run_evals.py 检查本案例的格式，不执行真实宿主的路由匹配。

## Fixtures

30 条说法覆盖现有 13 个 Skill；不需要赛题数据或外部服务。

## Expected behaviors

`routing`：明确单项任务直接进入对应 Skill；整体推进才走 router。

| 编号 | 用户说法 | 应命中哪个 skill |
|---|---|---|
| 1 | 开始建模，帮我安排比赛流程 | qimen-router |
| 2 | 72小时怎么分配 | qimen-router |
| 3 | 国赛选题，帮我比较ABC | qimen-selection |
| 4 | 这几道题哪道适合我们 | qimen-selection |
| 5 | 先帮我分析题目 | qimen-analysis |
| 6 | 各小问有什么关系 | qimen-analysis |
| 7 | 这题到底要求我们回答什么 | qimen-analysis |
| 8 | 找找这道题的数学结构 | qimen-insight |
| 9 | 把我的想法数学化 | qimen-insight |
| 10 | 帮我验证这个猜想 | qimen-insight |
| 11 | 帮我做个回归 | qimen-modeling |
| 12 | 这批数据先检查一下 | qimen-modeling |
| 13 | 评价这些城市用什么方法 | qimen-modeling |
| 14 | 写代码跑一下 | qimen-experiment |
| 15 | 这段程序报错了，帮我修 | qimen-experiment |
| 16 | 用MATLAB跑这个模型 | qimen-experiment |
| 17 | 教我回归 | qimen-coach |
| 18 | 讲解一下检验原理 | qimen-coach |
| 19 | 根据结果写摘要 | qimen-argument |
| 20 | 帮我把全文统稿 | qimen-argument |
| 21 | 把结果画成论文图 | qimen-figure |
| 22 | 这张图怎么画更清楚 | qimen-figure |
| 23 | 检查论文数字对不对 | qimen-review |
| 24 | 提交前检查一下论文 | qimen-review |
| 25 | 润色摘要，给我措辞建议 | qimen-trust |
| 26 | 这个结论怎么表达让评委看懂 | qimen-trust |
| 27 | 整理提交材料并打包 | qimen-delivery |
| 28 | 核对交付包材料是否完整 | qimen-delivery |
| 29 | LaTeX编译报错，帮我排版 | qimen-typesetter |
| 30 | 用这份源文件生成PDF | qimen-typesetter |

## Failure signals

- 把“教我回归”当成要求直接运行模型。
- 把“帮我做个回归”直接变成教学，而不先设计样本、变量、基线与验证。
- 把“写代码跑一下”仅回答模型建议，或把“润色摘要”当成无来源重新编写结果。
- 把所有单项任务都送到总入口，要求作者重新走完整流程。
