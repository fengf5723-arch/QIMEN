# 统计推断合成测试夹具

> 基于合成测试数据的工程验证结果。

这些小型确定性数据只用于验证统计工作流、诊断、失败门控和结果溯源，
不得作为真实竞赛数据、真实模型能力或因果效应的证据。

| 夹具 | 行数 | 用途 |
| --- | ---: | --- |
| A | 220 | Known-coefficient linear regression with mild heteroscedasticity |
| B | 180 | Strong predictor collinearity for VIF and Ridge checks |
| C | 360 | Binary outcome from a known logistic probability mechanism |
| D | 180 | Three-group comparison with unequal variances |
| E | 120 | Paired before-and-after observations |
| F | 180 | Multiple-test family containing real and null effects |
| G | 180 | Strong heteroscedasticity and a declared influential observation |
| H | 120 | Invalid logistic sample with deterministic complete separation |

固定随机种子：`20260726`。H 为故意构造的完全分离失败样本。
