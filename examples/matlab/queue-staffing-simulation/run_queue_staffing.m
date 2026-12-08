%RUN_QUEUE_STAFFING 合成服务台的离散事件仿真与人员比较。
%
% 在本目录运行：
%   run_queue_staffing
%
% 单队列、多服务人员、先到先服务。指数到达与指数服务由 rand 生成。
% 重复之间相互独立；同一次重复里的各人员方案共用同一批顾客。

example_dir = fileparts(mfilename("fullpath"));
out_dir = fullfile(example_dir, "output");
p = read_scenario(example_dir);
staff = read_staff(example_dir);
sens = read_sensitivity(example_dir);
if ~any(staff == p.fixed_staff)
    error("run_queue_staffing:Input", "fixed_staff 必须出现在 staffing_levels.csv。");
end
base_row = find(sens.interarrival_factor == 1 & sens.service_factor == 1, 1);
if isempty(base_row)
    error("run_queue_staffing:Input", "sensitivity.csv 需要一行两个因子都是 1 的基准情景。");
end

nS = height(sens);
nC = numel(staff);
nR = p.n_replications;
daily_mean = zeros(nS, nC, nR);
daily_p90 = zeros(nS, nC, nR);
daily_level = zeros(nS, nC, nR);
daily_util = zeros(nS, nC, nR);
daily_overtime = zeros(nS, nC, nR);
daily_n = zeros(nS, nC, nR);
z95 = 1.959963984540054;

for s = 1:nS
    mean_ia = p.mean_interarrival_min * sens.interarrival_factor(s);
    mean_svc = p.mean_service_min * sens.service_factor(s);
    for r = 1:nR
        seed = p.base_seed + s * 100000 + r;
        [arrival, service] = generate_day(mean_ia, mean_svc, p.open_minutes, seed);
        for k = 1:nC
            out = simulate_staff(arrival, service, staff(k));
            if out.n == 0
                error("run_queue_staffing:Run", "某次重复没有顾客，当前参数下不应出现。");
            end
            if abs(out.busy_time - sum(service)) > 1e-4
                error("run_queue_staffing:Run", "忙碌时间与服务时间之和不一致。");
            end
            daily_n(s, k, r) = out.n;
            daily_mean(s, k, r) = mean(out.waits);
            daily_p90(s, k, r) = empirical_quantile(out.waits, 0.90);
            daily_level(s, k, r) = mean(out.waits <= p.wait_threshold_min);
            daily_util(s, k, r) = out.busy_time / (staff(k) * out.clear_time);
            daily_overtime(s, k, r) = max(0, out.clear_time - p.open_minutes);
        end
    end
end

summary_table = build_summary_table(sens, staff, p, daily_mean, daily_p90, ...
    daily_level, daily_util, daily_overtime, daily_n, z95);
recommendation = recommend_staff(summary_table, staff, sens, p);

if ~isfolder(out_dir)
    mkdir(out_dir);
end
writetable(summary_table, fullfile(out_dir, "comparison.csv"));
writetable(recommendation, fullfile(out_dir, "recommendation.csv"));

[arrival0, service0] = generate_day( ...
    p.mean_interarrival_min, p.mean_service_min, p.open_minutes, ...
    p.base_seed + base_row * 100000 + 1);
fixed_day = simulate_staff(arrival0, service0, p.fixed_staff);
plot_staff = recommendation.recommended_staff(base_row);
if isnan(plot_staff) || plot_staff == p.fixed_staff
    plot_staff = max(staff);
end
other_day = simulate_staff(arrival0, service0, plot_staff);
save_queue_figure(fullfile(out_dir, "queue_length"), p, ...
    fixed_day, p.fixed_staff, other_day, plot_staff);
save_tradeoff_figure(fullfile(out_dir, "cost_service"), summary_table, sens, base_row);

base_fixed = customer_snapshot(fixed_day, p);
text = build_summary(p, sens, staff, summary_table, recommendation, ...
    base_row, base_fixed, plot_staff);
write_text(fullfile(out_dir, "run_summary.txt"), text);
disp(text);

