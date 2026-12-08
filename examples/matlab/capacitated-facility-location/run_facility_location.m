%RUN_FACILITY_LOCATION 求解一份合成数据上的容量约束选址。
%
% 在本目录运行：
%   run_facility_location
%
% 决策（文件行序就是下标）：
%   y_i      是否启用设施 i，0 或 1
%   q_ij     设施 i 供给客户 j 的数量，tonne
%
% 最小化，单位 yuan：
%   sum_i fixed_i * y_i + sum_ij cost_ij * q_ij
%
% 需求：每个客户的进货之和等于需求。
% 容量：每个设施的出货之和不超过容量。容量行不乘 y。
% 联动：q_ij <= demand_j * y_i。系数就是该客户需求，不是另取的大数。
%
% 输入是合成演示数据。exitflag 不是 1，或独立复核未通过时，不把结果写成最优。

if exist("intlinprog", "file") == 0
    error("run_facility_location:MissingSolver", ...
        "需要 Optimization Toolbox 中的 intlinprog。当前 MATLAB 找不到该函数。本示例没有其他求解路线。");
end

example_dir = fileparts(mfilename("fullpath"));
out_dir = fullfile(example_dir, "output");
inst = read_instance(example_dir);
model = build_model(inst);

tol.tonne = 1e-5;
tol.bound = 1e-8;
tol.yuan = 1e-4;
tol.dominance_yuan = 1e-3;
options = optimoptions("intlinprog", "Display", "final");
tol.binary = option_value(options, "IntegerTolerance", 1e-5);

base = construct_baseline(inst);
base_audit = audit_point(inst, base.y, base.q, tol);
base_x = pack_decision(base.y, base.q, inst.m, inst.n);
base_resid = model_residual(model, base_x);
if base_audit.passed && ~residual_within(base_resid, tol)
    error("run_facility_location:Model", ...
        "可行基线没有满足同一组约束矩阵。基线或模型矩阵有误。");
end

[x, fval, exitflag, output] = intlinprog( ...
    model.f, model.intcon, model.A, model.b, model.Aeq, model.beq, ...
    model.lb, model.ub, options);

solver = unpack_solver(inst, x, fval, exitflag, output, tol);
if exitflag == 1 && solver.verified && base_audit.passed && ...
        solver.audit.objective > base_audit.objective + tol.dominance_yuan
    dominance_ok = false;
else
    dominance_ok = true;
end

if ~isfolder(out_dir)
    mkdir(out_dir);
end
write_decision_tables(out_dir, "baseline", inst, base.y, base.q, tol.binary);
if solver.has_x
    write_decision_tables(out_dir, "milp", inst, solver.y, solver.q, tol.binary);
end
write_comparison(out_dir, base_audit, solver);
save_cost_figure(fullfile(out_dir, "cost_comparison"), base_audit, solver);

summary = build_summary(inst, model, tol, options, base, base_audit, base_resid, ...
    solver, dominance_ok);
write_text(fullfile(out_dir, "run_summary.txt"), summary);
disp(summary);

if ~dominance_ok
    error("run_facility_location:Dominance", ...
        "exitflag = 1 的目标高于同一模型的可行基线。结果已写入 output，但该最优性报告与基线矛盾。");
end

function inst = read_instance(example_dir)
in_dir = fullfile(example_dir, "inputs");
fac = read_csv(fullfile(in_dir, "facilities.csv"));
cus = read_csv(fullfile(in_dir, "customers.csv"));
cost_tbl = read_csv(fullfile(in_dir, "transport_cost_yuan_per_tonne.csv"));
require_columns(fac, ["facility_id", "capacity_tonne", "fixed_cost_yuan"]);
require_columns(cus, ["customer_id", "demand_tonne"]);

inst.facility_id = strtrim(string(fac.facility_id));
inst.capacity = double(fac.capacity_tonne);
inst.fixed_cost = double(fac.fixed_cost_yuan);
inst.customer_id = strtrim(string(cus.customer_id));
inst.demand = double(cus.demand_tonne);
inst.m = numel(inst.facility_id);
inst.n = numel(inst.customer_id);
if inst.m < 1 || inst.n < 1
    error("run_facility_location:Input", "至少需要 1 个设施和 1 个客户。");
