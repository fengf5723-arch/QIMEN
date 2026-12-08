%RUN_JOB_SHOP_SCHEDULE 求解一份小规模作业车间排程，并与列表规则比较。
%
% 在本目录运行：
%   run_job_shop_schedule
%
% 最小化最大完工时间。工序不可中断，同一机器同时只加工一道工序。
% 作业内部按 step 从小到大。Big-M 取全部工序时间之和。

if exist("intlinprog", "file") == 0
    error("run_job_shop_schedule:MissingSolver", ...
        "需要 Optimization Toolbox 中的 intlinprog。");
end

example_dir = fileparts(mfilename("fullpath"));
out_dir = fullfile(example_dir, "output");
ops = read_operations(example_dir);
model = build_model(ops);
baseline = dispatch_earliest_spt(ops);
base_audit = audit_schedule(ops, baseline.start, 1e-6);
if ~base_audit.passed
    error("run_job_shop_schedule:Baseline", "列表规则没有排出可行时刻表。");
end

options = optimoptions("intlinprog", "Display", "final", "MaxTime", 30);
[x, fval, exitflag, output] = intlinprog( ...
    model.f, model.intcon, model.A, model.b, [], [], model.lb, model.ub, options);

solver = unpack_solver(ops, model, x, fval, exitflag, output);
verified = solver.has_x && solver.audit.passed && solver.integer_ok && ...
    solver.objective_gap <= 1e-4;
dominance_ok = true;
if exitflag == 1 && verified && solver.audit.makespan > base_audit.makespan + 1e-3
    dominance_ok = false;
end

if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_schedule(out_dir, "baseline_schedule.csv", ops, baseline.start);
if solver.has_x
    write_schedule(out_dir, "milp_schedule.csv", ops, solver.start);
end
save_gantt(fullfile(out_dir, "gantt"), ops, baseline.start, solver);
summary = build_summary(ops, model, options, baseline, base_audit, solver, ...
    verified, dominance_ok);
write_text(fullfile(out_dir, "run_summary.txt"), summary);
disp(summary);

if ~dominance_ok
    error("run_job_shop_schedule:Dominance", ...
        "exitflag = 1 的完工时间长于可行列表规则。结果已写入 output。");
end

function ops = read_operations(example_dir)
ops = readtable(fullfile(example_dir, "inputs", "operations.csv"), ...
    "TextType", "string", "VariableNamingRule", "preserve");
need = ["job", "step", "machine", "duration"];
if ~all(ismember(need, string(ops.Properties.VariableNames)))
    error("run_job_shop_schedule:Input", "operations.csv 需要 job、step、machine、duration。");
end
ops.job = strtrim(ops.job);
ops.machine = strtrim(ops.machine);
if any(ops.duration <= 0) || any(~isfinite(ops.duration))
    error("run_job_shop_schedule:Input", "duration 必须是正的有限数值。");
end
if any(ops.step ~= floor(ops.step))
    error("run_job_shop_schedule:Input", "step 必须是整数。");
