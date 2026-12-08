# 竞赛组别合同

- 统一枚举：`undergraduate`、`vocational_college`、`historical_mixed`、`unknown`。
- 1992–1998：官方历史说明 1999 年起才分本科/专科，因此早期 A/B 标为
  `historical_mixed`，不得反向推断为本科组。
- 1999–2018：A/B 为本科组，C/D 为专科组。
- 2019–2025：A/B/C 为本科组，D/E 为专科或高职高专组。
- 正式本科选题只接收 `undergraduate`；证据不足一律 `unknown` 并失败关闭。

证据必须随元数据保存在 `competition_group_evidence`，至少包含规则编号、来源类型、
原文摘要和分类依据。