function p = read_scenario(example_dir)
file = fullfile(example_dir, "inputs", "scenario.csv");
tbl = readtable(file, "TextType", "string", "VariableNamingRule", "preserve");
tbl.parameter = strtrim(tbl.parameter);
tbl.unit = strtrim(tbl.unit);
p.open_minutes = take_param(tbl, "open_minutes", "min");
p.mean_interarrival_min = take_param(tbl, "mean_interarrival_min", "min");
p.mean_service_min = take_param(tbl, "mean_service_min", "min");
p.wait_threshold_min = take_param(tbl, "wait_threshold_min", "min");
p.p90_target_min = take_param(tbl, "p90_target_min", "min");
p.service_level_target = take_param(tbl, "service_level_target", "1");
p.cost_per_server_yuan = take_param(tbl, "cost_per_server_yuan", "yuan_per_day");
p.fixed_staff = take_param(tbl, "fixed_staff", "person");
p.n_replications = take_param(tbl, "n_replications", "1");
p.base_seed = take_param(tbl, "base_seed", "1");
if p.open_minutes <= 0 || p.mean_interarrival_min <= 0 || p.mean_service_min <= 0
    error("run_queue_staffing:Input", "营业时长、到达间隔和服务时间必须为正。");
end
if p.wait_threshold_min < 0 || p.p90_target_min < 0
    error("run_queue_staffing:Input", "等待目标不能为负。");
end
if p.service_level_target <= 0 || p.service_level_target > 1
    error("run_queue_staffing:Input", "service_level_target 必须在 (0, 1] 内。");
end
if p.fixed_staff ~= floor(p.fixed_staff) || p.fixed_staff < 1
    error("run_queue_staffing:Input", "fixed_staff 必须是正整数。");
end
if p.n_replications ~= floor(p.n_replications) || p.n_replications < 2
    error("run_queue_staffing:Input", "n_replications 至少为 2，才能写重复之间的区间。");
end
end

function value = take_param(tbl, name, unit)
idx = find(tbl.parameter == name);
if numel(idx) ~= 1
    error("run_queue_staffing:Input", "参数 %s 必须恰好一行。", name);
end
if tbl.unit(idx) ~= unit
    error("run_queue_staffing:Input", "参数 %s 的单位栏应为 %s。", name, unit);
end
value = tbl.value(idx);
if ~isscalar(value) || ~isfinite(value)
    error("run_queue_staffing:Input", "参数 %s 必须是有限数值。", name);
end
end