end
ops = sortrows(ops, ["job", "step"]);
jobs = unique(ops.job, "stable");
for j = 1:numel(jobs)
    steps = ops.step(ops.job == jobs(j));
    if ~isequal(steps(:), (1:numel(steps)).')
        error("run_job_shop_schedule:Input", ...
            "作业 %s 的 step 必须是从 1 开始的连续整数。", jobs(j));
    end
end
end

function model = build_model(ops)
n = height(ops);
jobs = unique(ops.job, "stable");
machines = unique(ops.machine, "stable");
pairs = machine_pairs(ops, machines);
n_bin = size(pairs, 1);
nvar = n + 1 + n_bin;
cmax_index = n + 1;
horizon = sum(ops.duration);
big_m = horizon;

f = zeros(nvar, 1);
f(cmax_index) = 1;
lb = zeros(nvar, 1);
ub = ones(nvar, 1);
ub(1:n) = horizon - ops.duration;
ub(cmax_index) = horizon;
job_load = zeros(numel(jobs), 1);
for j = 1:numel(jobs)
    job_load(j) = sum(ops.duration(ops.job == jobs(j)));
end
machine_load = zeros(numel(machines), 1);
for m = 1:numel(machines)
    machine_load(m) = sum(ops.duration(ops.machine == machines(m)));
end
lb(cmax_index) = max([job_load; machine_load]);

rows = zeros(0, nvar);
rhs = zeros(0, 1);
for j = 1:numel(jobs)
    idx = find(ops.job == jobs(j));
    for k = 1:numel(idx) - 1
        row = zeros(1, nvar);
        row(idx(k)) = 1;
        row(idx(k + 1)) = -1;
        rows(end + 1, :) = row; %#ok<AGROW>
        rhs(end + 1, 1) = -ops.duration(idx(k)); %#ok<AGROW>
    end
end
for k = 1:n
    row = zeros(1, nvar);
    row(k) = 1;
    row(cmax_index) = -1;
    rows(end + 1, :) = row; %#ok<AGROW>
    rhs(end + 1, 1) = -ops.duration(k); %#ok<AGROW>
end
for p = 1:n_bin
    a = pairs(p, 2);
    b = pairs(p, 3);
    y = cmax_index + p;
    row = zeros(1, nvar);
    row(a) = 1;
    row(b) = -1;
    row(y) = big_m;
    rows(end + 1, :) = row; %#ok<AGROW>
    rhs(end + 1, 1) = big_m - ops.duration(a); %#ok<AGROW>
    row = zeros(1, nvar);
    row(b) = 1;
    row(a) = -1;
    row(y) = -big_m;
    rows(end + 1, :) = row; %#ok<AGROW>
    rhs(end + 1, 1) = -ops.duration(b); %#ok<AGROW>
end

model.f = f;
model.intcon = (cmax_index + 1:nvar).';
model.A = rows;
model.b = rhs;
model.lb = lb;
model.ub = ub;
model.n = n;
model.n_bin = n_bin;
model.horizon = horizon;
model.big_m = big_m;
model.cmax_index = cmax_index;
model.pairs = pairs;
model.makespan_lower = lb(cmax_index);
end

function pairs = machine_pairs(ops, machines)
pairs = zeros(0, 3);
for m = 1:numel(machines)
    rows = find(ops.machine == machines(m));
    for i = 1:numel(rows)
        for k = i + 1:numel(rows)
            pairs(end + 1, :) = [m, rows(i), rows(k)]; %#ok<AGROW>
        end
    end
end
end

function baseline = dispatch_earliest_spt(ops)
n = height(ops);
jobs = unique(ops.job, "stable");
machines = unique(ops.machine, "stable");
job_rows = cell(numel(jobs), 1);
next_pos = ones(numel(jobs), 1);
job_release = zeros(numel(jobs), 1);
machine_release = zeros(numel(machines), 1);
start = nan(n, 1);
for j = 1:numel(jobs)
    job_rows{j} = find(ops.job == jobs(j));
end
while any(next_pos <= cellfun(@numel, job_rows))
    best_j = 0;
    best_key = [inf, inf, inf];
    for j = 1:numel(jobs)
        if next_pos(j) > numel(job_rows{j})
            continue
        end
        row = job_rows{j}(next_pos(j));
        machine_index = find(machines == ops.machine(row), 1);
        est = max(job_release(j), machine_release(machine_index));
        key = [est, ops.duration(row), j];
        if key(1) < best_key(1) || (key(1) == best_key(1) && key(2) < best_key(2)) || ...
                (key(1) == best_key(1) && key(2) == best_key(2) && key(3) < best_key(3))
            best_j = j;
            best_key = key;
        end
    end
    row = job_rows{best_j}(next_pos(best_j));
    machine_index = find(machines == ops.machine(row), 1);
    start(row) = best_key(1);
    finish = start(row) + ops.duration(row);
    job_release(best_j) = finish;
    machine_release(machine_index) = finish;
    next_pos(best_j) = next_pos(best_j) + 1;
end
baseline.start = start;
end

function result = audit_schedule(ops, start, tol)
finish = start(:) + ops.duration;
result.makespan = max(finish);
result.start_negative = max(0, max(-start));
prec = 0;
jobs = unique(ops.job, "stable");
for j = 1:numel(jobs)
    idx = find(ops.job == jobs(j));
    for k = 1:numel(idx) - 1
        prec = max(prec, finish(idx(k)) - start(idx(k + 1)));
    end
end
overlap = 0;
machines = unique(ops.machine, "stable");
for m = 1:numel(machines)
    idx = find(ops.machine == machines(m));
    [~, order] = sort(start(idx));
    idx = idx(order);
    for k = 1:numel(idx) - 1
        overlap = max(overlap, finish(idx(k)) - start(idx(k + 1)));
    end
end
result.precedence_violation = max(0, prec);
result.machine_overlap = max(0, overlap);
result.passed = result.start_negative <= tol && ...
    result.precedence_violation <= tol && result.machine_overlap <= tol;
end

function solver = unpack_solver(ops, model, x, fval, exitflag, output)
solver.exitflag = exitflag;
solver.fval = fval;
solver.output = output;
solver.has_x = ~isempty(x);
solver.integer_ok = false;
solver.objective_gap = inf;
solver.start = [];
solver.audit = struct("makespan", nan, "passed", false, ...
    "precedence_violation", nan, "machine_overlap", nan, "start_negative", nan);
if ~solver.has_x
    return
end
solver.start = x(1:model.n);
y = x(model.cmax_index + 1:end);
solver.integer_ok = all(min(abs(y), abs(y - 1)) <= 1e-5);
solver.audit = audit_schedule(ops, solver.start, 1e-5);
if ~isempty(fval) && isscalar(fval)
    solver.objective_gap = abs(fval - solver.audit.makespan);
end
end

function write_schedule(out_dir, file_name, ops, start)
finish = start(:) + ops.duration;
tbl = table(ops.job, ops.step, ops.machine, start(:), finish, ...
    'VariableNames', {'job', 'step', 'machine', 'start', 'finish'});
writetable(tbl, fullfile(out_dir, file_name));
end

function save_gantt(out_base, ops, baseline_start, solver)
fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 16, 12]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 9);
ax1 = subplot(2, 1, 1);
draw_gantt(ax1, ops, baseline_start, "列表规则");
if solver.has_x
    ax2 = subplot(2, 1, 2);
    draw_gantt(ax2, ops, solver.start, "intlinprog，exitflag=" + string(solver.exitflag));
