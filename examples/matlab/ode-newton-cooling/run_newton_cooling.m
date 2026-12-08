%RUN_NEWTON_COOLING 用 ode45 求解牛顿冷却演示方程，并与解析解核对。
%
% 在本目录运行：
%   run_newton_cooling
%
% 方程（k > 0，T_env 恒定）：
%   dT/dt = -k * (T - T_env)
%   T(0) = T0
% 解析解：
%   T(t) = T_env + (T0 - T_env) * exp(-k * t)
%
% inputs/demo_parameters.csv 中的数字是演示数据，不是实验测量。
% 与解析解一致只说明数值解了这同一个方程。

example_dir = fileparts(mfilename("fullpath"));
param_file = fullfile(example_dir, "inputs", "demo_parameters.csv");
out_dir = fullfile(example_dir, "output");

rel_tol = 1e-8;
abs_tol = 1e-8;
n_grid = 241;
check_tol_C = 1e-4;

params = read_parameters(param_file);
T0 = parameter_value(params, "T0");
T_env = parameter_value(params, "T_env");
k = parameter_value(params, "k");
t_end = parameter_value(params, "t_end");
expect_unit(params, "T0", "degC");
expect_unit(params, "T_env", "degC");
expect_unit(params, "k", "1/min");
expect_unit(params, "t_end", "min");

if k <= 0
    error("run_newton_cooling:Parameter", ...
        "本示例要求冷却系数 k > 0（单位 1/min）。当前 k = %.8g。", k);
end
if t_end <= 0
    error("run_newton_cooling:Parameter", ...
        "积分终点 t_end 必须为正（单位 min）。当前 t_end = %.8g。", t_end);
end

T_exact_0 = cooling_exact(0, T0, T_env, k);
if abs(T_exact_0 - T0) > 1e-12
    error("run_newton_cooling:Exact", "解析解不满足初值 T(0) = T0。");
end

solver_options = odeset("RelTol", rel_tol, "AbsTol", abs_tol);
sol = ode45(@(t, T) cooling_rhs(t, T, k, T_env), [0, t_end], T0, solver_options);

t_row = linspace(0, t_end, n_grid);
T_num = deval(sol, t_row);
T_num = T_num(:);
t = t_row(:);
T_exact = cooling_exact(t, T0, T_env, k);
abs_error = abs(T_num - T_exact);
[max_abs_error, max_at] = max(abs_error);

t_half = log(2) / k;
half_checked = t_half >= 0 && t_half <= t_end;
if half_checked
    T_half_num = deval(sol, t_half);
    T_half_num = T_half_num(1);
    T_half_exact = T_env + 0.5 * (T0 - T_env);
    half_error = abs(T_half_num - T_half_exact);
else
    T_half_num = NaN;
    T_half_exact = NaN;
    half_error = NaN;
end

grid_pass = max_abs_error <= check_tol_C;
half_pass = ~half_checked || half_error <= check_tol_C;
check_passed = grid_pass && half_pass;

if ~isfolder(out_dir)
    mkdir(out_dir);
end

trajectory = table(t, T_num, T_exact, abs_error, ...
    'VariableNames', {'t_min', 'T_ode45_degC', 'T_exact_degC', 'abs_error_degC'});
writetable(trajectory, fullfile(out_dir, "trajectory.csv"));

save_temperature_figure(fullfile(out_dir, "temperature_vs_time"), ...
    t, T_num, T_exact, abs_error, T_env, t_half, T_half_exact, half_checked, check_tol_C);

summary = build_summary(param_file, T0, T_env, k, t_end, rel_tol, abs_tol, ...
    n_grid, check_tol_C, sol, t, T_num, T_exact, max_abs_error, max_at, ...
    t_half, half_checked, T_half_num, T_half_exact, half_error, check_passed);
write_text(fullfile(out_dir, "run_summary.txt"), summary);
disp(summary);

if ~check_passed
    error("run_newton_cooling:Check", ...
        "数值解与解析解的偏差超过 %.3e degC。网格最大绝对误差 = %.3e degC。", ...
        check_tol_C, max_abs_error);
end