function staff = read_staff(example_dir)
tbl = readtable(fullfile(example_dir, "inputs", "staffing_levels.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
staff = tbl.staff(:);
if any(staff ~= floor(staff)) || any(staff < 1) || numel(unique(staff)) ~= numel(staff)
    error("run_queue_staffing:Input", "staff 必须是不重复的正整数。");
end
staff = sort(staff);
end

function sens = read_sensitivity(example_dir)
sens = readtable(fullfile(example_dir, "inputs", "sensitivity.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
need = ["scenario", "label", "interarrival_factor", "service_factor"];
if ~all(ismember(need, string(sens.Properties.VariableNames)))
    error("run_queue_staffing:Input", ...
        "sensitivity.csv 需要 scenario、label、interarrival_factor、service_factor。");
end
sens.scenario = strtrim(sens.scenario);
sens.label = strtrim(sens.label);
if any(sens.interarrival_factor <= 0) || any(sens.service_factor <= 0)
    error("run_queue_staffing:Input", "敏感性因子必须为正。");
end
end

function [arrival, service] = generate_day(mean_ia, mean_svc, open_end, seed)
rng(seed, "twister");
arrival = zeros(0, 1);
t = 0;
while true
    t = t - mean_ia * log(max(rand(), realmin));
    if t >= open_end
        break
    end
    arrival(end + 1, 1) = t; %#ok<AGROW>
end
n = numel(arrival);
service = -mean_svc * log(max(rand(n, 1), realmin));
end

function out = simulate_staff(arrival, service, c)
n = numel(arrival);
start = nan(n, 1);
completion = inf(c, 1);
qstore = zeros(n, 1);
qhead = 1;
qtail = 0;
next_i = 1;
t = 0;
busy_time = 0;
trace_t = zeros(2 * n + 2, 1);
trace_q = zeros(2 * n + 2, 1);
nt = 1;
trace_t(1) = 0;
trace_q(1) = 0;
while next_i <= n || any(isfinite(completion))
    if next_i <= n
        next_arrival = arrival(next_i);
    else
        next_arrival = inf;
    end
    next_dep = min(completion);
    if next_arrival < next_dep
        t_next = next_arrival;
        is_arrival = true;
    else
        t_next = next_dep;
        is_arrival = false;
    end
    n_busy = sum(isfinite(completion));
    busy_time = busy_time + n_busy * (t_next - t);
    t = t_next;
    if is_arrival
        id = next_i;
        next_i = next_i + 1;
        idle = find(isinf(completion), 1, "first");
        if isempty(idle)
            qtail = qtail + 1;
            qstore(qtail) = id;
        else
            start(id) = t;
            completion(idle) = t + service(id);
        end
    else
        server = find(completion == next_dep, 1, "first");
        completion(server) = inf;
        if qhead <= qtail
            id = qstore(qhead);
            qhead = qhead + 1;
            start(id) = t;
            completion(server) = t + service(id);
        end
    end
    nt = nt + 1;
    trace_t(nt) = t;
    trace_q(nt) = max(0, qtail - qhead + 1);
end
out.waits = start - arrival;
out.busy_time = busy_time;
out.clear_time = t;
out.trace_t = trace_t(1:nt);
out.trace_q = trace_q(1:nt);
out.n = n;
if any(out.waits < -1e-9)
    error("run_queue_staffing:Run", "出现负等待，事件顺序有误。");
end
end

function q = empirical_quantile(x, prob)
x = sort(x(:));
n = numel(x);
pos = 1 + (n - 1) * prob;
lo = floor(pos);
hi = ceil(pos);
if lo < 1
    lo = 1;
end
if hi > n
    hi = n;
end
if lo == hi
    q = x(lo);
else
    q = x(lo) * (hi - pos) + x(hi) * (pos - lo);
end
end

function ci = rep_ci(x, z95)
x = x(:);
m = mean(x);
half = z95 * std(x) / sqrt(numel(x));
ci = [m, m - half, m + half];
end

function tbl = build_summary_table(sens, staff, p, daily_mean, daily_p90, ...
    daily_level, daily_util, daily_overtime, daily_n, z95)
nS = height(sens);
nC = numel(staff);
scenario = strings(nS * nC, 1);
label = strings(nS * nC, 1);
interarrival_factor = zeros(nS * nC, 1);
service_factor = zeros(nS * nC, 1);
staff_col = zeros(nS * nC, 1);
cost = zeros(nS * nC, 1);
n_rep = zeros(nS * nC, 1);
n_customers = zeros(nS * nC, 1);
mean_wait = zeros(nS * nC, 1);
mean_wait_lo = zeros(nS * nC, 1);
mean_wait_hi = zeros(nS * nC, 1);
p90_wait = zeros(nS * nC, 1);
p90_lo = zeros(nS * nC, 1);
p90_hi = zeros(nS * nC, 1);
level = zeros(nS * nC, 1);
level_lo = zeros(nS * nC, 1);
level_hi = zeros(nS * nC, 1);
util = zeros(nS * nC, 1);
overtime = zeros(nS * nC, 1);
row = 0;
for s = 1:nS
    for k = 1:nC
        row = row + 1;
        mw = rep_ci(daily_mean(s, k, :), z95);
        pq = rep_ci(daily_p90(s, k, :), z95);
        sl = rep_ci(daily_level(s, k, :), z95);
        scenario(row) = sens.scenario(s);
        label(row) = sens.label(s);
        interarrival_factor(row) = sens.interarrival_factor(s);
        service_factor(row) = sens.service_factor(s);
        staff_col(row) = staff(k);
        cost(row) = staff(k) * p.cost_per_server_yuan;
        n_rep(row) = p.n_replications;
        n_customers(row) = mean(daily_n(s, k, :));
        mean_wait(row) = mw(1);
        mean_wait_lo(row) = mw(2);
        mean_wait_hi(row) = mw(3);
        p90_wait(row) = pq(1);
        p90_lo(row) = pq(2);
        p90_hi(row) = pq(3);
        level(row) = sl(1);
        level_lo(row) = sl(2);
        level_hi(row) = sl(3);
        util(row) = mean(daily_util(s, k, :));
        overtime(row) = mean(daily_overtime(s, k, :));
    end
end
tbl = table(scenario, label, interarrival_factor, service_factor, staff_col, cost, ...
    n_rep, n_customers, mean_wait, mean_wait_lo, mean_wait_hi, ...
    p90_wait, p90_lo, p90_hi, level, level_lo, level_hi, util, overtime, ...
    'VariableNames', {'scenario', 'label', 'interarrival_factor', 'service_factor', ...
    'staff', 'cost_yuan', 'n_replications', 'mean_customers', ...
    'mean_of_daily_mean_wait_min', 'ci95_low_daily_mean_wait', 'ci95_high_daily_mean_wait', ...
    'mean_of_daily_p90_wait_min', 'ci95_low_daily_p90_wait', 'ci95_high_daily_p90_wait', ...
    'mean_of_daily_service_level', 'ci95_low_daily_service_level', 'ci95_high_daily_service_level', ...
    'mean_of_daily_utilization', 'mean_of_daily_overtime_min'});
end

function rec = recommend_staff(tbl, staff, sens, p)
nS = height(sens);
scenario = sens.scenario;
label = sens.label;
recommended = nan(nS, 1);
meets = false(nS, 1);
for s = 1:nS
    rows = tbl(tbl.scenario == sens.scenario(s), :);
    ok = rows.mean_of_daily_p90_wait_min <= p.p90_target_min & ...
        rows.mean_of_daily_service_level >= p.service_level_target;
    if any(ok)
        recommended(s) = min(rows.staff(ok));
        meets(s) = true;
    end
end
rec = table(scenario, label, recommended, meets, ...
    'VariableNames', {'scenario', 'label', 'recommended_staff', 'meets_rule'});
if any(~ismember(staff, unique(tbl.staff)))
    error("run_queue_staffing:Run", "汇总表缺少人员方案。");
end
end

function snap = customer_snapshot(day, p)
snap.n = day.n;
snap.mean_wait = mean(day.waits);
snap.p50 = empirical_quantile(day.waits, 0.50);
snap.p90 = empirical_quantile(day.waits, 0.90);
snap.max_wait = max(day.waits);
snap.level = mean(day.waits <= p.wait_threshold_min);
snap.max_queue = max(day.trace_q);
snap.clear_time = day.clear_time;
end

function save_queue_figure(out_base, p, day_a, staff_a, day_b, staff_b)
fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 16, 8]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 10);
stairs(day_a.trace_t, day_a.trace_q, "Color", [163, 59, 53] / 255, "LineWidth", 1.2);
hold on;
stairs(day_b.trace_t, day_b.trace_q, "Color", [40, 103, 158] / 255, "LineWidth", 1.2);
xline(p.open_minutes, "--", "Color", [0.35, 0.35, 0.35], "LineWidth", 0.9);
hold off;
box off;
grid on;
ax = gca;
ax.GridAlpha = 0.15;
xlabel("时间 / min", "Interpreter", "none");
ylabel("队列中的顾客数", "Interpreter", "none");
title("基准情景同一次重复的队列长度", "Interpreter", "none");
legend(sprintf("%g 人", staff_a), sprintf("%g 人", staff_b), "关门", ...
    "Location", "northeast", "Box", "off", "Interpreter", "none");
exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function save_tradeoff_figure(out_base, tbl, sens, base_row)
rows = tbl(tbl.scenario == sens.scenario(base_row), :);
fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 16, 12]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 10);

