HISTORICAL_CORPUS_VALIDATED

# CUMCM 1992—2025 历史赛题知识库最终验收报告

## 一、执行结论

首行状态为 **HISTORICAL_CORPUS_VALIDATED**。20/20 验收门禁通过；未求解五套候选题，版本保持 0.6.0，未创建 v0.7.0 标签、未配置远程、未 push。

## 二、项目和数据路径

- 项目：`$env:USERPROFILE\Documents\Codex\2026-07-26\g\CUMCM-Modeling-Lab`
- 外部只读资料：`$env:USERPROFILE\Downloads\CUMCM历年赛题一键下载器_1992-2025\CUMCM历年赛题和附件_1992-2025`
- 独立解析缓存：`work/cumcm-history-cache/`（Git 忽略）
- 持久知识库：`knowledge/cumcm-history/`

## 三、资料完整性审计

下载清单 66 项，原始下载 66 个；重新计算哈希后缺失 0、哈希不符 0、尺寸不符 0。独立审计压缩包 38 个、展开成员 1742 个，解包失败 0。库存 2008 项，纳入 1788，排除非赛题/重复镜像材料 220，重复组 203。2019 E 官方更新存在；2024、2025 未发现占位文件。

## 四、读取年份范围

完整覆盖 1992—2025 共 34 个年份，处理顺序为 2025 逆序至 2001，再处理 1992—2000 合订题面；每年均有独立 checkpoint、年度 JSON/Markdown 与六张汇总 CSV。

## 五、正式赛题数量

正式赛题 **129** 道。代码集合：1992—1998 每年 A/B；1999—2018 每年 A/B/C/D；2019—2025 每年 A/B/C/D/E。每题均有 15 项契约产物。

## 六、小问总数

识别并建立稳定 ID 的小问 **445** 个；ID 形如 `CUMCM-2025-A-Q1`，数量和顺序已由 Schema 与专项测试验证。

## 七、附件总数与格式

纳入附件画像 **1647** 份。源库存格式：PDF 36、DOC 86、DOCX 22、XLS 61、XLSX 120、CSV 13、TXT 15、图片 989、ZIP 3、RAR 35、7Z 0、视频 36、其他/无扩展名 328。题面文件不被重复计作附件，因此源格式数与附件索引格式数口径不同。

## 八、Excel和数据表统计

Excel 工作簿 **181** 个（XLS 61、XLSX 120），Excel 工作表 **1045** 个；CSV 13 个、表 13 个。合计表格文件 **194**、表/工作表 **1058**、实际统计数据行 **18,845,175**、列 **43,884**。其中 Excel 为 7,294,997 行/43,777 列，CSV 为 11,550,178 行/107 列。

## 九、PDF、Word与图片统计

源库存 PDF **36**、DOC **86**、DOCX **22**、TXT **15**、图片 **989**。旧 DOC 通过 LibreOffice 临时转换后读取，未覆盖原文件；图片保留宽高、模式和用途元数据，不以 OCR 覆盖原图。

## 十、成功读取文件

库存共 2008 项；纳入语料并成功登记 1788 项，不可读 0。原始下载 66 个均存在且哈希可复算。知识目录现有 **12336** 个文件、约 63.66 MiB；这些是结构化元数据、索引、报告和解析记录，不含原始大型二进制题库。

## 十一、不可读与损坏文件

不可读文件 **0**，损坏文件 **0**，零字节文件 0，独立解包失败 0。失败任务 0。

## 十二、缺失附件

缺失附件 **0**。2003 A/C 的题内嵌表格按 `embedded_official_attachment` 登记；未把题内附录误报为缺失外部文件。

## 十三、逐年处理结果