end
exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function draw_gantt(ax, ops, start, panel_title)
jobs = unique(ops.job, "stable");
machines = unique(ops.machine, "stable");
palette = [40, 103, 158; 216, 132, 47; 47, 125, 91; 111, 76, 155; 163, 59, 53] / 255;
colors = palette(mod((1:numel(jobs)) - 1, size(palette, 1)) + 1, :);
hold(ax, "on");
for k = 1:height(ops)
    machine_index = find(machines == ops.machine(k), 1);
    job_index = find(jobs == ops.job(k), 1);
    t0 = start(k);
    t1 = t0 + ops.duration(k);
    y0 = machine_index - 0.32;
    patch(ax, [t0, t1, t1, t0], [y0, y0, y0 + 0.64, y0 + 0.64], ...
        colors(job_index, :), "EdgeColor", [0.2, 0.2, 0.2], "LineWidth", 0.4);
    if ops.duration(k) >= 1
        text(ax, (t0 + t1) / 2, machine_index, ops.job(k), ...
            "HorizontalAlignment", "center", "VerticalAlignment", "middle", ...
            "Interpreter", "none", "FontSize", 8, "Color", "w");
    end
end
hold(ax, "off");
box(ax, "off");
grid(ax, "on");
ax.GridAlpha = 0.15;
ax.YDir = "reverse";
ylim(ax, [0.4, numel(machines) + 0.6]);
set(ax, "YTick", 1:numel(machines), "YTickLabel", cellstr(machines), ...
    "TickLabelInterpreter", "none");
xlabel(ax, "时间", "Interpreter", "none");
title(ax, panel_title, "Interpreter", "none");
end

function summary = build_summary(ops, model, options, baseline, base_audit, solver, verified, dominance_ok)
L = {};
L = push(L, "作业车间排程示例运行记录");
L = push(L, "数据性质：inputs/operations.csv 是演示工序，不是工厂数据。");
L = push(L, sprintf("工序 %d 道，作业 %d 个，机器 %d 台。", ...
    height(ops), numel(unique(ops.job)), numel(unique(ops.machine))));
L = push(L, "目标：最小化最大完工时间。工序开始后不中断。");
L = push(L, "作业约束：后一道工序的开始不早于前一道的完成。step 必须从 1 连续编号。");
L = push(L, "机器约束：同一机器上的两道工序分先后。二元变量 y=1 表示文件排序后下标较小的工序在前。");
L = push(L, sprintf("Big-M = 全部 duration 之和 = %.6g。开始时间上界是该值减去本工序时间。", model.big_m));
L = push(L, sprintf("由作业总时间和机器总负荷得到的完工时间下界 = %.6g。", model.makespan_lower));
L = push(L, sprintf("连续变量 %d 个（含最大完工时间），二元变量 %d 个。", ...
    model.n + 1, model.n_bin));
L = push(L, "每台机器上的二元变量数是该机器工序数的两两组合。工序一多，这个写法就会变大。");
L = push(L, sprintf("intlinprog 的 MaxTime = %.6g 秒。到时停止不等于已证明最优。", options.MaxTime));
L = push(L, "");
L = push(L, "列表规则：在前道工序已完成的工序里，取最早可开始者；并列则取较短工序，再比作业顺序。");
L = push(L, sprintf("列表规则完工时间 = %.6g。工序衔接超出 = %.3e，机器重叠 = %.3e。", ...
    base_audit.makespan, base_audit.precedence_violation, base_audit.machine_overlap));