ax1 = subplot(2, 1, 1);
neg = rows.mean_of_daily_service_level - rows.ci95_low_daily_service_level;
pos = rows.ci95_high_daily_service_level - rows.mean_of_daily_service_level;
errorbar(ax1, rows.cost_yuan, rows.mean_of_daily_service_level, neg, pos, ...
    "o", "Color", [40, 103, 158] / 255, "LineWidth", 1.1, "MarkerFaceColor", [40, 103, 158] / 255);
box(ax1, "off");
grid(ax1, "on");
ax1.GridAlpha = 0.15;
xlabel(ax1, "人员成本 / yuan", "Interpreter", "none");
ylabel(ax1, "等待不超过阈值的顾客比例", "Interpreter", "none");
title(ax1, "基准情景：成本与服务水平（竖线是重复均值的 95% 正态近似区间）", ...
    "Interpreter", "none");
ylim(ax1, [0, 1.05]);

ax2 = subplot(2, 1, 2);
plot(ax2, rows.staff, rows.mean_of_daily_mean_wait_min, "-o", ...
    "Color", [40, 103, 158] / 255, "LineWidth", 1.2, "MarkerFaceColor", [40, 103, 158] / 255);
hold(ax2, "on");
plot(ax2, rows.staff, rows.mean_of_daily_p90_wait_min, "-s", ...
    "Color", [163, 59, 53] / 255, "LineWidth", 1.2, "MarkerFaceColor", [163, 59, 53] / 255);
