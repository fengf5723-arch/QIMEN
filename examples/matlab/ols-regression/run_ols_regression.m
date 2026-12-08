%RUN_OLS_REGRESSION 对演示数据做 OLS，并写出系数区间和诊断。
%
% 在本目录运行：
%   run_ols_regression
%
% 响应变量和解释变量只来自 inputs/variable_roles.csv。
% 脚本不按 p 值删变量，也不按 Cook 距离删观测。

if exist("fitlm", "file") == 0
    error("run_ols_regression:MissingToolbox", ...
        "需要 Statistics and Machine Learning Toolbox 中的 fitlm。");
end

example_dir = fileparts(mfilename("fullpath"));
out_dir = fullfile(example_dir, "output");
[data, response, explanatory] = read_regression_inputs(example_dir);

formula = response + " ~ " + strjoin(explanatory, " + ");
mdl = fitlm(data, formula);
alpha = 0.05;
ci = coefCI(mdl, alpha);
[p_joint, F_joint, df_num] = coefTest(mdl);
y = data.(response);
fitted = mdl.Fitted;
raw_resid = mdl.Residuals.Raw;
student_resid = mdl.Residuals.Studentized;
leverage = mdl.Diagnostics.Leverage;
cook = mdl.Diagnostics.CooksDistance;

n = mdl.NumObservations;
p = mdl.NumCoefficients;
cook_line = 4 / n;
leverage_line = 2 * p / n;
rmse_ols = sqrt(mean(raw_resid .^ 2));
mae_ols = mean(abs(raw_resid));
mean_resid = y - mean(y);
rmse_mean = sqrt(mean(mean_resid .^ 2));
mae_mean = mean(abs(mean_resid));
scale_corr = corr(abs(raw_resid), fitted);
[~, ad_p] = adtest(raw_resid);
vif = variance_inflation(data, explanatory);

if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_coefficients(out_dir, mdl, ci);
write_residuals(out_dir, data.observation_id, y, fitted, raw_resid, ...
    student_resid, leverage, cook);
write_vif(out_dir, explanatory, vif);
save_diagnostics_figure(fullfile(out_dir, "diagnostics"), ...
    data.observation_id, fitted, raw_resid, cook, cook_line);

summary = build_summary(formula, mdl, ci, alpha, p_joint, F_joint, df_num, ...
    rmse_ols, mae_ols, rmse_mean, mae_mean, scale_corr, ad_p, ...
    explanatory, vif, data, cook, leverage, cook_line, leverage_line);
write_text(fullfile(out_dir, "run_summary.txt"), summary);
disp(summary);