L = push(L, schedule_lines(ops, baseline.start));
L = push(L, "");
L = push(L, exitflag_text(solver.exitflag));
if isstruct(solver.output) && isfield(solver.output, "message")
    L = push(L, "求解器原文：");
    L = push(L, "  " + strrep(string(solver.output.message), newline, newline + "  "));
end
L = push(L, format_output_field(solver.output, "relativegap"));
L = push(L, "relativegap 使用求解器定义 (U-L)/abs(U)，脚本不另算。");
L = push(L, format_output_field(solver.output, "absolutegap"));
L = push(L, format_output_field(solver.output, "numnodes"));
if solver.has_x
    L = push(L, sprintf("fval = %.6g，由开始时间重算的完工时间 = %.6g，绝对差 = %.3e。", ...
        solver.fval, solver.audit.makespan, solver.objective_gap));
    L = push(L, sprintf("工序衔接超出 = %.3e，机器重叠 = %.3e，二元变量接近 0 或 1：%s。", ...
        solver.audit.precedence_violation, solver.audit.machine_overlap, ...
        yes_no(solver.integer_ok)));
    L = push(L, schedule_lines(ops, solver.start));
else
    L = push(L, "求解器没有返回时刻表。");
end
L = push(L, "");
if verified && base_audit.passed
    L = push(L, sprintf("列表规则 %.6g，求解器当前时刻表 %.6g，差值（规则减当前）%.6g。", ...
        base_audit.makespan, solver.audit.makespan, base_audit.makespan - solver.audit.makespan));
    if solver.exitflag == 1
        L = push(L, "exitflag = 1，且时刻表通过了衔接、机器不重叠和目标重算。在这组工序和上述容差、时间上限内，intlinprog 报告该排程已证明最优。这不是更大车间的结论。");
    else
        L = push(L, "当前时刻表可行，但 exitflag 不是 1。不把它写成最优排程。");
    end
elseif base_audit.passed
    L = push(L, "列表规则可行。求解器没有给出通过复核的时刻表，因此不称最优。");
end
if ~dominance_ok
    L = push(L, "exitflag = 1 的完工时间长于列表规则，最优性报告与规则矛盾。");
end
L = push(L, "");
L = push(L, "MATLAB：" + string(version));
L = push(L, "运行时间：" + string(datetime("now", "Format", "yyyy-MM-dd HH:mm:ss")));
L = push(L, "依赖：Optimization Toolbox 的 intlinprog。");
L = push(L, "产物：output/baseline_schedule.csv，output/milp_schedule.csv，output/gantt.png，output/gantt.pdf，output/run_summary.txt");
summary = strjoin(string(L), newline);
end

function text = schedule_lines(ops, start)
finish = start(:) + ops.duration;
order = sortrows([(1:height(ops)).', start(:), ops.step], [2, 3, 1]);
lines = strings(height(ops), 1);
for k = 1:height(ops)
    row = order(k, 1);
    lines(k) = sprintf("  %s 工序 %d，机器 %s，开始 %.4g，完成 %.4g。", ...
        ops.job(row), ops.step(row), ops.machine(row), start(row), finish(row));
end
text = strjoin(lines, newline);
end

function text = exitflag_text(flag)
switch flag
    case 1
        text = "exitflag = 1：求解器报告在容差内收敛到解。";
    case 2
        text = "exitflag = 2：求解器提前停止，存在整数可行点。未证明最优。";
    case 0
        text = "exitflag = 0：求解器提前停止，没有整数可行点。";
    case -2
        text = "exitflag = -2：没有找到可行点。";
    case -3
        text = "exitflag = -3：根线性规划无界。";
    otherwise
        text = sprintf("exitflag = %d：见求解器原文，这里不另作最优性解释。", flag);
end
end

function text = format_output_field(output, name)
if ~isstruct(output) || ~isfield(output, name) || isempty(output.(name))
    text = name + "：求解器输出未提供";
    return
end
value = output.(name);
if isnumeric(value) && isscalar(value)
    text = sprintf("%s = %.6g", name, value);
else
    text = name + "：求解器有此字段，但不是标量数值。";
end
end

function text = yes_no(flag)
if flag
    text = "是";
else
    text = "否";
end
end

function L = push(L, text)
L{end + 1, 1} = string(text);
end

function write_text(path, text)
fid = fopen(path, "w", "n", "UTF-8");
if fid < 0
    error("run_job_shop_schedule:Output", "无法写入 %s", path);
end
cleaner = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid, "%s\n", text);
end