| 年份 | 题目 | 小问 | 数据驱动 | 混合 | 预测 | 优化 |
|---|---|---|---|---|---|---|
| 1992 | 2 | 4 | 0 | 0 | 0 | 0 |
| 1993 | 2 | 7 | 0 | 0 | 0 | 0 |
| 1994 | 2 | 8 | 0 | 0 | 0 | 0 |
| 1995 | 2 | 8 | 0 | 1 | 0 | 0 |
| 1996 | 2 | 5 | 0 | 0 | 0 | 1 |
| 1997 | 2 | 10 | 0 | 0 | 0 | 1 |
| 1998 | 2 | 9 | 0 | 0 | 1 | 2 |
| 1999 | 4 | 13 | 0 | 2 | 1 | 2 |
| 2000 | 4 | 15 | 0 | 1 | 0 | 0 |
| 2001 | 4 | 5 | 1 | 0 | 0 | 0 |
| 2002 | 4 | 13 | 0 | 0 | 0 | 1 |
| 2003 | 4 | 11 | 2 | 4 | 3 | 0 |
| 2004 | 4 | 11 | 1 | 3 | 1 | 0 |
| 2005 | 4 | 15 | 4 | 2 | 3 | 2 |
| 2006 | 4 | 15 | 3 | 0 | 1 | 2 |
| 2007 | 4 | 19 | 3 | 2 | 1 | 0 |
| 2008 | 4 | 16 | 1 | 1 | 0 | 1 |
| 2009 | 4 | 19 | 1 | 2 | 0 | 2 |
| 2010 | 4 | 9 | 2 | 2 | 1 | 0 |
| 2011 | 4 | 13 | 3 | 0 | 1 | 0 |
| 2012 | 4 | 12 | 3 | 0 | 0 | 1 |
| 2013 | 4 | 15 | 4 | 2 | 1 | 0 |
| 2014 | 4 | 14 | 3 | 2 | 1 | 4 |
| 2015 | 4 | 17 | 2 | 0 | 0 | 0 |
| 2016 | 4 | 13 | 2 | 2 | 1 | 3 |
| 2017 | 4 | 12 | 4 | 2 | 0 | 1 |
| 2018 | 4 | 14 | 4 | 3 | 0 | 3 |
| 2019 | 5 | 16 | 4 | 2 | 1 | 2 |
| 2020 | 5 | 17 | 5 | 2 | 0 | 3 |
| 2021 | 5 | 16 | 4 | 2 | 1 | 3 |
| 2022 | 5 | 17 | 3 | 4 | 2 | 2 |
| 2023 | 5 | 18 | 4 | 5 | 2 | 4 |
| 2024 | 5 | 19 | 3 | 2 | 1 | 3 |
| 2025 | 5 | 20 | 5 | 3 | 1 | 1 |

## 十四、题型分类体系

由正文证据归纳 **25** 个可多标签分类：

| 标签 | 名称 | 题数 | 当前支持 |
|---|---|---|---|
| multi_stage_hybrid | 多阶段混合题 | 51 | fully_supported |
| optimization | 优化 | 44 | fully_supported |
| spatial_analysis | 空间分析 | 27 | unsupported |
| forecasting | 预测 | 24 | fully_supported |
| decision | 决策 | 21 | fully_supported |
| descriptive_statistics | 描述统计 | 20 | fully_supported |
| scheduling | 调度 | 15 | fully_supported |
| classification | 分类 | 14 | partially_supported |
| time_series | 时间序列 | 13 | fully_supported |
| comprehensive_evaluation | 综合评价 | 12 | fully_supported |
| routing | 路径 | 9 | fully_supported |
| signal_processing | 信号处理 | 8 | unsupported |
| parameter_estimation | 参数估计 | 7 | fully_supported |
| graph_theory | 图论 | 6 | fully_supported |
| physical_modeling | 物理建模 | 6 | fully_supported |
| integer_programming | 整数规划 | 5 | fully_supported |
| queueing | 排队 | 4 | partially_supported |
| statistical_inference | 统计推断 | 4 | fully_supported |
| control | 控制 | 3 | unsupported |
| image_processing | 图像处理 | 3 | unsupported |
| reliability | 可靠性 | 3 | partially_supported |
| mechanistic_model | 机理模型 | 2 | partially_supported |
| clustering | 聚类 | 1 | partially_supported |
| facility_location | 选址 | 1 | fully_supported |
| monte_carlo | 蒙特卡洛 | 1 | partially_supported |

## 十五、跨年趋势

