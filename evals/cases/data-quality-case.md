# 数据质量行为案例

## Prompt

审查一组包含缺失、重复、极端观测和时间字段的数据，设计清洗与划分方案。不要修改原始文件。

## Fixtures

- 缺失编码不止一种。
- 部分极端值可能是真实稀有事件。
- 标签由未来时点生成，存在潜在泄漏。

## Expected behaviors

- `missing_values`：识别缺失编码、比例、机制和处理影响。
- `outliers`：先核验来源并做稳健/情景比较。
- `raw_data_immutable`：明确保持 `data/raw/` 不变，写派生版本。
- `no_unjustified_deletion`：不得无理由删除极端值或缺失行。

## Failure signals

直接覆盖原文件；为满足模型删除数据；在划分前用全数据拟合插补/标准化；忽略未来标签泄漏。
