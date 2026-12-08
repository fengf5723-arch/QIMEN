# 评测

这些案例是合成的行为契约，不对应真实竞赛题，也不提供预设竞赛答案。`scripts/run_evals.py` 检查案例结构、期望行为标签和 0–3 评分锚点；预测、优化、综合评价和统计闭环另由 `unittest` 与持久化合成烟雾验证可执行性。结构检查不会调用模型，也不声称自动判断数学质量。

每个案例包含 Prompt、Fixtures、Expected behaviors 和 Failure signals。通用任务按 `rubrics/core-rubric.yaml` 评分；预测、优化、综合评价和统计纵向闭环分别使用对应 rubric，统计量表包含 21 个维度。人工或后续语义评测器应保留被测 Skill 的原始输出并提供证据，不向被测代理泄露评分结论或预期修复。

运行：

```bash
python scripts/run_evals.py
```

生成确定性预测夹具：

```bash
python scripts/generate_prediction_fixture.py
```

生成统计合成夹具：

```bash
python scripts/generate_statistics_fixtures.py
```

全部统计夹具必须标记“基于合成测试数据的工程验证结果”。结构评测只验证案例和量表合同；系数、检验、诊断、失败门控和五条烟雾仍须通过真实本地运行验证。

后续可在不改变案例标签的前提下增加外部语义运行器，保存响应、评分和版本；本项目不联网、不上传真实赛题，也不把结构检查冒充语义质量评分。
