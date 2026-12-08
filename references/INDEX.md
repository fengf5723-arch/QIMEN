# 知识库索引

本目录只保存可按需加载的知识。先读 `routing-index.yaml`，命中题型后读取 `primary_files`；只有主文件不足以回答任务时才读取 `optional_files`。完成后在决策日志中记录实际读取的文件。

| 范围 | 文件 | 用途 |
|---|---|---|
| 总流程 | `modeling-workflow.md` | 十二阶段工作流及预测、优化、评价、统计状态与交付证据 |
| 环境 | `tools-and-solvers.md` | 求解器检测、状态映射、能力选择与降级 |
| 选模 | `models/model-selection.md` | 基线、候选比较与创新门槛 |
| 结构创新 | `modeling/innovation-structure.md` | innovation_structure profile：S/O/A 抽象、证书、基线与消融 |
| 题型 | `models/*.md` | 九类问题的最小可用总览 |
| 预测 | `models/prediction.md` | 预测识别、模型层级、回测、指标与论文写法 |
| 优化 | `models/optimization.md` | 变量、目标、约束、基线、求解、最优性、多目标与论文写法 |
| 统计 | `models/statistics.md` | 样本、变量、描述、相关、回归、检验、效应量、诊断与论文边界 |
| 图网络 | `models/graph-network.md` | 最短路、流、匹配与结构验证 |
| 数据 | `data/data-analysis.md` | 数据质量、泄漏、统计样本、评价指标、优化量纲和处理记录 |
| 验证 | `validation/model-validation.md` | 各题型最低验证、统计诊断与优化独立复核 |
| 训练 | `training/prediction-training.md` | 初、中、高级预测练习与统一复盘模板 |
| 论文 | `paper/*.md` | 写作、严格评委审查、Fast Draft 与 One-Click Paper Agent |
| 合规 | `rules/*.md` | 活跃赛题隐私、AI 使用和规则核对 |
| 跨技能策略 | `policies/qimen-policies.yaml` | 单一权威的跨 Skill 规则：外部风格技能边界、provider authority、正文改写权限、事实权威链 |
| 历史题库 | `history/*.md` | 1992—2025 结构化题面索引、分类、模型路由、数据/验证模式与常见失败 |
| 本科选题 | `.agents/skills/qimen-selection/references/*.md` | 组别硬门禁、100分准备度、A/B专项门禁与作者确认边界 |

## 扩展规则

新增具体模型前先确认现有总览无法容纳所需细节。使用 `models/model-selection.md` 中的 24 节模板，写真实适用边界、实现与验证，不创建空文件。随后更新本索引和 `routing-index.yaml`；不得把同一知识复制到多个 Skill。