hold(ax2, "off");
box(ax2, "off");
grid(ax2, "on");
ax2.GridAlpha = 0.15;
xlabel(ax2, "服务人员数", "Interpreter", "none");
ylabel(ax2, "等待 / min", "Interpreter", "none");
title(ax2, "基准情景：日平均等待与日第 90 百分位等待的重复均值", "Interpreter", "none");
legend(ax2, "日平均等待的重复均值", "日第 90 百分位等待的重复均值", ...
    "Location", "northeast", "Box", "off", "Interpreter", "none");
exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function text = build_summary(p, sens, staff, tbl, rec, base_row, snap, plot_staff)
L = {};
L = push(L, "排队服务仿真示例运行记录");
L = push(L, "数据性质：输入是合成情景，不是真实门店或呼叫记录。");
L = push(L, sprintf("时间单位：分钟。营业时段 [0, %.4g]。初始队列为空，人员均空闲。", p.open_minutes));
L = push(L, "关门规则：到达时刻不早于关门时刻的顾客不进入系统。已经到达的顾客继续等待并完成服务。");
L = push(L, "队列规则：单队列，先到先服务。同一时刻先处理服务完成，再处理到达。");
L = push(L, sprintf("基准均值：到达间隔 %.4g min，服务时间 %.4g min。两者均为指数分布。", ...
    p.mean_interarrival_min, p.mean_service_min));
L = push(L, sprintf("人员方案：%s。固定对照方案 = %g 人。每人每日成本 %.4g yuan。", ...
    strjoin(string(staff), ", "), p.fixed_staff, p.cost_per_server_yuan));
L = push(L, sprintf("独立重复 %d 次。第 s 个情景、第 r 次的种子 = %.0f + s*100000 + r。同一次重复的各人员方案共用这批顾客。", ...
    p.n_replications, p.base_seed));
L = push(L, "");
L = push(L, "两类数字不要混用：");
L = push(L, "  一次重复内部的分位数，抽样单位是该营业日的顾客，描述这一天里等待的高低，不是置信区间。");
L = push(L, "  comparison.csv 里的 ci95_* 是各次重复日汇总指标的均值区间。抽样单位是一次重复。正态近似系数 1.96，不是 t 区间，也不是把全部顾客合在一起后的区间。");
L = push(L, "");
L = push(L, sprintf("下面这一次是基准情景、种子 %.0f 的固定 %g 人方案，只描述这一天的顾客。", ...
    p.base_seed + base_row * 100000 + 1, p.fixed_staff));
L = push(L, sprintf("  顾客 %g 人，平均等待 %.3f min，第 50 百分位 %.3f min，第 90 百分位 %.3f min，最大等待 %.3f min。", ...
    snap.n, snap.mean_wait, snap.p50, snap.p90, snap.max_wait));