function dT = cooling_rhs(~, T, k, T_env)
dT = -k .* (T - T_env);
end

function T = cooling_exact(t, T0, T_env, k)
T = T_env + (T0 - T_env) .* exp(-k .* t);
end

function params = read_parameters(param_file)
if ~isfile(param_file)
    error("run_newton_cooling:Input", "找不到示例输入：%s", param_file);
end
params = readtable(param_file, "TextType", "string", "VariableNamingRule", "preserve");
required = ["parameter", "value", "unit"];
missing = required(~ismember(required, string(params.Properties.VariableNames)));
if ~isempty(missing)
    error("run_newton_cooling:Input", ...
        "示例输入缺少列：%s", strjoin(missing, ", "));
end
params.parameter = strtrim(string(params.parameter));
params.unit = strtrim(string(params.unit));
end

function value = parameter_value(params, name)
match = params.parameter == string(name);
if sum(match) ~= 1
    error("run_newton_cooling:Parameter", "参数 %s 必须恰好出现一次。", name);
end
value = params.value(match);
value = value(1);
if ~isnumeric(value) || ~isscalar(value) || ~isfinite(value)
    error("run_newton_cooling:Parameter", "参数 %s 的 value 必须是有限数值。", name);
end
end

function expect_unit(params, name, unit)
actual = params.unit(params.parameter == string(name));
if ~isscalar(actual) || actual ~= string(unit)
    error("run_newton_cooling:Parameter", ...
        "参数 %s 的单位栏应为 %s。脚本不换算单位。", name, unit);
end
end

function save_temperature_figure(out_base, t, T_num, T_exact, abs_error, ...
    T_env, t_half, T_half_exact, half_checked, check_tol_C)
primary = [40, 103, 158] / 255;
compare = [216, 132, 47] / 255;
neutral = [103, 115, 125] / 255;
threshold = [163, 59, 53] / 255;

fig = figure("Visible", "off", "Color", "w", ...
    "Units", "centimeters", "Position", [1, 1, 16, 13]);
set(fig, "DefaultAxesFontName", "Microsoft YaHei");
set(fig, "DefaultTextFontName", "Microsoft YaHei");
set(fig, "DefaultAxesFontSize", 10);
set(fig, "DefaultTextFontSize", 10);

ax1 = subplot(2, 1, 1);
plot(ax1, t, T_num, "-", "Color", primary, "LineWidth", 1.4, "DisplayName", "ode45");
hold(ax1, "on");
plot(ax1, t, T_exact, "--", "Color", compare, "LineWidth", 1.2, "DisplayName", "解析解");
yline(ax1, T_env, ":", "Color", neutral, "LineWidth", 1.0, "DisplayName", "环境温度");
if half_checked
    plot(ax1, t_half, T_half_exact, "o", "Color", compare, ...
        "MarkerSize", 5, "LineWidth", 1.1, "DisplayName", "半衰期解析值");
end
hold(ax1, "off");
box(ax1, "off");
grid(ax1, "on");
ax1.GridAlpha = 0.15;
xlabel(ax1, "时间 / min", "Interpreter", "none");
ylabel(ax1, "温度 / degC", "Interpreter", "none");
title(ax1, "牛顿冷却演示：数值解与解析解", "Interpreter", "none");
legend(ax1, "Location", "northeast", "Box", "off", "Interpreter", "none");

ax2 = subplot(2, 1, 2);
plot(ax2, t, abs_error, "-", "Color", threshold, "LineWidth", 1.2);
box(ax2, "off");
grid(ax2, "on");
ax2.GridAlpha = 0.15;
xlabel(ax2, "时间 / min", "Interpreter", "none");
ylabel(ax2, "绝对误差 / degC", "Interpreter", "none");
title(ax2, sprintf("绝对误差（纵轴按误差取值；核对阈值 %.0e degC）", check_tol_C), ...
    "Interpreter", "none");

exportgraphics(fig, strcat(out_base, ".png"), "Resolution", 200);
exportgraphics(fig, strcat(out_base, ".pdf"), "ContentType", "vector");
close(fig);
end

