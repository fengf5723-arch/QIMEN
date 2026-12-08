function outputs = export_cumcm_figure(fig, output_base, profile_name)
%EXPORT_CUMCM_FIGURE Export editable vector and high-resolution preview.
arguments
    fig (1,1) matlab.ui.Figure
    output_base (1,1) string
    profile_name (1,1) string = "single_column"
end

profile = cumcm_figure_style(profile_name);
fig.Units = "centimeters";
fig.Position(3:4) = [profile.width_mm, profile.height_mm] ./ 10;
svg_path = output_base + ".svg";
pdf_path = output_base + ".pdf";
png_path = output_base + ".png";
print(fig, svg_path, "-dsvg");
exportgraphics(fig, pdf_path, "ContentType", "vector", "BackgroundColor", "white");
exportgraphics(fig, png_path, "Resolution", 360, "BackgroundColor", "white");
outputs = [svg_path, pdf_path, png_path];
end
