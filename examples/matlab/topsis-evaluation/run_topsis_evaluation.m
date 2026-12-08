%RUN_TOPSIS_EVALUATION 用同一套标准化比较等权 TOPSIS 和给定权重 TOPSIS。
%
% 在本目录运行：
%   run_topsis_evaluation
%
% 指标方向和权重只读取 CSV。权重扰动是数值敏感性，不是专家判断。

example_dir = fileparts(mfilename("fullpath"));
out_dir = fullfile(example_dir, "output");
[objects, X, indicator, direction, raw_weight] = read_evaluation_inputs(example_dir);

[Z, benefit] = direction_and_vector_norm(X, direction, indicator);
m = numel(indicator);
w_equal = ones(m, 1) / m;
w_stated = raw_weight(:) / sum(raw_weight);

[c_equal, dpos_equal, dneg_equal] = topsis_closeness(Z, w_equal);
[c_stated, dpos_stated, dneg_stated] = topsis_closeness(Z, w_stated);
rank_equal = closeness_rank(c_equal);
rank_stated = closeness_rank(c_stated);

shock_factor = [0.5; 1.5];
[shock_name, shock_weight, shock_c, shock_rank] = weight_shocks( ...
    Z, raw_weight, indicator, shock_factor);

if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_main_table(out_dir, objects, c_equal, rank_equal, dpos_equal, dneg_equal, ...
    c_stated, rank_stated, dpos_stated, dneg_stated);
write_weight_table(out_dir, indicator, direction, raw_weight, w_equal, w_stated);
write_sensitivity(out_dir, objects, shock_name, shock_c, shock_rank);
save_rank_figure(fullfile(out_dir, "rank_sensitivity"), objects, ...
    ["等权"; "给定权重"; shock_name], [rank_equal, rank_stated, shock_rank]);

summary = build_summary(objects, indicator, direction, raw_weight, w_stated, ...
    benefit, c_equal, rank_equal, c_stated, rank_stated, ...
    shock_name, shock_weight, shock_rank, shock_factor);
write_text(fullfile(out_dir, "run_summary.txt"), summary);
disp(summary);

