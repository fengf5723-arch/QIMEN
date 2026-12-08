# 精修细则

用户明说“精修/正式交付”时才启用下列完整流程。以下保留迁移前正文；
其中的技术路径与接口仅在执行相应工具时查阅，不要求普通比赛任务逐项办理。
无论使用哪一档，逐问答案、基线、结果一致性、不夸大及数据/实验硬规则都适用。
已有工具的实际校验不跳过；正文中的 Skill 根仍指本 Skill 目录，共享路径仍以安装包根为起点。

---

# 奇门·验章 | QIMEN Review

**目标**：在提交前找出会让评委扣分或让结论不成立的问题，每条都能定位、有证据、可复验。

**输入**：论文（`<PROJECT_ROOT>`）、结果清单与源实验、问题图与假设、`warnings-snapshot.json`；
`<BUNDLE_ROOT>/references/paper/paper-writing.md`；严格评审另读 `<BUNDLE_ROOT>/references/paper/review-framework.md` 与合规文件。

**输出**：findings 列表，按致命 / 主要 / 次要分级，每条含位置、证据、修复建议和复验方法；另列加分点与复验优先级。

**成功标准**：数字与清单一致，图表有源实验，最优性措辞匹配状态和 gap，限制具体。局部自动片段不能单独推进到 `PAPER_DRAFTED`；
存在未验证关键结果时不宣称 `SUBMISSION_READY`。

## 权限（CROSS_MODEL_SAFE）

只输出检查结果，不撰写、替换或采用正式科学内容（`external-write-scope`，见 `<BUNDLE_ROOT>/references/policies/qimen-policies.yaml`）。
写作请求和发现的问题交回 `$qimen-argument`；需要新增、重构或替换正式图交 `$qimen-figure`（先冻结审稿问题、证据角色和源哈希，不按图数补图）。下列清单是检查依据，不授予作者权。
已验证且输入哈希未变的同一批证据可复用检查记录；证据变化或出现新失败时重验。
约定：路径根见 `<BUNDLE_ROOT>/docs/contracts/resource-contract.md`；用户最新明确指令优先于本 Skill 的做法建议。

## 做法

1. 先运行 `python <BUNDLE_ROOT>/scripts/validate_results.py --project <project>` 与
   `python <BUNDLE_ROOT>/scripts/validate_artifacts.py --project <project> --experiment <EXP>`；读取清单与实验前校验 Schema 版本。
   Artifact Index v2 的审计优先读源实验 `snapshots/` 内的清单、状态、固定论文和评审快照；v1 按 legacy 规则只读。
   未知未来版本、快照哈希不一致、路径逃逸或清单快照的 `source_experiment` 不一致时停止并报告；不同 `result_type` 不得覆盖同一问题编号的既有结果。
2. 把每个关键数字、图、表、参数和结论关联到问题编号与成功实验；缺证据时报错或保留明确占位。
3. 检查符号、单位、公式、图表、数据、代码、实验和清单的一致性。“已实施”的关键策略主张要绑定代码路径、实验 trace、结果字段和事件数；
   事件为零时判失败或降级为“可扩展为”。
4. 按论文所含题型逐项核对：[references/domain-checks.md](domain-checks.md)（预测、优化、综合评价、统计）。
5. 用 [references/winning-paper-pitfalls.md](winning-paper-pitfalls.md) 逐类自查。它是已提交的内置清单，列出已发表论文里常见的错误类型与计数；审阅时只读，不要重新生成，也不要写回本 Skill 或安装目录。
   清单示例只说明错误形态，不是本题事实。论文含机理积分、确定性事件回放、选址或调度时，再对照
   `<BUNDLE_ROOT>/.agents/skills/qimen-modeling/references/experience-card-checks.md`。这些示例同样只说明错误形态。
6. 严格评审：先查答题、真实性、约束和结果溯源，再查验证、表达和格式。核对匿名、页数、代码入口、相对路径、AI 记录和当年官方规则；
   未知规则写“待核对”。美赛另核对 25 页总限、每页控制号与页码、AI 使用报告位置
   （`<BUNDLE_ROOT>/.agents/skills/qimen-router/references/mcm-icm-english-path.md`）。

补作者思考、创新证据、三层稿、Nature 交接或国一内部审查交 `$qimen-argument`；答辩材料和评分卡按需生成，不作默认完成条件；
本 Skill 不代替 H1–H6 门禁。

## 历年题

可用 `<BUNDLE_ROOT>/references/history/`、单题风险/验证记录和当前实验清单核对常见结构、验证遗漏和模型滥用风险。
不从历史结构化摘要生成未登记的数字、引用、结论或规则，也不把历史题的模型描述当作本题已验证结果。

## 何时停下问作者

发现需要改变结论方向、删掉某问结果或重跑实验才能修复的问题时：给出 finding 和可选修复方案，由作者决定。

Fast Draft：仅用户明确启用时，按 `<BUNDLE_ROOT>/references/paper/fast-draft.md`「各 Skill 职责 · qimen-review」审阅。