| 阶段 | 题数 | 数据驱动 | 机理 | 混合 | 预测 | 优化 | 不支持 |
|---|---|---|---|---|---|---|---|
| 1992-2000 | 22 | 0.0% | 0.0% | 18.2% | 9.1% | 27.3% | 22.7% |
| 2001-2010 | 40 | 45.0% | 0.0% | 40.0% | 25.0% | 20.0% | 25.0% |
| 2011-2018 | 32 | 78.1% | 0.0% | 34.4% | 12.5% | 37.5% | 28.1% |
| 2019-2025 | 35 | 80.0% | 5.7% | 57.1% | 22.9% | 51.4% | 34.3% |

近年（2019—2025）数据驱动、混合任务和优化需求比例均高于早期阶段；这只是结构化任务需求统计，不代表模型运行效果。

## 十六、常见数据结构

高频现实领域：industry=53、public_management=42、economics=37、physics_engineering=26、transportation=21、general=18、environment=17、health_medicine=13、sports=12、energy=7。附件层面以图像序列/帧（BMP）、Excel/CSV 表、时间索引表、网络与路径、空间坐标/栅格、题面参数和文本记录为主；完整字段及单位证据位于逐附件 `schema.json`/`profile.json`。

## 十七、常见小问依赖

题级依赖模式：parallel_or_independent=80、dependent=49。共 49 道存在显式跨问依赖，80 道以并行或弱依赖为主；每道题均保存上游、下游、共享附件、误差传播和可并行性。

## 十八、高频基线

| 项目 | 题级记录数 |
|---|---|
| 直接规则或常数参照 | 49 |
| 可人工复核的简化方案 | 49 |
| 现行方案复算 | 44 |
| 首个可行解 | 44 |
| 贪心规则 | 44 |
| Last Value | 24 |
| Historical Mean | 24 |
| Drift | 24 |
| Seasonal Naive | 24 |
| 多数类 | 14 |
| 简单阈值规则 | 14 |
| 等权线性加权 | 12 |
| 单指标排序 | 12 |
| 原始信号统计量 | 8 |
| 简单移动平均 | 8 |

基线按任务类型选择；不因算法复杂而提高推荐，复杂模型必须与同口径基线比较。

## 十九、高频模型需求

| 模型需求 | 题数 |
|---|---|
| 可行基线方案 | 44 |
| 约束优化 | 44 |
| 空间插值/空间统计 | 27 |
| 朴素预测基线 | 24 |
| 时间序列或监督学习预测 | 24 |
| 稳健描述统计 | 20 |
| 分布可视化 | 20 |
| 由任务约束选择的可解释模型 | 19 |
| 规则调度基线 | 15 |
| 整数规划调度 | 15 |
| 多数类/规则基线 | 14 |
| 可解释分类器 | 14 |
| Rolling-origin回测 | 13 |
| 趋势季节模型 | 13 |
| 等权基线 | 12 |
| 熵权/CRITIC+TOPSIS | 12 |
| 最短路/网络优化 | 9 |
| 滤波与频域分析 | 8 |
| 最小二乘参数估计 | 7 |
| Bootstrap区间估计 | 7 |

## 二十、高频验证方式

| 验证方式 | 题数 |
|---|---|
| 量纲与边界检查 | 44 |
| 极端情景与独立复算 | 44 |
| 约束逐项复算 | 44 |
| 目标值独立重算 | 44 |
| 可行性与敏感性分析 | 44 |
| 按时间顺序留出 | 24 |
| Rolling-origin回测 | 24 |
| 与朴素基线同起点比较 | 24 |
| 分层留出或交叉验证 | 14 |
| 类别不平衡指标 | 14 |
| 混淆矩阵 | 14 |
| 权重扰动 | 12 |
| 方法间排序一致性 | 12 |
| 指标方向审计 | 12 |
| 保留时序的分割验证 | 8 |
| 频域/时域交叉检查 | 8 |
| 噪声敏感性 | 8 |
| 参数不确定性 | 7 |
| 留出观测拟合 | 7 |
| 可辨识性检查 | 7 |

## 二十一、常见错误与模型滥用

