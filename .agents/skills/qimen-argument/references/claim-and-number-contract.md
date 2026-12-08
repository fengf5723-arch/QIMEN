# Claim and number contract

Every paper claim has a type, strength, source experiment/table/figure/data, optional author entry
and citations, verification status, and allowed/forbidden wording. `author_judgment` remains visibly
an author interpretation. Final `unsupported` and `rejected` counts are zero.

Every displayed number maps to a claim and records source value, display value, and rounding rule.
The number lint covers samples, errors, ranks, parameters, weights, objectives, p values, intervals,
percentages, experiment IDs, and figure-related numbers. Final `UNTRACED_NUMBER` is zero.

## 入稿前的证据检查

只检查本次拟采用的结果，沿用项目 `outputs/results-manifest.json`、源实验与已有检查记录：

- 题目对应：结果能回答指定小问，模型、约束、单位、场景、比较方向与题面及已选方案一致；提升比例能定位基线和分母。
- 运行对应：有实际运行编号、命令、退出状态、输入、代码、配置、种子及产物；核对现有版本或哈希记录。输入、代码或配置已变化时，旧验证不得直接复用，由实验入口重跑受影响部分。
- 结果可用：拟引用的计算指标非空且有限，图表文件能读取，内容来自对应运行；控制台截图、占位图和空表不能充当正式证据。
- 验证对应：简单基线与主结果同口径，必要独立复核已完成，严重未解决警告已处理；只有真实完成的验证才支持相应结论强度。
- 表述对应：正文、摘要、图注与表格共用登记结果，显示值沿用已记录舍入规则；结论保留实验范围与适用条件，诊断输出不提升为正式答案。

未通过时只保留方法与明确待补项，阻止相关数字、图表及结论采用；其他有证据的已授权写作继续。把通过项、缺项及证据位置记在现有项目记录或本次回复中，不增加新的状态文件或检查脚本。

借鉴 [MathModel-Skill 的证据审查](https://github.com/yushui2022/MathModel-Skill/blob/standard/packages/codex/.agents/skills/quality-assurance-auditor/SKILL.md) 中的运行新鲜度、有限指标和可读取图表检查，保留 QIMEN 原有结果契约。
