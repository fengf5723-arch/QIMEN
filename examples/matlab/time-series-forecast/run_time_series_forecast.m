%RUN_TIME_SERIES_FORECAST 按时间顺序留出，比较末值、漂移和声明的 ARIMA。
%
% 在本目录运行：
%   run_time_series_forecast
%
% 训练只用留出点之前的观测。季节周期没有输入，脚本不估计季节。

example_dir = fileparts(mfilename("fullpath"));
out_dir = fullfile(example_dir, "output");
[time, y, holdout_n, order] = read_series_inputs(example_dir);

n = numel(y);
train_n = n - holdout_n;
y_train = y(1:train_n);
time_train = time(1:train_n);
y_hold = y(train_n + 1:end);
time_hold = time(train_n + 1:end);
horizon = (1:holdout_n).';

last_pred = repmat(y_train(end), holdout_n, 1);
drift_step = (y_train(end) - y_train(1)) / (train_n - 1);
drift_pred = y_train(end) + horizon * drift_step;

[arima_pred, arima_se, arima_note, arima_fit] = fit_arima_candidate( ...
    y_train, holdout_n, order);

if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_forecast_table(out_dir, time_hold, y_hold, last_pred, drift_pred, ...
    arima_pred, arima_se);
metrics = write_metrics(out_dir, y_hold, last_pred, drift_pred, arima_pred, arima_fit);
save_forecast_figure(fullfile(out_dir, "forecast"), time, y, time_train(end), ...
    time_hold, last_pred, drift_pred, arima_pred, arima_fit, order);

summary = build_summary(time, train_n, holdout_n, drift_step, order, ...
    arima_note, arima_fit, metrics);
write_text(fullfile(out_dir, "run_summary.txt"), summary);
disp(summary);