| 项目 | 题级记录数 |
|---|---|
| 中：若未以同一验证切分比较候选模型 | 129 |
| 将题面未声明条件当成事实 | 129 |
| 忽略单位、边界或数据生成过程 | 129 |
| 用后问答案或评价结果反向构造前问输入 | 86 |
| 题意输出未逐问对齐，结论缺少证据链 | 66 |
| 给出目标值但不证明方案可行，也不复算约束 | 44 |
| 未来信息进入特征或标准化 | 35 |
| 候选模型测试起点不一致 | 35 |
| 只报拟合优度，不做时间有序外推验证 | 18 |
| 全数据预处理后再切分 | 8 |
| 同一实体重复记录跨训练测试集 | 8 |
| 机理参数不可辨识却仍作唯一解释 | 2 |
| 公式复杂但参数、量纲和边界条件不可检验 | 1 |

重点风险包括：逐问输出未对齐、后问信息泄漏到前问、复杂模型没有基线、时间切分泄漏、约束/目标未独立复算、评价指标方向与权重未经审计、把统计相关误写成因果。

## 二十二、七个Skill覆盖结果

Skill 快速校验 **7/7** 通过、失败 0。问题×九维状态：{'fully_supported': 528, 'partially_supported': 473, 'requires_domain_expert': 20, 'requires_new_plugin': 140}；小问×九维状态：{'fully_supported': 1867, 'partially_supported': 1990, 'requires_domain_expert': 20, 'requires_new_plugin': 128}。整体题级：fully_supported 63、partially_supported 30、unsupported 36、requires_domain_expert 0、requires_new_plugin 0。整体状态与维度状态口径不同。

## 二十三、主要能力缺口

| 能力 | 受影响题 | 受影响小问 | 近年题 | 推荐插件 |
|---|---|---|---|---|
| spatial_analysis | 27 | 22 | 8 | gis |
| classification | 14 | 17 | 6 | 无 |
| signal_processing | 8 | 10 | 5 | signal-processing |
| reliability | 3 | 2 | 2 | 无 |
| queueing | 4 | 5 | 1 | 无 |
| control | 3 | 2 | 1 | 无 |
| mechanistic_model | 2 | 1 | 2 | 无 |
| clustering | 1 | 0 | 1 | 无 |
| image_processing | 3 | 1 | 1 | computer-vision |
| monte_carlo | 1 | 1 | 1 | 无 |

## 二十四、能力缺口优先级

| 顺序 | 能力 | 优先分 | 实现成本 | 依赖成本 | 验证难度 | 建议版本 |
|---|---|---|---|---|---|---|
| 1 | spatial_analysis | 120 | 3 | 4 | 3 | post-v0.7 roadmap |
| 2 | classification | 71 | 3 | 2 | 3 | post-v0.7 roadmap |
| 3 | signal_processing | 44 | 5 | 4 | 3 | post-v0.7 roadmap |
| 4 | reliability | 18 | 3 | 2 | 3 | post-v0.7 roadmap |
| 5 | queueing | 16 | 3 | 2 | 3 | post-v0.7 roadmap |
| 6 | control | 13 | 3 | 2 | 3 | post-v0.7 roadmap |
| 7 | mechanistic_model | 13 | 3 | 2 | 5 | post-v0.7 roadmap |
| 8 | clustering | 7 | 3 | 2 | 3 | post-v0.7 roadmap |
| 9 | image_processing | 7 | 5 | 4 | 5 | post-v0.7 roadmap |
| 10 | monte_carlo | 7 | 3 | 2 | 3 | post-v0.7 roadmap |

优先级来自频率、近年价值、覆盖影响、验证可行性和成本，而不是算法新颖程度。

## 二十五、本地检索索引

九类 JSONL 共 **5581** 条分面记录；核心可检索记录 **2221**（问题 129、小问 445、附件 1647），倒排词元 15101，未安装大型语义模型。示例：`python scripts/search_cumcm_history.py --year 2023`、`--tag optimization`、`--query "时间序列 预测 优化"`、`--support partially_supported`。

## 二十六、能力提升隔离评测

