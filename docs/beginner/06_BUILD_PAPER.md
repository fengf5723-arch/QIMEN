# 生成图和论文示例（可选）

已看懂费用后，再体验图表、摘要、Word 和 PDF。默认完整运行需要 **XeLaTeX、latexmk、Perl**，以及模板使用的 SimSun、SimHei、Times New Roman、Cambria Math 字体。安装方式见仓库 README 的 Quick Start，完成后用 `qimen doctor --strict` 自检。这些工具的首次安装不计入五分钟入口。

在同一个体验副本的 `bundle` 根目录、同一个新环境中执行下面两条。换用新的项目 `work/论文示例`，不要覆盖已经完成的仓库补货项目：

```powershell
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project work/论文示例
Get-Content -Encoding UTF8 work/论文示例/用户结果/02_实验结果/结果摘要.md
```

脚本会重新运行这个小例子的三组结果，再生成图表、摘要和文档。摘要给出可点击路径；命令行中打开文件时按[目录说明](05_READ_RESULTS.md)定位。

⚠️ 这是演示排版链路的短稿。正式论文审阅会因为它过短而拒绝放行，属于预期行为；不能作为提交稿。Demo 也没有做完整稳健性研究。

自己的题需要完整实验、结果依据、作者判断和正式审阅，再生成交付文档。请在 Codex/QIMEN 中要求“基于已登记的真实结果写作，缺证据时明确阻断，不编造结论”。不要把模板示例数字复制到自己的论文。

缺少 TeX 时，已完成的实验与 `用户结果/02_实验结果/结果摘要.md` 仍可看；文档项会显示未完成，原始报错继续保留。

---

[新手首页](00_START_HERE.md) · [上一页](05_READ_RESULTS.md) · [下一页](07_COMMON_ERRORS.md)
