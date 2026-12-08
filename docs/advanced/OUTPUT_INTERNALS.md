# 输出文件与错误代码：技术详情

以下保留内部文件名和字段，面向追查记录的读者。

# 运行后先看哪里？

先读 `work/first-demo/summary.md`，不必先打开大段 JSON。

```text
work/first-demo/
├─ summary.md                 ← 中文摘要，先看这里
├─ results.json               ← 三组真实运行的机器记录
├─ demand.json                ← 四天自建需求
├─ handoff.json / handoff.yaml ← 两种格式的交接文件
├─ inventory-runtime.py       ← 本次绑定的示例代码
└─ modeling-handoff/
   ├─ fixed-target/           ← 简单对照
   ├─ demand-following/       ← 按需补货
   └─ no-adaptation/          ← 移除改动后的对比
```

三个运行目录各有 `RESULT.json`、`HANDOFF.json` 和逐步记录 `trace.jsonl`。它们不是要你先学习的概念，而是需要追查数字时保留的凭据。

## 22、10、22 怎么看？

四天合计：简单对照 22，按需补货 10，少花 12 个费用单位。把按需调整移除后是 22，说明这个改动影响了本例结果。但这里只用了这四天、且当天需求事先已知；没有证明未来、别的需求或未知需求也同样好。

## 中文状态如何理解？

✅ 表示这一项在本次完成；⚠️ 表示限制或未执行；❌ 表示阻断。比如“数据连接完成”需要实际读取数据；“稳健性未执行”不能读成“稳健性没问题”。“论文示例生成”也不等于正式审阅通过。

摘要的“查看技术详情”保留原始机器记录链接。`MODEL_EXECUTABLE` 对应能否实际运行，`DATA_CONSUMED_BY_MODEL` 对应是否使用了数据；`HANDOFF_VALIDATION` 对应交接检查。证据可信度与稳健性需要单独检查，不能从这几个字段推断。

## 生成文档后

在[文档步骤](../beginner/06_BUILD_PAPER.md)使用的新项目 `work/first-paper` 中，还会出现：

```text
artifacts/
├─ abstract.md               ← 摘要示例
├─ abstract-fact-sheet.json  ← 摘要依据的事实
├─ figures/inventory-cost.png
├─ paper/candidate.md
├─ paper/final.docx          ← Word 短示例
├─ paper/main.pdf            ← PDF 短示例
├─ paper/typesetter-report.json
├─ reviews/review.json       ← 为什么短稿不能作为正式论文
├─ ARTIFACT_SMOKE.json       ← 文档生成检查记录
└─ supporting.zip
```

没有单独的 `outputs/paper.pdf` 或 `summary.json`；请按上述真实路径查看。


# 常见错误与 FAQ

先看 `summary.md`；如果它还没生成，保留终端最后的报错。下面是阅读帮助，不会改变或掩盖原始机器字段。

## 模型还不完整

看到 `HANDOFF_READY=false`、`HANDOFF_VALIDATION=FAIL`，先看后面的具体缺项。若缺少 `update` 或变化说明，就是还没说明“当前状态如何变成下一状态”。请和 ChatGPT 补清 `x(t+1)=…`、输入和单位，不能只写“更新状态”。`SCHEMA` 表示正式文件字段不符合要求，不等于数学思路必然错误。

## 数据没有连上

`BINDING_FILE_MISSING`：找不到交接文件指向的数据或实现文件。检查项目目录和相对路径。

`BINDING_HASH_MISMATCH`：绑定后文件内容改过。保留旧文件和旧记录，确认改动合理后重新生成交接，不要随便改校验值凑通过。

自己的表格也可能缺少变量对应的数据列；告诉 Codex 哪个变量、哪个文件、哪一列、单位是什么。不要默认“数据连接失败”总是列名问题。

## 模型不能真正计算

`MODEL_EXECUTABLE=false`：读取运行记录的 `error`。`SEQUENTIAL_RUNTIME_BINDING_REQUIRED` 意味着这个多步模型还没有连接可执行实现。让 Codex 按原模型完成或修复代码连接；单纯补一句模型描述不会变成算法。

## 没有公平的对照

如果报告说缺少 baseline，就是还没有约定一个公平、简单的方法。先说明它与方案使用哪些共同数据、预算和评价指标，再运行。不要拿别的数据或不同条件的旧结果代替。

## 结果或论文不被放行

可信度检查失败意味着部分结论还缺证据；删除夸大结论或补充必要验证，不能把状态手动改成通过。

`PAPER_TOO_SHORT` 在本仓库的小 Demo 中是预期的正式审阅拒绝；它不阻止查看已生成的短稿，也不意味着你的正式论文可以省略内容。

## 环境和重复运行

- 找不到 `python`：先安装 Python 3.13，并在新 PowerShell 窗口确认命令可用。
- 找不到 `.venv` 中的程序：检查是否位于含 `pyproject.toml` 的目录，并先执行安装两步。
- `ModuleNotFoundError`：使用 Quick Start 中同一个 `.venv` 的 Python，确认依赖安装成功，不要混用系统 Python。
- `PDF rendering failed` 或缺少 XeLaTeX：先按只跑结果的入口体验，再配置文档工具。可查看 `artifacts/paper/typesetter-report.json`；失败较早时该文件可能尚未生成。
- `FileExistsError` 或 `Existing runtime differs`：旧项目已经有结果，或者代码版本不同。换新的项目目录，不删除、重写旧记录。
- 只读/拒绝访问：不要在正式冻结目录安装；使用新的可写体验副本。

## 我不会填表，是不是要先学 YAML？

不用。复制[中文表单与提示词](../beginner/03_PREPARE_YOUR_MODEL.md)给 ChatGPT。正式文件整理可以由 Codex 协助，原创想法和不确定性必须保留。

## 费用更低就说明方案更好吗？

只说明本次数据与条件下的费用更低。需看其他条件和失败案例，本 Demo 不提供一般性证明。
