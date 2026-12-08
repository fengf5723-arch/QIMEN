# Advanced · 按需理解专业概念

从[新手入口](../beginner/00_START_HERE.md)跑过例子后，再读这里。

- **Handoff：建模交接单。** 中文“状态、我能控制什么、如何变化、限制、目标、数据”分别对应正式输入中的 state、action、update、constraints、objective、data_binding。它还要求原始模型、来源、文件校验值和执行连接。[高级 YAML 教学模板](../../templates/modeling_handoff_advanced.yaml)是本库存 Demo 的已填版本；先运行准备命令生成所需数据和代码，模板中的相对路径才有意义。它不是自己的题的现成模型。
- **Provenance：内容从哪里来。** 原话、用户与 ChatGPT 的形式化、AI 补充需要区分，不会因为写进文件就自动证明原创。
- **Trust：结论是否有足够证据。** 工具成功或生成 PDF，不能使没有证据的结论通过。
- **Ablation：移除一个改动再比较。** 本例移除按需调整后回到固定目标。
- **Robustness：换条件是否还成立。** 本 Demo 未做需求扰动，不宣称稳健性通过。
- **Nature：可选的文献与表达辅助。** 外部材料同样要经过 QIMEN 的检查，不能自行宣布可信。

[保留的完整专业说明](PRODUCT_REFERENCE.md) · [Handoff 技术文档](../contracts/modeling-handoff.md) · [运行契约](../workflow-contracts.md) · [开发入口](../developer/README.md)

技术文档保留历史实验路径与未证明能力的描述；本轮不启用自主 seed-to-model，也不重新设计模型。具体版本与不适用范围以正式接口和当前已验证路径为准。

[输出目录、原始字段与错误代码](OUTPUT_INTERNALS.md)
