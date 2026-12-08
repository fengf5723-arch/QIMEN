# MATLAB Renderer Guide (Minimal)

> MATLAB 后端的最低一致性要求。FigureSpec 中显式声明 `"backend": "matlab"` 时适用。
> 与 Python 端（`cumcm_lab.figures.style`）对齐：同尺寸、同字号、同语义色、矢量导出。

## 一致性要求

1. **尺寸**：按 FigureSpec `layout.profile` 的毫米尺寸建图：
   `set(gcf,'Units','centimeters','Position',[1 1 w/10 h/10])`，
   单栏 8.9cm、双栏 18.3cm；字号 7–8pt，最小字号不低于 `minimum_text_pt`。
2. **语义色**（与 `figures.style.SEMANTIC_COLORS` 对齐，可配置不硬编码）：
   主色 `#28679E`、对照 `#D8842F`、可行 `#2F7D5B`、不可行 `#B84C43`、
   阈值 `#A33B35`、已选 `#6F4C9B`、中性 `#67737D`。
3. **克制样式**：去顶右框线（`box off`）、浅网格或无网格、无阴影/渐变/3D 装饰。
4. **中文与数学符号**：统一字体（如 Microsoft YaHei / SimSun）；负号用
   `set(groot,'defaultAxesTickLabelInterpreter','none')` 或 LaTeX 解释器保持一致，
   全篇一种解释器。
5. **导出**：矢量优先 `exportgraphics(gcf,'fig.pdf','ContentType','vector')`
   与 `exportgraphics(gcf,'fig.svg','ContentType','vector')`（R2020b+ 中的
   SVG 支持视版本而定，否则以 PDF+PNG 交付），PNG 备选
   `'-r300'` 及以上。输出后按 FigureSpec 记录 SHA-256。

## 最小骨架（趋势 + 阈值标注）

```matlab
function render_threshold_figure(x, y, x_threshold, out_base)
% x,y: registered data vectors; x_threshold: registered threshold
    primary   = [40 103 158]/255;    % #28679E
    threshold = [163  59  53]/255;   % #A33B35
    fig = figure('Units','centimeters','Position',[1 1 8.9 6.2],...
                 'Color','w','PaperPositionMode','auto');
    plot(x, y, '-', 'Color', primary, 'LineWidth', 1.2); hold on;
    plot(x, y, 'o', 'Color', primary, 'MarkerSize', 3.4);
    xline(x_threshold, '--', 'Color', threshold, 'LineWidth', 0.9);
    box off; grid on; set(gca,'GridAlpha',0.15,'FontSize',7);
    xlabel('N'); ylabel('p_{success}');
    exportgraphics(fig, [out_base '.pdf'], 'ContentType','vector');
    exportgraphics(fig, [out_base '.png'], 'Resolution', 300);
    close(fig);
end
```

## 边界

- MATLAB 渲染同样只消费 FigureSpec 登记并通过哈希校验的面板数据快照。
- 确定性/优化结果不得添加误差棒；区间仅来自登记重复。
- 渲染、导出、QA 不得中途换后端；QA 使用同一 `qa-contract.md`。