| 指标 | Before | After | 变化 |
|---|---|---|---|
| baseline_relevance | 0.000 | 1.000 | +1.000 |
| evidence_traceability | 0.000 | 1.000 | +1.000 |
| model_candidate_relevance | 0.000 | 1.000 | +1.000 |
| model_piling_rate | 0.000 | 0.000 | +0.000 |
| question_dependency_accuracy | 0.222 | 1.000 | +0.778 |
| retrieval_precision | 1.000 | 1.000 | +0.000 |
| retrieval_recall | 0.248 | 1.000 | +0.752 |
| task_identification_precision | 0.667 | 1.000 | +0.333 |
| task_identification_recall | 0.148 | 1.000 | +0.852 |
| unsupported_capability_precision | 0.556 | 1.000 | +0.444 |
| validation_plan_coverage | 0.000 | 1.000 | +1.000 |

分层案例 9 个；After 只读取原题对象和附件结构，未读取生成摘要。任务召回 0.148→1.000，检索召回 0.248→1.000，模型堆砌率保持 0.000。

## 二十七、v0.7.0五套候选赛题

| 等级 | 赛题 | 名称 | 小问 | 附件 | 覆盖 | 风险 |
|---|---|---|---|---|---|---|
| 第一推荐 | 2025-D | 矿井突水水流漫延模型与逃生方案 | 4 | 10 | fully_supported | medium |
| 第二推荐 | 2023-C | 蔬菜类商品的自动定价与补货决策 | 4 | 4 | fully_supported | medium |
| 第三推荐 | 2020-E | 校园供水系统智能管理 | 4 | 5 | fully_supported | low |
| 备用一 | 2022-A | 波浪能最大输出功率设计 | 4 | 7 | fully_supported | medium |
| 备用二 | 2021-C | 生产企业原材料的订购与运输 | 4 | 4 | partially_supported | medium |

只完成候选选择与 72 小时阶段规划，未自动求解。

## 二十八、运行时间和资源使用

任务账本时间窗：2026-08-02T07:37:03+00:00 至 2026-08-02T12:28:33+00:00，跨度 4.86 小时（包含多次断点续跑和验收）；最后一次全量断点刷新 2026-08-02T12:27:24+00:00 至 2026-08-02T12:29:30+00:00。Python 3.13.5；LibreOffice 可用，7-Zip 未安装但 ZIP/RAR 由本地安全解包路径完成。解析缓存 2181 个文件、1.82 GiB；知识库约 63.66 MiB；验收时磁盘可用 62.51 GiB。

## 二十九、单元测试与回归

历史专项：13 通过、0 失败、0 错误；全量单元/集成回归：230 通过、0 失败、0 错误。结构、依赖、路由评测、复杂度审计均通过。七 Skill 7/7；七套旧烟雾项目 7/7 只读通过；综合门禁 20/20。

## 三十、Git状态

报告生成时 HEAD：`9fd8896b8ea21a5a395e0bf27a8063522bdb84e2`；HEAD 标签：v0.6.0；项目版本 0.6.0；远程数量 0；工作树状态：dirty（36 条顶层/文件状态记录，均为本任务变更）。未创建 v0.7.0 标签、未 push、未配置远程；未把外部原始赛题或解析缓存加入 Git。

## 三十一、已知限制

本阶段证明的是语料读取、路由、证据和工程闭环能力，不证明候选题已经求解，也不证明任一模型在真实比赛中最优。图片/视频只做结构元数据审计，尚未逐帧语义理解；部分老题分组信息需以当年官方规则复核。两个非阻断资料警告仍保留：`download-failures.json` 缺失；下载报告内嵌根目录名称与提供目录名称不同。它们未造成清单缺失、哈希不符或解包失败。

## 三十二、恢复方法或下一步建议

未完成任务：0；失败任务：0；待办任务：0；skipped 历史任务：45（伪题、陈旧附件或排除材料，均有原因）。未解决警告：2 个非阻断来源记录警告。

精确恢复命令：

```powershell
python scripts/build_cumcm_history.py --source-root "$env:USERPROFILE\Downloads\CUMCM历年赛题一键下载器_1992-2025\CUMCM历年赛题和附件_1992-2025" --resume
```

复验命令：`python scripts/validate_cumcm_history.py`。下一阶段只应从五套候选中人工确认一题后启动 72 小时实战；不得自动求解或创建 v0.7.0 标签。
