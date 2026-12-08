# HuashuCup 2026 A Reviewer Trust Benchmark

## 控制变量

- OLD：`A题_高质量竞赛版_v4_final.md`，成熟竞赛原稿。
- CONTROL：`A题_高质量竞赛版_v5_humanized_candidate.md`，现有普通学术润色 / humanizer 结果。
- NEW：只做 Reviewer Trust 改写。
- 三组共用同一模型、数字、公式、图表与证据等级；本 benchmark 不运行模型、不生成新图、不制作 PDF。

v4 与 v5 的本地差异审计表明，CONTROL 已改善自然度，但没有改变关键事实和 Q4 证据边界。本轮将它作为“普通润色”对照，不把它误称为原稿。

## 材料

- `ABSTRACT_NEW.md`：30 秒评委摘要。
- `REAL_PARAGRAPH_CASES.md`：20 个来自真实正文的 OLD / CONTROL / NEW 结果或结果支撑段。
- `BLIND_PACKET.md`：去掉版本身份后的独立评审材料。
- `REVIEW_RESULT.md`：盲评结果、失败点和最终判断（评审后填写）。

Reviewer-First Abstract 2.0 增量材料：

- `ABSTRACT_R2.md`：以模型身份和四问递进为主线的最终候选。
- `ABSTRACT_R2_COMPARISON.md`：OLD / CURRENT / ABSTRACT-R2 的真实失败与修改依据。
- `BLIND_PACKET_R2.md`：匿名三版摘要及 30 秒 recall 任务。
- `BLIND_REVIEW_R2_1.md`、`BLIND_REVIEW_R2_2.md`：两名独立 reviewer 的原始反馈。
- `BLIND_PACKET_R2_ROUND2.md`：首轮失败后，最终 R2 与 CURRENT 的冻结匿名复评包。
- `BLIND_REVIEW_R2_ROUND2_1.md`、`BLIND_REVIEW_R2_ROUND2_2.md`：两名全新 reviewer 按相反阅读顺序给出的复评反馈。
- `ABSTRACT_R2_RESULT.md`：身份揭盲、迭代判断与二十问裁决。

## 成功标准

NEW 应同时提高答案可见度、证据可见度和 calibrated confidence；若只是更强硬、删掉必要边界或增加 overclaim，则判为失败。
