# 历年赛题索引入口

1992—2025 的完整结构化结果位于 `knowledge/cumcm-history/`。本 reference 只负责渐进检索，不复制题面正文。

```powershell
python scripts/search_cumcm_history.py --year 2023
python scripts/search_cumcm_history.py --tag optimization
python scripts/search_cumcm_history.py --query "时间序列 预测 优化"
python scripts/search_cumcm_history.py --support partially_supported
```

先查 `index/problems.jsonl` 和 `index/questions.jsonl`，再按 `evidence_paths` 读取单题目录。检索结果只说明历史题面出现过某任务；不得据此声称模型已运行、当前 Skill fully supported 或能复现最终数值答案。
