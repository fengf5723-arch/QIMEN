function render_q2_backend_compare(input_json, output_base, adapter_directory)
%RENDER_Q2_BACKEND_COMPARE Render frozen Q2 evidence using the MATLAB adapter.
addpath(adapter_directory);
data = jsondecode(fileread(input_json));
profile = cumcm_figure_style("single_column");
fig = figure("Visible", "off");
fig.Units = "centimeters";
fig.Position(3:4) = [profile.width_mm, profile.height_mm] ./ 10;
ax = axes(fig);
hold(ax, "on");
x = data.volume_percent(:);
y = data.probability(:);
lower = data.lower(:);
upper = data.upper(:);
errorbar(ax, x, y, y - lower, upper - y, "o", ...
    "Color", [0.16 0.42 0.64], "MarkerFaceColor", [0.16 0.42 0.64], ...
    "MarkerSize", 4.2, "LineWidth", 1.1, "CapSize", 5);
for index = 1:numel(x)
    label = sprintf("%d/%d\nN=%d", data.successes(index), data.trials(index), data.count_a(index));
    if index == 1
        text(ax, x(index) + 0.025, y(index) + 0.07, label, "HorizontalAlignment", "left", "VerticalAlignment", "bottom");
    elseif index == numel(x)
        text(ax, x(index), y(index) - 0.08, label, "HorizontalAlignment", "center", "VerticalAlignment", "top");
    else
        text(ax, x(index), y(index) + 0.07, label, "HorizontalAlignment", "center", "VerticalAlignment", "bottom");
    end
end
xlabel(ax, "A-medium volume fraction / %");
ylabel(ax, "Empirical conduction frequency");
xlim(ax, [0.47 1.03]);
ylim(ax, [0 1.04]);
xticks(ax, x);
yticks(ax, 0:0.2:1.0);
grid(ax, "on");
ax.GridColor = [0.84 0.87 0.89];
ax.GridAlpha = 0.75;
ax.XGrid = "off";
text(ax, 0.02, 0.97, sprintf("Points: registered empirical frequencies\nBars: Wilson 95%% intervals"), ...
    "Units", "normalized", "VerticalAlignment", "top", "Color", [0.38 0.44 0.49]);
export_cumcm_figure(fig, output_base, "single_column");
close(fig);
end
