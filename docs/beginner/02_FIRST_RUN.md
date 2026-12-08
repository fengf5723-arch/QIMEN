# 第一次运行：七条命令，先看费用

## 准备好什么？

需要 Python 3.10 及以上、PowerShell 和联网安装 Python 包的条件。选择新的可写体验副本，进入其中 `bundle`；源码用户进入含 `pyproject.toml` 的根目录。不要使用已冻结的只读目录，也不要复用旧 `.venv` 或已有项目目录。遇到目录已存在时换新目录，保留旧结果。

先不装 TeX。本页只跑结果；图表和文档在后面的可选步骤生成。

## 先看模型

四天需求是 2、3、1、4 件；每天在补货前就知道当天需求，初始库存为零，每次最多补 4 件。

简单对照：每天把库存补到 4 件。改进方案：只补当天还缺的数量。移除“按需调整”后再跑一次，用来检查这个改变的作用。

## 复制执行

第一条指定源码外的新项目绝对路径；第二、三条安装到新环境；第四、五条准备并检查模型；第六条执行三组对比；第七条打开摘要。无需分别手动运行三组，脚本按这个顺序处理。

```powershell
$demoProject='<源码外的新项目目录>'
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e '.[modeling]'
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project $demoProject --prepare-only
.\.venv\Scripts\qimen.exe solve --profile innovation_structure --project $demoProject --modeling-handoff (Join-Path $demoProject 'handoff.yaml') --handoff-validate-only
.\.venv\Scripts\python.exe examples/sequential_inventory/run_demo.py --project $demoProject --results-only
Get-Content -Encoding UTF8 (Join-Path $demoProject '用户结果/02_实验结果/结果摘要.md')
```

## 应该看到什么？

摘要里应有费用 22、10、22，并说明没有做需求扰动检验、没有生成论文。数字完全来自本次运行；命令报错时先看[错误说明](07_COMMON_ERRORS.md)，不要把报错后的部分文件当成功结果。

“5 分钟开始”是入口设计目标；安装耗时由机器和网络决定，不能保证第一次装软件就能在五分钟内完成。

运行成功后看[读懂结果](05_READ_RESULTS.md)；需要文档再看[生成论文示例](06_BUILD_PAPER.md)。

---

[新手首页](00_START_HERE.md) · [上一页](01_WHAT_IS_QIMEN.md) · [下一页](03_PREPARE_YOUR_MODEL.md)
