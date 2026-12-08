# {{question_id}} 预测结果片段模板

## 方法

采用 {{selected_model}}，以 {{source_experiment}} 为可追溯实验来源。

## 回测结果

RMSE={{metrics.rmse}}，MAE={{metrics.mae}}，sMAPE={{metrics.smape}}。

## 未来预测

预测步数为 {{forecast_horizon}}，未来预测表位于 {{future_predictions_file}}。

## 验证与限制

验证证据：{{validation}}。限制：{{limitations}}。

> 渲染器遇到缺失占位符必须报错；不得猜测或静默留空。
