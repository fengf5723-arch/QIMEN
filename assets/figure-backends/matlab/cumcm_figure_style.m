function profile = cumcm_figure_style(profile_name)
%CUMCM_FIGURE_STYLE Apply reviewer-first final-size defaults.
arguments
    profile_name (1,1) string = "single_column"
end

switch profile_name
    case {"single_column", "competition_single_column"}
        profile = struct("width_mm", 89, "height_mm", 62, "font_pt", 7, "min_font_pt", 5.5);
    case {"double_column", "competition_double_column"}
        profile = struct("width_mm", 183, "height_mm", 105, "font_pt", 7.5, "min_font_pt", 5.5);
    case "competition_full_width"
        profile = struct("width_mm", 183, "height_mm", 88, "font_pt", 7.5, "min_font_pt", 5.5);
    case {"full_page", "full_page_figure"}
        profile = struct("width_mm", 183, "height_mm", 225, "font_pt", 8, "min_font_pt", 6);
    otherwise
        error("CUMCM:FigureProfile", "Unknown figure profile: %s", profile_name);
end

set(groot, "defaultFigureColor", "w");
set(groot, "defaultAxesFontName", "Arial");
set(groot, "defaultAxesFontSize", profile.font_pt);
set(groot, "defaultTextFontName", "Arial");
set(groot, "defaultTextFontSize", profile.font_pt);
set(groot, "defaultAxesLineWidth", 0.9);
set(groot, "defaultAxesBox", "off");
set(groot, "defaultLegendBox", "off");
set(groot, "defaultLineLineWidth", 1.2);
end
