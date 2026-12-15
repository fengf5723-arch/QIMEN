---
name: qimen-trust
description: "在数字、公式、引文与结论强度零漂移的前提下精修摘要与正文，执行五重硬锁去 AI 味润色。主触发：润色摘要、降AI味、去模板腔、优化结论表达。"
---

# 奇门·显证（表达精修与零漂移去 AI 味）

## 1. 做什么与铁律边界

- 优化已有摘要、结果分析、结论与政策备忘录的信息顺序和可读性，让评委一眼看清逐问定量答案、同口径基线优势与适用条件；保留原稿并在新文件或候选段落上交付修改。
- **严禁越界**：不补造原文没有的实验原因或作者观点，不拔高结论强度（相关不改因果、可行不改最优、样本规律不改普适定理），不改动任何实验数值、单位、公式与引用。

## 2. 两步式防改反去 AI 味流程（详见 `<BUNDLE_ROOT>/references/writing-and-deai.md`）

对 `.tex`、`.md` 或 `.docx`（自动跳过 Word 隐藏/删除修订并覆盖长文本表格单元）执行确定性外科润色：

```bash
# 1) 扫描模板套话、公文骨架、翻译腔、密集分号链与单调句长（burstiness_cv），生成含 LOCKED 锁区的工单
qimen paper deai <原稿> --profile competition|thesis --emit-brief outputs/deai-brief.md --language auto

# 2) 按工单定向重写后，对照未动原稿做五重硬锁严格核验（任一漂移即非零阻断）
qimen paper deai <改写稿> --profile competition|thesis --verify-against <原稿> --output outputs/deai-report.json --strict
```

## 3. 五重硬锁验收标准

- 必须 100% 通过 `numbers`（数值、单位、模型-指标绑定与增减极性）、`formulas`（行内/独立公式）、`citations`（编号引文与 `Author (2024)` / `作者 (2012)` 著者-出版年引文）、`crossrefs`（图表公式交叉引用）和 `claims`（断言模态强度）校验，并辅以 `qimen paper lint <改写稿>` 复核。
- 诚实声明：`qimen paper deai` 仅提供确定性学术文风与可读性诊断，绝不编造外部商业 AIGC 检测百分比。