L = push(L, sprintf("  等待不超过 %.4g min 的比例 %.3f，最大队列 %g 人，系统清空时刻 %.3f min。", ...
    p.wait_threshold_min, snap.level, snap.max_queue, snap.clear_time));
L = push(L, "  这些分位数不是多次运行的不确定性。");
L = push(L, "");
base = tbl(tbl.scenario == sens.scenario(base_row), :);
fixed = base(base.staff == p.fixed_staff, :);
L = push(L, "基准情景各人员方案。下面的等待和比例都是重复均值：");
for k = 1:height(base)
    L = push(L, sprintf(['  %g 人，成本 %.0f yuan：日平均等待 %.3f min（区间 %.3f 到 %.3f），' ...
    '日第 90 百分位 %.3f min（区间 %.3f 到 %.3f），阈值内比例 %.3f（区间 %.3f 到 %.3f），' ...
    '利用率 %.3f，关门后平均清空时间 %.3f min。'], ...
    base.staff(k), base.cost_yuan(k), ...
    base.mean_of_daily_mean_wait_min(k), base.ci95_low_daily_mean_wait(k), base.ci95_high_daily_mean_wait(k), ...
    base.mean_of_daily_p90_wait_min(k), base.ci95_low_daily_p90_wait(k), base.ci95_high_daily_p90_wait(k), ...
    base.mean_of_daily_service_level(k), base.ci95_low_daily_service_level(k), base.ci95_high_daily_service_level(k), ...
    base.mean_of_daily_utilization(k), base.mean_of_daily_overtime_min(k)));
end
L = push(L, "");
L = push(L, sprintf("固定 %g 人的重复均值：平均等待 %.3f min，第 90 百分位 %.3f min，阈值内比例 %.3f。", ...
    p.fixed_staff, fixed.mean_of_daily_mean_wait_min, fixed.mean_of_daily_p90_wait_min, ...
    fixed.mean_of_daily_service_level));
L = push(L, "平均等待把等待较短的顾客和等待很长的顾客合在一起。固定方案这一行里，第 90 百分位明显高于平均，阈值内的比例也更直接地露出拥堵。只引用平均等待会把这部分风险摊掉。");
L = push(L, "");
L = push(L, sprintf("建议规则（只用于这张表）：在列出的人数里，取日第 90 百分位等待的重复均值不超过 %.4g min、且阈值内比例的重复均值不低于 %.4g 的最小人数。规则比较的是重复均值，不是区间上界。", ...
    p.p90_target_min, p.service_level_target));
for s = 1:height(rec)
    if rec.meets_rule(s)
        decision = sprintf("最小满足规则的人数 = %g。", rec.recommended_staff(s));
    else
        decision = "列出的人数里没有同时满足两条规则的方案。";
    end
    L = push(L, "  " + rec.label(s) + "（到达间隔因子 " + sens.interarrival_factor(s) + ...
        "，服务时间因子 " + sens.service_factor(s) + "）：" + decision);
end
L = push(L, "到达更密或服务更慢时，满足同一规则的人数可以变多。这只说明这些合成因子下的变化，不是普遍最优配置。");
L = push(L, sprintf("队列图用基准情景同一次重复，比较 %g 人与 %g 人。它不是置信带。", ...
    p.fixed_staff, plot_staff));
L = push(L, "");
L = push(L, "MATLAB：" + string(version));
L = push(L, "运行时间：" + string(datetime("now", "Format", "yyyy-MM-dd HH:mm:ss")));
L = push(L, "依赖：MATLAB 本体。指数随机数用 rand 的逆变换，不用统计工具箱。");
L = push(L, "产物：output/comparison.csv，output/recommendation.csv，output/queue_length.png，output/queue_length.pdf，output/cost_service.png，output/cost_service.pdf，output/run_summary.txt");
text = strjoin(string(L), newline);
end

function L = push(L, text)
L{end + 1, 1} = string(text);
end

function write_text(path, text)
fid = fopen(path, "w", "n", "UTF-8");
if fid < 0
    error("run_queue_staffing:Output", "无法写入 %s", path);
end
cleaner = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid, "%s\n", text);
end