function [time, y, holdout_n, order] = read_series_inputs(example_dir)
in_dir = fullfile(example_dir, "inputs");
series = readtable(fullfile(in_dir, "series.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
split = readtable(fullfile(in_dir, "split.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
candidate = readtable(fullfile(in_dir, "arima_candidate.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");

need_series = ["time", "y"];
if ~all(ismember(need_series, string(series.Properties.VariableNames)))
    error("run_time_series_forecast:Input", "series.csv 需要列 time 和 y。");
end
if ~ismember("holdout_n", string(split.Properties.VariableNames))
    error("run_time_series_forecast:Input", "split.csv 需要列 holdout_n。");
end
if ~all(ismember(["p", "d", "q"], string(candidate.Properties.VariableNames)))
    error("run_time_series_forecast:Input", "arima_candidate.csv 需要列 p、d、q。");
end

time = series.time;
y = series.y;
[time, idx] = sort(time);
y = y(idx);
if any(~isfinite(time)) || any(~isfinite(y))
    error("run_time_series_forecast:Input", "time 和 y 必须是有限数值。");
end
if numel(time) < 4 || numel(unique(time)) ~= numel(time)
    error("run_time_series_forecast:Input", "time 必须互异，且至少 4 个点。");
end
step = diff(time);
if any(abs(step - step(1)) > 1e-9) || step(1) <= 0
    error("run_time_series_forecast:Input", ...
        "time 必须是固定正步长。本示例不把行号当成不等间隔时间。");
end

holdout_n = split.holdout_n(1);
if ~isscalar(holdout_n) || holdout_n ~= floor(holdout_n) || holdout_n < 1
    error("run_time_series_forecast:Input", "holdout_n 必须是正整数。");
end
if holdout_n >= numel(y) - 1
    error("run_time_series_forecast:Input", "holdout_n 必须给训练集留下至少两个点。");
end
order = [candidate.p(1), candidate.d(1), candidate.q(1)];
if any(order ~= floor(order)) || any(order < 0)
    error("run_time_series_forecast:Input", "p、d、q 必须是非负整数。");
end
end

function [pred, se, note, fitted] = fit_arima_candidate(y_train, horizon_n, order)
pred = nan(horizon_n, 1);
se = nan(horizon_n, 1);
fitted = false;
if exist("arima") == 0
    note = "未估计 ARIMA：当前 MATLAB 找不到 Econometrics Toolbox 的 arima。末值与漂移仍会输出。";
    return
end
p = order(1);
d = order(2);
q = order(3);
min_train = p + d + q + 15;
if numel(y_train) < min_train
    note = sprintf("未估计 ARIMA：训练点数 %d 少于 p+d+q+15 = %d。末值与漂移仍会输出。", ...
        numel(y_train), min_train);
    return
end
model = arima(p, d, q);
try
    [est, ~, ~] = estimate(model, y_train(:), 'Display', 'off');
    [yf, ymse] = forecast(est, horizon_n, 'Y0', y_train(:));
catch err
    note = "未估计 ARIMA：" + string(err.message) + " 末值与漂移仍会输出。";
    return
end
pred = yf(:);
se = sqrt(ymse(:));
fitted = true;
note = "已在训练段估计 ARIMA(" + p + "," + d + "," + q + ")。" + parameter_note(est);
end

function note = parameter_note(est)
note = sprintf(" Constant = %.6g，Variance = %.6g。", est.Constant, est.Variance);
if iscell(est.AR) && ~isempty(est.AR) && ~isempty(est.AR{1}) && all(isfinite(est.AR{1}(:)))
    note = note + " AR = " + string(mat2str(est.AR{1}, 6)) + "。";
end
if iscell(est.MA) && ~isempty(est.MA) && ~isempty(est.MA{1}) && all(isfinite(est.MA{1}(:)))
    note = note + " MA = " + string(mat2str(est.MA{1}, 6)) + "。";
end
note = note + " 阶数来自 arima_candidate.csv，不是按留出误差挑选的。";
end

function write_forecast_table(out_dir, time_hold, y_hold, last_pred, drift_pred, arima_pred, arima_se)
tbl = table(time_hold(:), y_hold(:), last_pred(:), drift_pred(:), arima_pred(:), arima_se(:), ...
    y_hold(:) - last_pred(:), y_hold(:) - drift_pred(:), y_hold(:) - arima_pred(:), ...
    'VariableNames', {'time', 'y', 'last_value', 'drift', 'arima', 'arima_se', ...
    'error_last_value', 'error_drift', 'error_arima'});
writetable(tbl, fullfile(out_dir, "forecast.csv"));
end

function metrics = write_metrics(out_dir, y_hold, last_pred, drift_pred, arima_pred, arima_fit)
method = ["last_value"; "drift"];
pred = [last_pred, drift_pred];
if arima_fit
    method = [method; "arima"];
    pred = [pred, arima_pred];
end
mae = zeros(numel(method), 1);
rmse = zeros(numel(method), 1);
for k = 1:numel(method)
    err = y_hold(:) - pred(:, k);
    mae(k) = mean(abs(err));
    rmse(k) = sqrt(mean(err .^ 2));
end
metrics = table(method, mae, rmse, repmat(numel(y_hold), numel(method), 1), ...
    'VariableNames', {'method', 'mae', 'rmse', 'holdout_n'});
writetable(metrics, fullfile(out_dir, "metrics.csv"));
end

function save_forecast_figure(out_base, time, y, split_time, time_hold, ...
    last_pred, drift_pred, arima_pred, arima_fit, order)
actual_color = [40, 103, 158] / 255;
last_color = [103, 115, 125] / 255;
drift_color = [216, 132, 47] / 255;
arima_color = [47, 125, 91] / 255;
fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 16, 9]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 10);
plot(time, y, "-", "Color", actual_color, "LineWidth", 1.2, "DisplayName", "观测");
hold on;
xline(split_time, "--", "Color", [0.35, 0.35, 0.35], "LineWidth", 0.9, ...
    "DisplayName", "训练段末端");
plot(time_hold, last_pred, "-o", "Color", last_color, "LineWidth", 1.1, ...
    "MarkerSize", 3.5, "DisplayName", "末值");
plot(time_hold, drift_pred, "-s", "Color", drift_color, "LineWidth", 1.1, ...
    "MarkerSize", 3.5, "DisplayName", "漂移");
if arima_fit
    plot(time_hold, arima_pred, "-d", "Color", arima_color, "LineWidth", 1.1, ...
        "MarkerSize", 3.5, "DisplayName", sprintf("ARIMA(%d,%d,%d)", order));
end
hold off;
box off;
grid on;
ax = gca;
ax.GridAlpha = 0.15;
xlabel("time", "Interpreter", "none");
ylabel("y", "Interpreter", "none");
title("时间留出上的预测", "Interpreter", "none");
legend("Location", "northwest", "Box", "off", "Interpreter", "none");
exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function summary = build_summary(time, train_n, holdout_n, drift_step, order, ...
    arima_note, arima_fit, metrics)
L = {};
L = push(L, "时间序列预测示例运行记录");
L = push(L, "数据性质：inputs/series.csv 是等间隔演示序列，不是监测数据。");
L = push(L, sprintf("全序列 %d 点，time 从 %.8g 到 %.8g，步长 %.8g。", ...
    numel(time), time(1), time(end), time(2) - time(1)));
L = push(L, sprintf("按时间顺序：前 %d 点训练，最后 %d 点留出。没有随机拆分。", ...
    train_n, holdout_n));
L = push(L, sprintf("训练段末端 time = %.8g。留出段从下一个时点开始。", time(train_n)));
L = push(L, "");
L = push(L, "末值：每个留出时点都预测为训练段最后一个观测。");
L = push(L, sprintf("漂移：每步斜率 = (训练末值 - 训练首值) / (训练点数 - 1) = %.6g。", drift_step));
L = push(L, "h 步预测 = 训练末值 + h * 每步斜率。h 从 1 计到留出长度。");
L = push(L, "输入中没有季节周期，因此没有季节朴素，也没有 SARIMA。");
L = push(L, "ARIMA 候选阶数 p,d,q = " + strjoin(string(order), ",") + "。");
L = push(L, arima_note);
if arima_fit
    L = push(L, "arima_se 是 forecast 返回的均方误差的平方根，用来做正态近似区间。它不是留出误差的经验区间。");
end
L = push(L, "");
L = push(L, "留出误差（只在预测完成之后用留出观测计算）：");
for k = 1:height(metrics)
    L = push(L, sprintf("  %s：MAE = %.4f，RMSE = %.4f，留出点数 = %d。", ...
        metrics.method(k), metrics.mae(k), metrics.rmse(k), metrics.holdout_n(k)));
end
[~, best] = min(metrics.rmse);
L = push(L, "在这一次切分上，RMSE 最小的是 " + metrics.method(best) + "。这只描述这一段留出，不是对未来所有时段的排序。");
L = push(L, "比较使用的是同一训练段和同一留出段。留出观测没有参与末值、斜率或 ARIMA 参数的计算。");
L = push(L, "");
L = push(L, "MATLAB：" + string(version));
L = push(L, "运行时间：" + string(datetime("now", "Format", "yyyy-MM-dd HH:mm:ss")));
L = push(L, "依赖：末值和漂移只用 MATLAB 本体。ARIMA 使用 Econometrics Toolbox 的 arima、estimate、forecast。");
L = push(L, "产物：output/forecast.csv，output/metrics.csv，output/forecast.png，output/forecast.pdf，output/run_summary.txt");
summary = strjoin(string(L), newline);
end

function L = push(L, text)
L{end + 1, 1} = string(text);
end

function write_text(path, text)
fid = fopen(path, "w", "n", "UTF-8");
if fid < 0
    error("run_time_series_forecast:Output", "无法写入 %s", path);
end
cleaner = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid, "%s\n", text);
end
