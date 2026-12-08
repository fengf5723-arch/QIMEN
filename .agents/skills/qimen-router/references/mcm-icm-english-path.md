# MCM/ICM 英文赛路径

用途：参加 COMAP 的 MCM/ICM 时，中文国赛流程需要改动的部分。规则以 COMAP 当年官方说明为准；
下列要点来自 COMAP 竞赛说明页 www.contest.comap.org/undergraduate/contests/mcm/instructions.html
（2026-09 核对），规则不确定时标记“待核对”。

## 官方要求（摘要）

- 提交物为一个英文 PDF，总页数不超过 25 页；这 25 页包括 Summary Sheet、目录、正文、参考文献、附录和代码，
  以及题目要求的特定内容（例如某些题要求的备忘录或信件）。
- Summary Sheet 是第一页，一页；COMAP 提供 Word/LaTeX 模板，建议最后写。
- 英文，字号不小于 12 pt；每页页眉须有队伍控制号（control number）和页码；任何一页都不得出现学生、指导教师或学校名称，
  除控制号外不得有身份信息。
- 不要另外发送数据、程序等非解答文件；代码若要呈现只能放在 PDF 内，并计入 25 页。
- 使用 AI 工具须按 COMAP 的 AI 使用政策附 “Report on Use of AI”，放在正文之后，不计入 25 页。
- 通过 COMAP 在线提交页上传，需要控制号、指导教师编号和所选题目；PDF 大小上限与文件命名按当年提交指南
  （近年指南为不超过 25 MB、以控制号命名），提交前再核对一次。

题目中的备忘录（memo）、信件（letter）、非技术报告等要求随题变化：只按当年题面写，不要套用往年格式，
也不要自行增加题面没有要求的文体。

## 与国赛流程的差异

| 方面 | CUMCM | MCM/ICM |
|---|---|---|
| 语言与首页 | 中文，摘要页 | 英文，一页 Summary Sheet |
| 篇幅 | 按国赛格式规范 | 全部内容合计不超过 25 页，代码也计入 |
| 题型分布（竞赛库计数） | optimization 63、prediction 35 居前 | evaluation 42、decision_policy 41、mechanism_modeling 32、optimization 32 居前 |
| 常见额外文体 | 较少 | 题目指定的 memo / letter / report |

竞赛库计数：MCM/ICM 66 题（2015–2025，`record_basis=official_page`），CUMCM 129 题（结构标注为整理者推断）；
一题多标签，仅用于准备优先级。MCM/ICM 相对更多评价、政策建议与机理类任务，建议提前准备：
指标体系与敏感性、政策情景对比、面向非专业读者的结论表达。

## 写作与版面建议（经验性）

- 25 页含代码：附录只放关键代码片段或伪代码。
- Summary Sheet：问题、方法、每问关键结果（带数字）、主要结论与建议；不堆方法名。
- 英文写作：同一概念全文用同一术语；数字、单位、图表编号与结果清单一致；避免 prove/optimal/significant
  超出证据的用词，和中文稿同样遵守 `AGENTS.md` 的最优性与统计措辞规则。
- 页数检查放进审稿步骤：`$qimen-review` 核对总页数、控制号、页码、身份信息与 AI 使用报告。