end
if numel(unique(inst.facility_id)) ~= inst.m
    error("run_facility_location:Input", "facility_id 不能重复。");
end
if numel(unique(inst.customer_id)) ~= inst.n
    error("run_facility_location:Input", "customer_id 不能重复。");
end
must_finite(inst.capacity, "capacity_tonne");
must_finite(inst.fixed_cost, "fixed_cost_yuan");
must_finite(inst.demand, "demand_tonne");
if any(inst.capacity <= 0)
    error("run_facility_location:Input", "capacity_tonne 必须全部为正。基线要用固定成本除以容量。");
end
if any(inst.demand <= 0)
    error("run_facility_location:Input", "demand_tonne 必须全部为正。");
end
if any(inst.fixed_cost < 0)
    error("run_facility_location:Input", "fixed_cost_yuan 不能为负。");
end

headers = string(cost_tbl.Properties.VariableNames);
row_id = strtrim(string(cost_tbl.facility_id));
if numel(headers) ~= inst.n + 1 || headers(1) ~= "facility_id"
    error("run_facility_location:Input", ...
        "运输成本表第一列必须是 facility_id，后面每列对应一个客户。");
end
if ~isequal(reshape(headers(2:end), [], 1), inst.customer_id(:))
    error("run_facility_location:Input", ...
        "运输成本表的客户列必须与 customers.csv 的 customer_id 顺序一致。");
end
if ~isequal(row_id(:), inst.facility_id(:))
    error("run_facility_location:Input", ...
        "运输成本表的设施行必须与 facilities.csv 的 facility_id 顺序一致。");
end
inst.cost = double(cost_tbl{:, 2:end});
if ~isequal(size(inst.cost), [inst.m, inst.n]) || any(~isfinite(inst.cost), "all")
    error("run_facility_location:Input", "运输成本必须是有限的 %d x %d 数值矩阵。", inst.m, inst.n);
end
if any(inst.cost(:) < 0)
    error("run_facility_location:Input", "运输成本不能为负。");
end
end

function model = build_model(inst)
m = inst.m;
n = inst.n;
nvar = m + m * n;
f = zeros(nvar, 1);
f(1:m) = inst.fixed_cost(:);
for i = 1:m
    for j = 1:n
        f(q_index(i, j, m, n)) = inst.cost(i, j);
    end
end

% 需求等式：每个客户收到的运量之和等于需求。
Aeq = zeros(n, nvar);
beq = inst.demand(:);
for j = 1:n
    for i = 1:m
        Aeq(j, q_index(i, j, m, n)) = 1;
    end
end

% 容量与联动分开写入。容量不乘启用变量。
n_ineq = m + m * n;
A = zeros(n_ineq, nvar);
b = zeros(n_ineq, 1);
row = 0;
for i = 1:m
    row = row + 1;
    for j = 1:n
        A(row, q_index(i, j, m, n)) = 1;
    end
    b(row) = inst.capacity(i);
end
for i = 1:m
    for j = 1:n
        row = row + 1;
        A(row, q_index(i, j, m, n)) = 1;
        A(row, i) = -inst.demand(j);
        b(row) = 0;
    end
end

lb = zeros(nvar, 1);
ub = inf(nvar, 1);
ub(1:m) = 1;
for i = 1:m
    for j = 1:n
        ub(q_index(i, j, m, n)) = inst.demand(j);
    end
end

model.f = f;
model.intcon = (1:m).';
model.A = A;
model.b = b;
model.Aeq = Aeq;
model.beq = beq;
model.lb = lb;
model.ub = ub;
model.nvar = nvar;
model.n_capacity = m;
model.n_linking = m * n;
end

