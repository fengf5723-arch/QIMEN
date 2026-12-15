# 开始这里

你和 AI 负责定好建模思路，奇门帮你把结果核对、图表检查和论文封卷做扎实。参赛只有一主一辅两条路：

- **默认主路（通吃所有赛题）**：自由写 Python 或 MATLAB 脚本算出表格和图，再跑 5 步命令把关：`qimen doctor`（查环境）→ `qimen manifest collect --verify`（锁死表图 SHA-256 指纹）→ `qimen figure audit`（查 300 DPI、黑白灰度与零中文残留）→ `qimen paper deai` 与 `qimen paper qa`（去 AI 味防改反与三段式 PDF 质检）→ `qimen delivery pack` 与 `qimen report`（官方命名打包与体检驾驶舱）。
- **标准题型加速（按需选用）**：遇到标准时序预测、规划求解、综合评价或统计检验，可直接跑 `qimen prediction run`、`qimen optimization run`、`qimen evaluation run`、`qimen statistics run` 自动获得同口径简单对照与防泄漏切分；毕业论文独立走 `thesis` 命令。

## 三步先体验示例

1. **先体验**：打开[第一次运行](02_FIRST_RUN.md)，复制七条命令。不需要准备自己的数据，也不需要 TeX。
2. **看懂结果**：先读生成的 `用户结果/02_实验结果/结果摘要.md`，再看[结果说明](05_READ_RESULTS.md)。
3. **换自己的题**：直接用上面的默认五步接入你的求解代码，或复制[中文交接单](../../templates/建模交接单.md)和 ChatGPT 一起填写（不会填可用[这段提示词](03_PREPARE_YOUR_MODEL.md)）。

[QIMEN 是什么](01_WHAT_IS_QIMEN.md) · [完整流程](../CHATGPT_WITH_QIMEN.md) · [常见错误](07_COMMON_ERRORS.md) · [返回首页](../../README.md)

---

[新手首页](00_START_HERE.md) · [下一页](01_WHAT_IS_QIMEN.md)