function summary = build_summary(param_file, T0, T_env, k, t_end, rel_tol, abs_tol, ...
    n_grid, check_tol_C, sol, t, T_num, T_exact, max_abs_error, max_at, ...
    t_half, half_checked, T_half_num, T_half_exact, half_error, check_passed)

if check_passed
    check_text = "通过";
else
    check_text = "未通过";
end

nsteps = field_or_nan(sol.stats, "nsteps");
nfailed = field_or_nan(sol.stats, "nfailed");
nfevals = field_or_nan(sol.stats, "nfevals");

if half_checked
    half_block = "  " + string(sprintf("半衰期 t = ln(2)/k = %.8f min", t_half)) + newline + ...
        "  " + string(sprintf("该时刻解析温度 = %.8f degC", T_half_exact)) + newline + ...
        "  " + string(sprintf("该时刻 ode45 温度 = %.8f degC", T_half_num)) + newline + ...
        "  " + string(sprintf("该时刻绝对误差 = %.3e degC", half_error));
else
    half_block = string(sprintf( ...
        "半衰期 t = ln(2)/k = %.8f min，不在积分区间 [0, %.8g] 内，未做该点核对。", ...
        t_half, t_end));
end

lines = [
    "牛顿冷却示例运行记录"
    "数据性质：" + param_file + " 中的数值是演示数据，不是实验测量，也不用于拟合。"
    ""
    "方程：dT/dt = -k*(T - T_env)，T(0) = T0"
    "解析解：T(t) = T_env + (T0 - T_env)*exp(-k*t)"
    ""
    "参数（按文件单位直接使用，不换算）："
    string(sprintf("  T0 = %.8g degC", T0))
    string(sprintf("  T_env = %.8g degC", T_env))
    string(sprintf("  k = %.8g 1/min", k))
    string(sprintf("  t_end = %.8g min", t_end))
    ""
    "数值设置："
    "  求解器 = " + string(sol.solver)
    string(sprintf("  RelTol = %.3e", rel_tol))
    string(sprintf("  AbsTol = %.3e", abs_tol))
    string(sprintf("  输出网格 = %d 个均匀点，区间 [0, t_end]", n_grid))
    string(sprintf("  绝对误差阈值 = %.3e degC", check_tol_C))
    ""
    "求解器统计："
    string(sprintf("  nsteps = %.0f", nsteps))
    string(sprintf("  nfailed = %.0f", nfailed))
    string(sprintf("  nfevals = %.0f", nfevals))
    ""
    "核对："
    string(sprintf("  网格最大绝对误差 = %.3e degC，位于 t = %.8f min", max_abs_error, t(max_at)))
    half_block
    "  结果：" + check_text
    ""
    "轨迹端点："
    string(sprintf("  T_ode45(0) = %.8f degC", T_num(1)))
    string(sprintf("  T_exact(0) = %.8f degC", T_exact(1)))
    string(sprintf("  T_ode45(t_end) = %.8f degC", T_num(end)))
    string(sprintf("  T_exact(t_end) = %.8f degC", T_exact(end)))
    string(sprintf("  终点与环境温度之差（解析） = %.8f degC", T_exact(end) - T_env))
    ""
    "本核对只说明 ode45 与上述常系数方程的解析解一致。"
    "它不检验牛顿冷却定律是否符合某次实验。"
    ""
    "MATLAB：" + string(version)
    "运行时间：" + string(datetime("now", "Format", "yyyy-MM-dd HH:mm:ss"))
    "产物：output/trajectory.csv，output/temperature_vs_time.png，output/temperature_vs_time.pdf，output/run_summary.txt"
    ];
summary = strjoin(lines, newline);
end

function value = field_or_nan(s, name)
if isstruct(s) && isfield(s, name)
    value = s.(name);
else
    value = NaN;
end
end

function write_text(path, text)
fid = fopen(path, "w", "n", "UTF-8");
if fid < 0
    error("run_newton_cooling:Output", "无法写入 %s", path);
end
cleaner = onCleanup(@() fclose(fid)); %#ok<NASGU>
fprintf(fid, "%s\n", text);
end
