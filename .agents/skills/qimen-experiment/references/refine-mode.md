# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·推演 | QIMEN Experiment

**目标**：把选定的模型可复现地跑出来，所有结果（包括失败）都有实验记录，只有复核通过的结果进入结果清单。

**输入**：模型设计、工作区说明、`<BUNDLE_ROOT>/config/output-conventions.md`、`<BUNDLE_ROOT>/references/tools-and-solvers.md`；
项目配置（`<PROJECT_ROOT>`，`data/raw/` 只读）。临时运行只写 `<WORKSPACE_ROOT>`。

**输出**：`experiments/runs/<experiment_id>/`（配置快照、数据/配置哈希、种子、环境、日志、警告快照、产物）、结果清单更新、
按实验编号命名的图表与表格、Artifact Index v2。

**成功标准**：给出可复现入口、实际命令、退出状态、测试结果、实验和产物路径；明确未运行、失败、降级、近似解和未知最优性；
只有证据满足状态条件时才建议推进。

约定：路径根见 `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`；用户最新明确指令优先于本 Skill 的做法建议；
授权复用与未决作者判断按 `<BUNDLE_ROOT>/docs/refine-mode.md`「执行约定」；科学事实只来自已登记实验（`evidence-authority`，
`<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`）。

## 做法

1. 检查真实环境、依赖、后端和许可证；不可用时走登记的降级路径并写入实验记录。
2. 用配置、相对路径和固定种子；保存数据/配置哈希。
3. 每次运行创建唯一实验编号，先登记 `pending`；图表和表格用实验编号命名，并关联生成入口、数据、配置和参数；失败也保存状态、日志和错误。只有成功实验能更新当前结果清单，历史实验与清单备份不覆盖。
4. 承重验证先跑一个参数、路径、库存或结果的突变负例。随机实验为每个 bank 登记 `development`、`regression` 或 one-shot `holdout`，
   调参用过的 bank 不再称 final。概率阈值先登记它约束的是样本频率、期望、机会约束还是总体概率；后两类用冻结候选的新鲜 holdout
   和单侧下置信界认证，候选变更后旧 holdout 失效。
5. 运行后执行 `python <BUNDLE_ROOT>/scripts/validate_results.py --project <project>`、状态验证与
   `python <BUNDLE_ROOT>/scripts/validate_artifacts.py --project <project> --experiment <EXP>`。
6. 实验阶段的最低必要诊断图由领域 runner 生成；论文级选图、重构、版面 QA 和图注交 `$qimen-figure`，不为适配图形修改结果。

各题型的运行命令与特有规则（预测、优化、综合评价、统计）：[references/domain-runs.md](domain-runs.md)。
用 MATLAB 实现时：[references/matlab-note.md](matlab-note.md)。按其中的入口复制对应示例目录后单独运行。示例在合成数据上的输出不是当前项目的结果清单。

## 实验契约

- 遵循 `<BUNDLE_ROOT>/schemas/experiment.schema.json` 与 `<BUNDLE_ROOT>/schemas/artifact-index.schema.json`，记录实验、问题、任务、
  代码/数据/配置版本、基线、求解器、状态、目标/指标、界/gap、验证、警告、产物、共享快照和论文选择。写入当前 Schema 版本，
  旧实验走显式兼容，未知未来版本立即失败。不手工维护另一套论文数字。
- 新运行遵循 `<BUNDLE_ROOT>/docs/workflow-contracts.md` 与 `<BUNDLE_ROOT>/docs/artifact-index-v2.md`：保存版本化工作流上下文，终态冻结警告快照；
  成功状态、结果清单和论文写完后，为实际引用的共享文件创建 `experiments/runs/<EXP>/snapshots/` 不可变快照，再写并验证 Artifact Index v2。
  快照失败不得登记成功，不复制整个工作区，不覆盖已有快照；v1 历史实验只读兼容。
- 命令行退出码：1=预期领域失败、2=配置、3=数据审计、4=验证门禁、5=内部错误；用户输出保持简洁，内部错误详情写本地日志。

## 训练用真实赛题

- 作者已确认 H1/H2、H3 未确认时只做基线闭环，不把基线选择升级为 H3 主模型选择。
- 作者已确认 H3、H4–H6 仍空时做主模型纵向闭环，只更新 Technical 证据稿；依赖 H4 的正式解释等待有效确认。
  已授权 Fast Draft 的独立候选准备与预览继续，保持 provisional 限制。

## 历年题与能力标记

实现前可检索历史题的任务、基线、验证和能力缺口；只有本项目现有模块、Schema、CLI、测试、结果证据与失败路径同时成立时才标记 `fully_supported`。
题库命中不授权复用他人代码或结果；不支持的图像、信号、空间、反演等能力保留 `unsupported`/升级路径。

## 何时停下问作者

需要改变作者已选模型、放宽约束、改用未授权的求解器或付费/联网资源、删除历史实验时。普通报错修复与重跑在授权内继续。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-experiment」交接证据。