function [objects, X, indicator, direction, weight] = read_evaluation_inputs(example_dir)
in_dir = fullfile(example_dir, "inputs");
indicators = readtable(fullfile(in_dir, "indicators.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
scores = readtable(fullfile(in_dir, "scores.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
indicators.indicator = strtrim(indicators.indicator);
indicators.direction = strtrim(indicators.direction);
if ~all(ismember(["indicator", "direction", "weight"], string(indicators.Properties.VariableNames)))
    error("run_topsis_evaluation:Input", "indicators.csv 需要 indicator、direction、weight。");
end
if ~ismember("object", string(scores.Properties.VariableNames))
    error("run_topsis_evaluation:Input", "scores.csv 需要 object 列。");
end
indicator = indicators.indicator;
direction = indicators.direction;
weight = indicators.weight;
if numel(unique(indicator)) ~= numel(indicator) || any(indicator == "")
    error("run_topsis_evaluation:Input", "indicator 必须非空且不重复。");
end
if any(direction ~= "benefit" & direction ~= "cost")
    error("run_topsis_evaluation:Input", "direction 只能是 benefit 或 cost。");
end
if any(~isfinite(weight)) || any(weight <= 0)
    error("run_topsis_evaluation:Input", "weight 必须是正的有限数值。");
end
objects = strtrim(scores.object);
if numel(unique(objects)) ~= numel(objects)
    error("run_topsis_evaluation:Input", "object 不能重复。");
end
score_columns = string(scores.Properties.VariableNames);
score_columns = score_columns(score_columns ~= "object");
if ~isequal(sort(score_columns(:)), sort(indicator(:)))
    error("run_topsis_evaluation:Input", ...
        "scores.csv 除 object 外的列必须与 indicators.csv 的 indicator 一致。");
end
X = zeros(numel(objects), numel(indicator));
for j = 1:numel(indicator)
    column = scores.(indicator(j));
    if any(~isfinite(column))
        error("run_topsis_evaluation:Input", "指标 %s 含有非有限数值。", indicator(j));
    end
    X(:, j) = column;
end
end

function [Z, benefit] = direction_and_vector_norm(X, direction, indicator)
[n, m] = size(X);
benefit = zeros(n, m);
Z = zeros(n, m);
for j = 1:m
    if direction(j) == "benefit"
        benefit(:, j) = X(:, j);
    else
        benefit(:, j) = max(X(:, j)) - X(:, j);
    end
    scale = sqrt(sum(benefit(:, j) .^ 2));
    if scale == 0
        error("run_topsis_evaluation:Input", ...
            "指标 %s 在方向变换后没有差异。脚本不制造人为差别。", indicator(j));
    end
    Z(:, j) = benefit(:, j) / scale;
end
end

function [closeness, d_pos, d_neg] = topsis_closeness(Z, weight)
V = Z .* weight(:).';
ideal_pos = max(V, [], 1);
ideal_neg = min(V, [], 1);
d_pos = sqrt(sum((V - ideal_pos) .^ 2, 2));
d_neg = sqrt(sum((V - ideal_neg) .^ 2, 2));
denom = d_pos + d_neg;
closeness = nan(size(denom));
ok = denom > 0;
closeness(ok) = d_neg(ok) ./ denom(ok);
end

function rank = closeness_rank(closeness)
n = numel(closeness);
[~, order] = sort(closeness, "descend");
rank = zeros(n, 1);
rank(order) = (1:n).';
for i = 1:n
    for k = 1:n
        if abs(closeness(i) - closeness(k)) <= 1e-8
            rank(i) = min(rank(i), rank(k));
        end
    end
end
end

function [shock_name, shock_weight, shock_c, shock_rank] = weight_shocks(Z, raw_weight, indicator, factor)
n = size(Z, 1);
n_shock = numel(indicator) * numel(factor);
shock_name = strings(n_shock, 1);
shock_weight = zeros(numel(indicator), n_shock);
shock_c = zeros(n, n_shock);
shock_rank = zeros(n, n_shock);
column = 0;
for j = 1:numel(indicator)
    for f = 1:numel(factor)
        column = column + 1;
        changed = raw_weight(:);
        changed(j) = changed(j) * factor(f);
        changed = changed / sum(changed);
        shock_name(column) = indicator(j) + " x " + string(factor(f));
        shock_weight(:, column) = changed;
        shock_c(:, column) = topsis_closeness(Z, changed);
        shock_rank(:, column) = closeness_rank(shock_c(:, column));
    end
end
end

function write_main_table(out_dir, objects, c_equal, rank_equal, dpos_equal, dneg_equal, ...
    c_stated, rank_stated, dpos_stated, dneg_stated)
tbl = table(objects(:), c_equal, rank_equal, dpos_equal, dneg_equal, ...
    c_stated, rank_stated, dpos_stated, dneg_stated, ...
    'VariableNames', {'object', 'closeness_equal', 'rank_equal', ...
    'distance_positive_equal', 'distance_negative_equal', ...
    'closeness_stated', 'rank_stated', 'distance_positive_stated', ...
    'distance_negative_stated'});
writetable(tbl, fullfile(out_dir, "topsis_scores.csv"));
end

function write_weight_table(out_dir, indicator, direction, raw_weight, w_equal, w_stated)
tbl = table(indicator(:), direction(:), raw_weight(:), w_equal(:), w_stated(:), ...
    'VariableNames', {'indicator', 'direction', 'weight_raw', 'weight_equal', 'weight_stated'});
writetable(tbl, fullfile(out_dir, "weights.csv"));
end

function write_sensitivity(out_dir, objects, shock_name, shock_c, shock_rank)
n = numel(objects);
rows = n * numel(shock_name);
object = strings(rows, 1);
scenario = strings(rows, 1);
closeness = zeros(rows, 1);
rank = zeros(rows, 1);
cursor = 0;
for s = 1:numel(shock_name)
    for i = 1:n
        cursor = cursor + 1;
        object(cursor) = objects(i);
        scenario(cursor) = shock_name(s);
        closeness(cursor) = shock_c(i, s);
        rank(cursor) = shock_rank(i, s);
    end
end
tbl = table(scenario, object, closeness, rank, ...
    'VariableNames', {'scenario', 'object', 'closeness', 'rank'});
writetable(tbl, fullfile(out_dir, "weight_sensitivity.csv"));
end

function save_rank_figure(out_base, objects, scenario, rank_matrix)
fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 18, 9]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 9);
hold on;
for i = 1:numel(objects)
    plot(1:numel(scenario), rank_matrix(i, :), "-o", "LineWidth", 1.1, ...
        "MarkerSize", 3.5, "DisplayName", objects(i));
end
hold off;
box off;
grid on;
ax = gca;
ax.GridAlpha = 0.15;
ax.YDir = "reverse";
ax.YTick = 1:numel(objects);
xlim([1, numel(scenario)]);
set(ax, "XTick", 1:numel(scenario), "XTickLabel", cellstr(scenario), ...
    "TickLabelInterpreter", "none");
xtickangle(ax, 35);
ylabel("名次（1 在上）", "Interpreter", "none");
title("同一标准化下，权重变化后的 TOPSIS 名次", "Interpreter", "none");
legend("Location", "eastoutside", "Box", "off", "Interpreter", "none");
exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function summary = build_summary(objects, indicator, direction, raw_weight, w_stated, ...
    benefit, c_equal, rank_equal, c_stated, rank_stated, ...
    shock_name, shock_weight, shock_rank, shock_factor)
L = {};
L = push(L, "TOPSIS 评价示例运行记录");
L = push(L, "数据性质：方案、指标、方向和权重都是演示输入，不是专家判断或实测评价。");
L = push(L, "方向变换：benefit 保持原值，cost 变成该列最大值减原值。然后按列做向量归一化。");
L = push(L, "等权基线和给定权重使用同一张归一化矩阵，只是权重不同。没有加入熵权、AHP 或其他赋权。");
L = push(L, sprintf("原始权重之和 = %.6g。TOPSIS 使用除以该和之后的权重。", sum(raw_weight)));
L = push(L, "");
L = push(L, "指标：");
for j = 1:numel(indicator)
    L = push(L, sprintf("  %s，%s，原始权重 %.4f，归一化权重 %.4f。", ...
        indicator(j), direction(j), raw_weight(j), w_stated(j)));
end
L = push(L, "");
L = push(L, "贴近度越大，表示在当前样本、权重和欧氏距离下越接近正理想解。");
for i = 1:numel(objects)
    L = push(L, sprintf("  %s：等权贴近度 %.4f，名次 %d；给定权重贴近度 %.4f，名次 %d。", ...
        objects(i), c_equal(i), rank_equal(i), c_stated(i), rank_stated(i)));
end
if isequal(rank_equal, rank_stated)
    L = push(L, "在这张表上，等权和给定权重的名次相同。");
else
    L = push(L, "在这张表上，等权和给定权重的名次不同。差别来自权重，不来自另一套标准化。");
end
L = push(L, "");
L = push(L, "权重敏感性：每次把一个原始权重乘 " + strjoin(string(shock_factor), " 或 ") + "，再重新归一化。这些倍数不是专家意见。");
stated_top = objects(rank_stated == 1);
L = push(L, "给定权重下名次为 1 的对象：" + strjoin(stated_top, ", ") + "。");
n_rank_changed = 0;
for s = 1:numel(shock_name)
    top = objects(shock_rank(:, s) == 1);
    changed = "名次为 1 的仍是 " + strjoin(top, ", ");
    if ~isequal(sort(top), sort(stated_top))
        changed = "名次为 1 的变为 " + strjoin(top, ", ");
    end
    if ~isequal(shock_rank(:, s), rank_stated)
        n_rank_changed = n_rank_changed + 1;
    end
    weight_text = strjoin(indicator + "=" + compose("%.3f", shock_weight(:, s)), "，");
    L = push(L, "  " + shock_name(s) + "：" + changed + "。归一化权重 " + weight_text + "。");
end
L = push(L, sprintf("%d 个扰动中，有 %d 个使至少一个对象的名次不同于给定权重。上面各条只单独说明第 1 名。", ...
    numel(shock_name), n_rank_changed));
L = push(L, "");
L = push(L, "名次只在这 " + numel(objects) + " 个对象和这些指标内部比较。加入或去掉对象会改变理想点和向量归一化，名次可能变化。");
L = push(L, "贴近度不是方案的绝对价值，权重也不是指标的客观重要性。");
if any(benefit(:) < -1e-12)
    L = push(L, "方向变换后出现负值。当前这批数据不应出现这种情况。");
end
L = push(L, "");
L = push(L, "MATLAB：" + string(version));
L = push(L, "运行时间：" + string(datetime("now", "Format", "yyyy-MM-dd HH:mm:ss")));
L = push(L, "依赖：MATLAB 本体。不需要优化或统计工具箱。");
L = push(L, "产物：output/topsis_scores.csv，output/weights.csv，output/weight_sensitivity.csv，output/rank_sensitivity.png，output/rank_sensitivity.pdf，output/run_summary.txt");
summary = strjoin(string(L), newline);
end

function L = push(L, text)
L{end + 1, 1} = string(text);
end

function write_text(path, text)
fid = fopen(path, "w", "n", "UTF-8");
if fid < 0
    error("run_topsis_evaluation:Output", "无法写入 %s", path);
end
cleaner = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid, "%s\n", text);
end