function [data, response, explanatory] = read_regression_inputs(example_dir)
data = readtable(fullfile(example_dir, "inputs", "observations.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
roles = readtable(fullfile(example_dir, "inputs", "variable_roles.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
roles.variable = strtrim(roles.variable);
roles.role = strtrim(roles.role);
response_rows = roles.variable(roles.role == "response");
explanatory = roles.variable(roles.role == "explanatory");
if numel(response_rows) ~= 1
    error("run_ols_regression:Input", "role 为 response 的变量必须恰好一个。");
end
if isempty(explanatory)
    error("run_ols_regression:Input", "至少需要一个 role 为 explanatory 的变量。");
end
response = response_rows(1);
expected = ["observation_id"; response; explanatory(:)];
actual = string(data.Properties.VariableNames).';
if ~isequal(sort(actual), sort(expected))
    error("run_ols_regression:Input", ...
        "observations.csv 的列必须是 observation_id 加上 variable_roles.csv 中的变量。");
end
if numel(unique(data.observation_id)) ~= height(data)
    error("run_ols_regression:Input", "observation_id 不能重复。");
end
end

function vif = variance_inflation(data, explanatory)
vif = nan(numel(explanatory), 1);
if numel(explanatory) == 1
    vif(1) = 1;
    return
end
for k = 1:numel(explanatory)
    others = explanatory;
    others(k) = [];
    aux = fitlm(data, explanatory(k) + " ~ " + strjoin(others, " + "));
    r2 = aux.Rsquared.Ordinary;
    vif(k) = 1 / (1 - r2);
end
end

function write_coefficients(out_dir, mdl, ci)
term = string(mdl.CoefficientNames).';
estimate = mdl.Coefficients.Estimate;
se = mdl.Coefficients.SE;
t_stat = mdl.Coefficients.tStat;
p_value = mdl.Coefficients.pValue;
tbl = table(term, estimate, se, t_stat, p_value, ci(:, 1), ci(:, 2), ...
    'VariableNames', {'term', 'estimate', 'std_error', 't', 'p_value', ...
    'ci95_low', 'ci95_high'});
writetable(tbl, fullfile(out_dir, "coefficients.csv"));
end

function write_residuals(out_dir, observation_id, y, fitted, residual, ...
    studentized, leverage, cook)
tbl = table(observation_id, y, fitted, residual, studentized, leverage, cook, ...
    'VariableNames', {'observation_id', 'y', 'fitted', 'residual', ...
    'studentized_residual', 'leverage', 'cooks_distance'});
writetable(tbl, fullfile(out_dir, "residuals.csv"));
end

function write_vif(out_dir, explanatory, vif)
tbl = table(explanatory(:), vif(:), 'VariableNames', {'variable', 'vif'});
writetable(tbl, fullfile(out_dir, "vif.csv"));
end

function save_diagnostics_figure(out_base, observation_id, fitted, residual, cook, cook_line)
primary = [40, 103, 158] / 255;
threshold = [163, 59, 53] / 255;
fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 16, 18]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 10);

ax1 = subplot(3, 1, 1);
scatter(ax1, fitted, residual, 18, primary, "filled");
yline(ax1, 0, "-", "Color", [0.35, 0.35, 0.35]);
box(ax1, "off");
grid(ax1, "on");
ax1.GridAlpha = 0.15;
xlabel(ax1, "拟合值", "Interpreter", "none");
ylabel(ax1, "残差", "Interpreter", "none");
title(ax1, "残差对拟合值", "Interpreter", "none");

ax2 = subplot(3, 1, 2);
qqplot(ax2, residual);
box(ax2, "off");
grid(ax2, "on");
ax2.GridAlpha = 0.15;
title(ax2, "残差正态分位图", "Interpreter", "none");
xlabel(ax2, "标准正态分位数", "Interpreter", "none");
ylabel(ax2, "残差分位数", "Interpreter", "none");

ax3 = subplot(3, 1, 3);
stem(ax3, observation_id, cook, "Color", primary, "Marker", "o", "MarkerSize", 3);
yline(ax3, cook_line, "--", "Color", threshold, "LineWidth", 0.9);
box(ax3, "off");
grid(ax3, "on");
ax3.GridAlpha = 0.15;
xlabel(ax3, "observation_id", "Interpreter", "none");
ylabel(ax3, "Cook 距离", "Interpreter", "none");
title(ax3, sprintf("Cook 距离（虚线 4/n = %.3g，只供核对，不删除观测）", cook_line), ...
    "Interpreter", "none");

exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function summary = build_summary(formula, mdl, ci, alpha, p_joint, F_joint, df_num, ...
    rmse_ols, mae_ols, rmse_mean, mae_mean, scale_corr, ad_p, ...
    explanatory, vif, data, cook, leverage, cook_line, leverage_line)

names = string(mdl.CoefficientNames).';
estimate = mdl.Coefficients.Estimate;
L = {};
L = push(L, "OLS 回归示例运行记录");
L = push(L, "数据性质：inputs/observations.csv 是演示数据，不是观测研究或实验结果。");
L = push(L, "规格：" + formula + "。解释变量集合由 variable_roles.csv 给定，不按显著性增删。");
L = push(L, sprintf("样本量 n = %d，系数个数 p = %d（含截距），残差自由度 = %d。", ...
    mdl.NumObservations, mdl.NumCoefficients, mdl.DFE));
L = push(L, sprintf("样本内 R^2 = %.4f，调整 R^2 = %.4f。", ...
    mdl.Rsquared.Ordinary, mdl.Rsquared.Adjusted));
L = push(L, sprintf("残差标准误（除以 n-p）= %.4f。", mdl.RMSE));
L = push(L, sprintf("联合检验 H0：全部斜率同时为 0。F(%g, %d) = %.4f，p = %.4g。", ...
    df_num, mdl.DFE, F_joint, p_joint));
L = push(L, "该检验只针对当前线性规格，不表示这些变量导致了响应。");
L = push(L, "");
L = push(L, sprintf("系数与 %.0f%% 置信区间：", 100 * (1 - alpha)));
for k = 1:numel(names)
    L = push(L, sprintf("  %s：估计 %.4f，标准误 %.4f，t = %.3f，p = %.4g，区间 [%.4f, %.4f]。", ...
        names(k), estimate(k), mdl.Coefficients.SE(k), mdl.Coefficients.tStat(k), ...
        mdl.Coefficients.pValue(k), ci(k, 1), ci(k, 2)));
    L = push(L, "  " + coefficient_sentence(names(k), estimate(k), ci(k, :), explanatory, data));
end
L = push(L, "");
L = push(L, "样本内误差（同一批行上的拟合，不是样本外验证）：");
L = push(L, sprintf("  均值基线 RMSE = %.4f，MAE = %.4f。", rmse_mean, mae_mean));
L = push(L, sprintf("  OLS RMSE = %.4f，MAE = %.4f。", rmse_ols, mae_ols));
L = push(L, "");
L = push(L, "VIF（每个解释变量对其余解释变量回归）：");
for k = 1:numel(explanatory)
    L = push(L, sprintf("  %s = %.3f", explanatory(k), vif(k)));
end
L = push(L, "VIF 大说明该系数的区间会变宽。本示例不因此删除变量。");
L = push(L, "");
L = push(L, sprintf("残差绝对值与拟合值的相关系数 = %.3f。这只描述残差尺度是否随拟合值线性变化，不是异方差检验的名称。", scale_corr));
L = push(L, sprintf("残差的 Anderson-Darling 辅助 p 值 = %.4g。残差不是独立的原始样本，这个 p 值只帮助阅读正态分位图。", ad_p));
L = push(L, sprintf("杠杆常用核对线 2p/n = %.3f；Cook 常用核对线 4/n = %.3f。", ...
    leverage_line, cook_line));
flag = leverage > leverage_line | cook > cook_line;
if any(flag)
    ids = data.observation_id(flag);
    id_text = strjoin(string(ids(:)), ", ");
    L = push(L, "超过核对线的观测：" + id_text + "。这些行仍留在回归里。");
else
    L = push(L, "没有观测同时需要用上述核对线标出。全部观测都留在回归里。");
end
L = push(L, "");
L = push(L, "解释边界：系数表示其余已纳入变量不变时的线性关联。数据没有处理分配、时间顺序或混杂控制，不能写成因果效应。");
L = push(L, "置信区间描述重复抽样程序的覆盖，不是“该系数有 95% 的概率落在这一区间”的概率陈述，也不是因果效应区间。");
L = push(L, "");
L = push(L, "MATLAB：" + string(version));
L = push(L, "运行时间：" + string(datetime("now", "Format", "yyyy-MM-dd HH:mm:ss")));
L = push(L, "依赖：Statistics and Machine Learning Toolbox 的 fitlm、coefCI、coefTest、adtest。");
L = push(L, "产物：output/coefficients.csv，output/residuals.csv，output/vif.csv，output/diagnostics.png，output/diagnostics.pdf，output/run_summary.txt");
summary = strjoin(string(L), newline);
end

function text = coefficient_sentence(name, estimate, interval, explanatory, data)
if name == "(Intercept)"
    outside = false;
    for k = 1:numel(explanatory)
        column = data.(explanatory(k));
        if min(column) > 0 || max(column) < 0
            outside = true;
        end
    end
    text = "截距是全部解释变量取 0 时的条件均值估计。";
    if outside
        text = text + " 0 不在当前解释变量的观测范围内，截距只定位拟合平面。";
    end
    return
end
text = sprintf("在其他已纳入解释变量不变时，%s 增加 1，响应条件均值的估计变化 %.4f，区间 [%.4f, %.4f]。", ...
    name, estimate, interval(1), interval(2));
if interval(1) <= 0 && interval(2) >= 0
    text = text + " 区间包含 0。这不构成把该变量移出模型的理由。";
end
text = text + " 这是线性关联，不是因果效应。";
end

function L = push(L, text)
L{end + 1, 1} = string(text);
end

function write_text(path, text)
fid = fopen(path, "w", "n", "UTF-8");
if fid < 0
    error("run_ols_regression:Output", "无法写入 %s", path);
end
cleaner = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid, "%s\n", text);
end