function base = construct_baseline(inst)
m = inst.m;
n = inst.n;
score = inst.fixed_cost(:) ./ inst.capacity(:);
rank = [score, (1:m).'];
[~, order] = sortrows(rank, [1, 2]);

y = zeros(m, 1);
covered = 0;
total_demand = sum(inst.demand);
for p = 1:m
    i = order(p);
    y(i) = 1;
    covered = covered + inst.capacity(i);
    if covered >= total_demand
        break
    end
end

q = zeros(m, n);
cap_left = inst.capacity(:) .* y;
dem_left = inst.demand(:);
arcs = zeros(0, 3);
for i = 1:m
    if y(i) == 0
        continue
    end
    for j = 1:n
        arcs(end + 1, :) = [inst.cost(i, j), i, j]; %#ok<AGROW>
    end
end
arcs = sortrows(arcs, [1, 2, 3]);
for r = 1:size(arcs, 1)
    i = arcs(r, 2);
    j = arcs(r, 3);
    ship = min(cap_left(i), dem_left(j));
    q(i, j) = ship;
    cap_left(i) = cap_left(i) - ship;
    dem_left(j) = dem_left(j) - ship;
end

base.y = y;
base.q = q;
base.order = order;
base.score = score;
base.unmet = dem_left;
end

function result = audit_point(inst, y, q, tol)
demand_resid = abs(sum(q, 1).' - inst.demand(:));
capacity_over = max(0, sum(q, 2) - inst.capacity(:));
linking_over = max(0, q - inst.demand(:).' .* y(:));
q_neg = max(0, -q(:));
y_low = max(0, -y(:));
y_high = max(0, y(:) - 1);
y_dist = min(abs(y(:)), abs(y(:) - 1));

result.demand_resid_max = max(demand_resid);
result.capacity_over_max = max(capacity_over);
result.linking_over_max = max(linking_over(:));
result.negative_shipment = max(q_neg);
result.y_below = max(y_low);
result.y_above = max(y_high);
result.integrality_gap = max(y_dist);
result.fixed_cost = sum(inst.fixed_cost(:) .* y(:));
result.transport_cost = sum(inst.cost .* q, "all");
result.objective = result.fixed_cost + result.transport_cost;
result.passed = result.demand_resid_max <= tol.tonne && ...
    result.capacity_over_max <= tol.tonne && ...
    result.linking_over_max <= tol.tonne && ...
    result.negative_shipment <= tol.tonne && ...
    result.y_below <= tol.bound && ...
    result.y_above <= tol.bound && ...
    result.integrality_gap <= tol.binary;
end

function solver = unpack_solver(inst, x, fval, exitflag, output, tol)
solver.exitflag = exitflag;
solver.fval = fval;
solver.output = output;
solver.has_x = ~isempty(x);
solver.verified = false;
solver.objective_gap = NaN;
if ~solver.has_x
    solver.y = [];
    solver.q = [];
    solver.audit = empty_audit();
    return
end
[solver.y, solver.q] = unpack_decision(x, inst.m, inst.n);
solver.audit = audit_point(inst, solver.y, solver.q, tol);
if ~isempty(fval) && isscalar(fval)
    solver.objective_gap = abs(fval - solver.audit.objective);
end
solver.verified = solver.audit.passed && solver.objective_gap <= tol.yuan;
end

function audit = empty_audit()
audit.demand_resid_max = NaN;
audit.capacity_over_max = NaN;
audit.linking_over_max = NaN;
audit.negative_shipment = NaN;
audit.y_below = NaN;
audit.y_above = NaN;
audit.integrality_gap = NaN;
audit.fixed_cost = NaN;
audit.transport_cost = NaN;
audit.objective = NaN;
audit.passed = false;
end

function k = q_index(i, j, m, n)
k = m + (i - 1) * n + j;
end

function x = pack_decision(y, q, m, n)
x = zeros(m + m * n, 1);
x(1:m) = y(:);
for i = 1:m
    for j = 1:n
        x(q_index(i, j, m, n)) = q(i, j);
    end
end
end

function [y, q] = unpack_decision(x, m, n)
y = x(1:m);
q = zeros(m, n);
for i = 1:m
    for j = 1:n
        q(i, j) = x(q_index(i, j, m, n));
    end
end
end

function resid = model_residual(model, x)
resid.equality = max(abs(model.Aeq * x - model.beq));
resid.inequality = max([0; model.A * x - model.b]);
resid.lower = max([0; model.lb - x]);
resid.upper = max([0; x - model.ub]);
end

function ok = residual_within(resid, tol)
ok = resid.equality <= tol.tonne && resid.inequality <= tol.tonne && ...
    resid.lower <= tol.bound && resid.upper <= tol.bound;
end

function write_decision_tables(out_dir, prefix, inst, y, q, binary_tol)
open_flag = nan(inst.m, 1);
y = y(:);
y_dist = min(abs(y), abs(y - 1));
if max(y_dist) <= binary_tol
    open_flag = zeros(numel(y), 1);
    open_flag(abs(y - 1) <= abs(y)) = 1;
end
shipped = sum(q, 2);
fac = table(inst.facility_id(:), y(:), open_flag, inst.capacity(:), shipped, ...
    inst.fixed_cost(:), inst.fixed_cost(:) .* y(:), ...
    'VariableNames', {'facility_id', 'y_raw', 'open_rounded', 'capacity_tonne', ...
    'shipped_tonne', 'fixed_cost_yuan', 'fixed_cost_charged_yuan'});
writetable(fac, fullfile(out_dir, prefix + "_facilities.csv"));

n_row = inst.m * inst.n;
facility_id = strings(n_row, 1);
customer_id = strings(n_row, 1);
shipment = zeros(n_row, 1);
unit_cost = zeros(n_row, 1);
row = 0;
for i = 1:inst.m
    for j = 1:inst.n
        row = row + 1;
        facility_id(row) = inst.facility_id(i);
        customer_id(row) = inst.customer_id(j);
        shipment(row) = q(i, j);
        unit_cost(row) = inst.cost(i, j);
    end
end
alloc = table(facility_id, customer_id, shipment, unit_cost, shipment .* unit_cost, ...
    'VariableNames', {'facility_id', 'customer_id', 'shipment_tonne', ...
    'unit_cost_yuan_per_tonne', 'transport_cost_yuan'});
writetable(alloc, fullfile(out_dir, prefix + "_allocation.csv"));
end

function write_comparison(out_dir, base_audit, solver)
method = ["baseline"; "intlinprog"];
feasible = [base_audit.passed; solver.verified];
objective = [base_audit.objective; solver_objective(solver)];
fixed_cost = [base_audit.fixed_cost; solver_fixed(solver)];
transport_cost = [base_audit.transport_cost; solver_transport(solver)];
solver_exitflag = [NaN; solver.exitflag];
comparison = table(method, feasible, objective, fixed_cost, transport_cost, solver_exitflag, ...
    'VariableNames', {'method', 'feasible', 'objective_yuan', 'fixed_cost_yuan', ...
    'transport_cost_yuan', 'solver_exitflag'});
writetable(comparison, fullfile(out_dir, "objective_comparison.csv"));
end

function value = solver_objective(solver)
if solver.has_x
    value = solver.audit.objective;
else
    value = NaN;
end
end

function value = solver_fixed(solver)
if solver.has_x
    value = solver.audit.fixed_cost;
else
    value = NaN;
end
end

function value = solver_transport(solver)
if solver.has_x
    value = solver.audit.transport_cost;
else
    value = NaN;
end
end

function save_cost_figure(out_base, base_audit, solver)
labels = strings(0, 1);
values = zeros(0, 1);
if base_audit.passed
    labels(end + 1) = "可行基线";
    values(end + 1) = base_audit.objective;
end
if solver.verified
    labels(end + 1) = "intlinprog，exitflag=" + string(solver.exitflag);
    values(end + 1) = solver.audit.objective;
end
if isempty(values)
    return
end

palette = [103, 115, 125; 40, 103, 158] / 255;
fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 12, 8]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 10);
ax = axes(fig);
bar_plot = bar(ax, values, 0.62);
bar_plot.FaceColor = "flat";
bar_plot.CData = palette(1:numel(values), :);
set(ax, "XTick", 1:numel(values), "XTickLabel", cellstr(labels), ...
    "TickLabelInterpreter", "none");
ylabel(ax, "目标值 / yuan", "Interpreter", "none");
title(ax, "合成数据：可行点的目标值", "Interpreter", "none");
box(ax, "off");
grid(ax, "on");
ax.XGrid = "off";
ax.GridAlpha = 0.15;
top = max(values);
if top <= 0
    top = 1;
end
ylim(ax, [0, top * 1.18]);
for k = 1:numel(values)
    text(ax, k, values(k), sprintf(" %.2f", values(k)), ...
        "HorizontalAlignment", "center", "VerticalAlignment", "bottom", ...
        "Interpreter", "none");
end
exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function summary = build_summary(inst, model, tol, options, base, base_audit, ...
    base_resid, solver, dominance_ok)
L = strings(0, 1);
L(end + 1) = "容量约束选址示例运行记录";
L(end + 1) = "数据性质：inputs 中的数字是合成演示数据，不是实测、报价或企业数据。";
L(end + 1) = "单位：运量为 tonne，固定成本为 yuan，单位运费为 yuan/tonne，目标为 yuan。脚本不换算单位。";
L(end + 1) = "";
L(end + 1) = "集合：";
L(end + 1) = "  设施 " + strjoin(inst.facility_id, ", ") + "，下标按 facilities.csv 的行序。";
L(end + 1) = "  客户 " + strjoin(inst.customer_id, ", ") + "，下标按 customers.csv 的行序。";
L(end + 1) = sprintf("  总需求 = %.8g tonne，总容量 = %.8g tonne。", ...
    sum(inst.demand), sum(inst.capacity));
L(end + 1) = "";
L(end + 1) = "变量顺序：x = [y_1..y_m, q_11..q_1n, q_21..q_2n, ...]。q 按设施分段，段内按客户顺序。";
L(end + 1) = sprintf("  变量 %d 个，其中 0-1 变量 %d 个，连续运量 %d 个。", ...
    model.nvar, inst.m, inst.m * inst.n);
L(end + 1) = "目标：最小化固定成本与运输成本之和。";
L(end + 1) = sprintf("约束：需求等式 %d 条，容量不等式 %d 条，联动不等式 %d 条。", ...
    inst.n, model.n_capacity, model.n_linking);
L(end + 1) = "联动写成 q_ij - demand_j * y_i <= 0。demand_j 是这条约束的系数，因为运量不能超过该客户的需求。";
L(end + 1) = "容量写成 sum_j q_ij <= capacity_i，不乘 y_i。设施关闭时由联动把运量压到 0。";
L(end + 1) = "另外把每个 q_ij 的上界设为 demand_j。y_i 的界是 0 和 1。";
L(end + 1) = "";
L(end + 1) = "可行基线：";
L(end + 1) = "  按 fixed_cost/capacity 从低到高启用，比值相同则文件中更靠前的设施优先。";
L(end + 1) = "  启用到累计容量不小于总需求为止。然后只在已启用设施上，按单位运费从低到高分配。";
L(end + 1) = "  运费相同则设施下标优先，再比客户下标。分配量取剩余容量和剩余需求的较小值。";
L(end + 1) = "  考虑顺序：";
for p = 1:inst.m
    i = base.order(p);
    L(end + 1) = sprintf("    %s  比值 = %.8g yuan/tonne  容量 = %.8g  固定成本 = %.8g  启用 = %.0f", ...
        inst.facility_id(i), base.score(i), inst.capacity(i), inst.fixed_cost(i), base.y(i));
end
L(end + 1) = "  " + pass_text(base_audit.passed);
L = append_lines(L, audit_lines("  ", base_audit));
L(end + 1) = "  正运量（只列出大于 1e-8 tonne 的记录，更小的数值仍留在 csv 原始列）：";
L(end + 1) = shipment_block(inst, base.q, 1e-8);
L(end + 1) = sprintf("  同一约束矩阵上的最大违反：等式 %.3e，不等式 %.3e，下界 %.3e，上界 %.3e。", ...
    base_resid.equality, base_resid.inequality, base_resid.lower, base_resid.upper);
L(end + 1) = "";
L(end + 1) = "intlinprog：";
L(end + 1) = "  " + exitflag_text(solver.exitflag);
L(end + 1) = "  求解器原文：";
if isstruct(solver.output) && isfield(solver.output, "message")
    L(end + 1) = "  " + strrep(string(solver.output.message), newline, newline + "  ");
else
    L(end + 1) = "  求解器输出未提供 message。";
end
L(end + 1) = "  " + format_output_field(solver.output, "relativegap");
L(end + 1) = "  relativegap 使用求解器自己的定义 (U-L)/abs(U)。脚本不另算相对间隙。";
L(end + 1) = "  " + format_output_field(solver.output, "absolutegap");
L(end + 1) = "  " + format_output_field(solver.output, "numnodes");
L(end + 1) = "  " + format_output_field(solver.output, "numfeaspoints");
L(end + 1) = "  " + format_output_field(solver.output, "constrviolation");
L(end + 1) = sprintf("  选项：RelativeGapTolerance = %.6g，AbsoluteGapTolerance = %.6g，ConstraintTolerance = %.6g，IntegerTolerance = %.6g。", ...
    option_value(options, "RelativeGapTolerance", NaN), ...
    option_value(options, "AbsoluteGapTolerance", NaN), ...
    option_value(options, "ConstraintTolerance", NaN), ...
    option_value(options, "IntegerTolerance", NaN));
L(end + 1) = sprintf("  独立复核容差：运量 %.3e tonne，变量界 %.3e，0-1 间隙 %.3e，目标重算 %.3e yuan。", ...
    tol.tonne, tol.bound, tol.binary, tol.yuan);
if solver.has_x
    L(end + 1) = "  " + pass_text(solver.verified);
    L = append_lines(L, audit_lines("  ", solver.audit));
    if ~isnan(solver.objective_gap)
        L(end + 1) = sprintf("  fval = %.8f，按 y 和 q 重算的目标 = %.8f，绝对差 = %.3e yuan。", ...
            solver.fval, solver.audit.objective, solver.objective_gap);
    end
    L(end + 1) = "  正运量（只列出大于 1e-8 tonne 的记录，更小的数值仍留在 csv 原始列）：";
    L(end + 1) = shipment_block(inst, solver.q, 1e-8);
else
    L(end + 1) = "  求解器没有返回决策向量。";
end
L(end + 1) = "";
L(end + 1) = comparison_text(base_audit, solver);
if ~dominance_ok
    L(end + 1) = "exitflag = 1 的重算目标高于可行基线，最优性报告与基线矛盾。";
end
L(end + 1) = "";
L(end + 1) = "MATLAB：" + string(version);
L(end + 1) = "运行时间：" + string(datetime("now", "Format", "yyyy-MM-dd HH:mm:ss"));
L(end + 1) = "依赖：Optimization Toolbox 的 intlinprog。没有调用其他求解器。";
L(end + 1) = "产物：output/baseline_facilities.csv，output/baseline_allocation.csv，output/milp_facilities.csv，output/milp_allocation.csv，output/objective_comparison.csv，output/cost_comparison.png，output/cost_comparison.pdf，output/run_summary.txt";
summary = strjoin(L, newline);
end

function L = append_lines(L, extra)
extra = string(extra);
extra = extra(:);
for k = 1:numel(extra)
    L(end + 1) = extra(k); %#ok<AGROW>
end
end

function lines = audit_lines(indent, audit)
lines = [
    indent + sprintf("固定成本 = %.8f yuan，运输成本 = %.8f yuan，目标 = %.8f yuan。", ...
        audit.fixed_cost, audit.transport_cost, audit.objective)
    indent + sprintf("最大需求残差 = %.3e tonne，最大容量超出 = %.3e tonne，最大联动超出 = %.3e tonne。", ...
        audit.demand_resid_max, audit.capacity_over_max, audit.linking_over_max)
    indent + sprintf("负运量 = %.3e，y 低于 0 = %.3e，y 高于 1 = %.3e，y 到 {0,1} 的距离 = %.3e。", ...
        audit.negative_shipment, audit.y_below, audit.y_above, audit.integrality_gap)
    ];
end

function text = shipment_block(inst, q, cutoff)
lines = strings(0, 1);
for i = 1:inst.m
    for j = 1:inst.n
        if q(i, j) > cutoff
            lines(end + 1) = "  " + sprintf("%s -> %s：%.8g tonne，单位运费 %.8g，运费 %.8g yuan", ...
                inst.facility_id(i), inst.customer_id(j), q(i, j), inst.cost(i, j), ...
                inst.cost(i, j) * q(i, j)); %#ok<AGROW>
        end
    end
end
if isempty(lines)
    text = "  （没有高于阈值的运量）";
else
    text = strjoin(lines, newline);
end
end

function text = comparison_text(base_audit, solver)
if base_audit.passed && solver.verified
    delta = base_audit.objective - solver.audit.objective;
    text = sprintf("基线目标 %.8f yuan，求解器当前点目标 %.8f yuan，差值（基线减当前点）%.8f yuan。", ...
        base_audit.objective, solver.audit.objective, delta);
    if solver.exitflag == 1
        text = text + " exitflag = 1，并且该点通过了需求、容量、联动、整数性和目标重算复核。在这份合成模型和上述容差下，intlinprog 报告该点已证明最优。复核本身不证明最优。这个结论只属于本文件里的模型。";
    else
        text = text + " 差值只说明两个可行点的目标不同。exitflag 不是 1，不把当前点写成最优解。";
    end
elseif solver.verified
    text = "基线不可行，因此不计算相对基线的差值。求解器当前点通过了复核。";
    if solver.exitflag ~= 1
        text = text + " exitflag 不是 1，不把当前点写成最优解。";
    end
elseif base_audit.passed
    text = "基线可行。求解器没有给出通过复核的点，因此不计算改进，也不称最优。";
else
    text = "基线和求解器都没有给出通过复核的点。";
end
end

function text = pass_text(passed)
if passed
    text = "复核：通过";
else
    text = "复核：未通过";
end
end

function text = exitflag_text(flag)
switch flag
    case 1
        text = "exitflag = 1：求解器报告在容差内收敛到解。";
    case 2
        text = "exitflag = 2：求解器提前停止，存在整数可行点。未证明最优。";
    case 3
        text = "exitflag = 3：点满足相对约束容差，但不满足绝对约束容差。未证明最优。";
    case 0
        text = "exitflag = 0：求解器提前停止，没有整数可行点。";
    case -1
        text = "exitflag = -1：被输出函数或绘图函数停止。";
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
    text = name + "：求解器有此字段，但不是标量数值，摘要不改写它。";
end
end

function value = option_value(options, name, fallback)
if isprop(options, name)
    value = options.(name);
else
    value = fallback;
end
end

function tbl = read_csv(path)
if ~isfile(path)
    error("run_facility_location:Input", "找不到示例输入：%s", path);
end
tbl = readtable(path, "TextType", "string", "VariableNamingRule", "preserve");
end

function require_columns(tbl, names)
actual = string(tbl.Properties.VariableNames);
missing = names(~ismember(names, actual));
if ~isempty(missing)
    error("run_facility_location:Input", "缺少列：%s", strjoin(missing, ", "));
end
end

function must_finite(values, name)
if ~isnumeric(values) || any(~isfinite(values(:)))
    error("run_facility_location:Input", "%s 必须全部是有限数值。", name);
end
end

function write_text(path, text)
fid = fopen(path, "w", "n", "UTF-8");
if fid < 0
    error("run_facility_location:Output", "无法写入 %s", path);
end
cleaner = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid, "%s\n", text);
end
