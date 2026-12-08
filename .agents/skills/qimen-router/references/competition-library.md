# 竞赛历史库（数学建模竞赛库）的使用规则

竞赛库是 QIMEN 之外单独维护的只读数据：赛题 `problems.jsonl`、论文元数据 `papers.jsonl`、论文经验卡 `cases.jsonl`、
来源台账 `sources.jsonl`，数据契约见库内 `schema/README.md`。QIMEN 只读取，不修改库文件，也不修改库自带工具。

## 位置

按顺序解析：脚本参数 `--library` > 环境变量 `QIMEN_COMPETITION_LIBRARY` > 用户主目录下 `Downloads/数学建模竞赛库`
（Windows 上即 `%USERPROFILE%\Downloads\数学建模竞赛库`）。JSONL 文件可直接位于该目录或其 `lib/` 子目录。
找不到时脚本返回退出码 2 并说明原因；此时继续按当前题面工作，并在报告中写明库不可用。

## QIMEN 侧脚本

| 脚本 | 读取 | 用途 |
|---|---|---|
| `<BUNDLE_ROOT>/scripts/find_similar_problems.py` | 只读 `problems.jsonl` | 按五个结构字段（task_types、math_structures、objective_forms、constraints、decision_units）找相似历年题。选题和读题只用这个 |
| `<BUNDLE_ROOT>/scripts/show_experience_cards.py` | 结构字段，以及命中题的 `papers.jsonl` / `cases.jsonl` | 对照验证、敏感性、弱点和不适用条件。不输出论文的思路、模型或创新。只在模型设计完成或学生已写出尝试之后使用 |
| `<BUNDLE_ROOT>/.agents/skills/qimen-review/scripts/build_pitfalls_checklist.py` | `cases.jsonl`、`papers.jsonl` | 维护内置审稿清单。审阅只读已提交的 `<BUNDLE_ROOT>/.agents/skills/qimen-review/references/winning-paper-pitfalls.md`。另生成工作副本时写到 `<OUTPUT_ROOT>/winning-paper-pitfalls.md`，不覆盖安装目录 |

受控词表见库内 `schema/README.md`；传入库中不存在的词时脚本会给出警告。

## 各 Skill 可读什么

| Skill | 可读 | 不可读 / 限制 |
|---|---|---|
| qimen-selection | 只用 `<BUNDLE_ROOT>/scripts/find_similar_problems.py` 的结构相似结果，判断题型熟悉度与完成风险 | 不读 `cases.jsonl`、`papers.jsonl`、论文正文、讲评或奖项；不因“相似题做过”加分。经验卡对照 `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md` 不属于选题材料 |
| qimen-analysis | 完成本题初步拆题后，用 `<BUNDLE_ROOT>/scripts/find_similar_problems.py` 查相似结构，补充约束、依赖和基线；新题的文献启发按立模入口继续 | 题库命令只查结构；另行阅读相关研究须核对原文与迁移条件。历史标签、论文结果与经验卡不覆盖本题事实 |
| qimen-modeling | 相似结构用 `<BUNDLE_ROOT>/scripts/find_similar_problems.py`。确定机理积分、事件回放、选址或调度的基线、假设和验证时读 `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md`。模型设计完成后才运行 `<BUNDLE_ROOT>/scripts/show_experience_cards.py`，只对照验证与敏感性 | 经验卡和该对照都不是本题证据；该脚本不输出模型做法。文献启发可另用实际检索工具读取原论文，遵守立模入口的来源与迁移要求 |
| qimen-review | 审稿清单 `<BUNDLE_ROOT>/.agents/skills/qimen-review/references/winning-paper-pitfalls.md`。机理积分、事件回放、选址或调度再读 `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md` | 清单和对照示例只说明错误形态，不作为本题事实或引用；审阅时不重新生成清单 |
| qimen-coach | 学生写出自己的拆题/基线/验证之后，才运行 `<BUNDLE_ROOT>/scripts/show_experience_cards.py`，并可读 `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md` | 学生尝试之前不运行该脚本，不展示经验卡、该对照或论文要点 |
| qimen-argument、qimen-trust | 不需要 | 经验卡、论文和 `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md` 不得进入 Claim Ledger 或正文作为证据 |

## 通用规则

- `record_basis=derived` 的赛题结构是整理者推断，引用时写明“结构标注为整理者推断”。
- 经验卡的 `claim_boundary` 区分原论文内容与整理者推断；转述时保留这一区分，推断不写成原文事实。
- `papers.jsonl` 的 `award=official_paper_set` 表示官方论文集收录，不是某个奖项等级。
- 频率与相似度只说明历史结构，不代表当前能力、模型效果或获奖可能。
- `<BUNDLE_ROOT>/scripts/search_cumcm_history.py` 查的是包内 CUMCM 索引里的单题结构与证据图，和外部竞赛库不是同一份数据。两处说法冲突时以当前题面为准。
