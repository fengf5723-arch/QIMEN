"""Evidence-oriented figures for statistical analyses."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping, Sequence

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import stats


def estimate_density_curve(
    values: Sequence[float] | np.ndarray,
    *,
    points: int = 200,
) -> tuple[np.ndarray, np.ndarray]:
    """Return a finite Gaussian-KDE curve for a non-constant numeric sample."""
    sample = np.asarray(values, dtype=float)
    sample = sample[np.isfinite(sample)]
    if sample.size < 3:
        raise ValueError("Density estimation requires at least three finite values.")
    if np.ptp(sample) <= 0:
        raise ValueError("Density estimation is undefined for a constant sample.")
    if not isinstance(points, int) or isinstance(points, bool) or points < 20:
        raise ValueError("Density grid points must be an integer of at least 20.")
    grid = np.linspace(float(np.min(sample)), float(np.max(sample)), points)
    density = np.asarray(stats.gaussian_kde(sample)(grid), dtype=float)
    if not np.isfinite(density).all() or np.any(density < 0):
        raise ValueError("Density estimation produced invalid values.")
    return grid, density


def generate_statistics_figures(
    *,
    output_directory: Path,
    prefix: str,
    frame: pd.DataFrame,
    outcome: str | None,
    predictors: Sequence[str],
    group: str | None,
    coefficients: Sequence[Mapping[str, Any]] = (),
    diagnostics: Mapping[str, Any] | None = None,
    regularization_path: Sequence[Mapping[str, Any]] = (),
    binary_truth: Sequence[int] | None = None,
    binary_probability: Sequence[float] | None = None,
    classification_threshold: float = 0.5,
    bootstrap_values: Sequence[float] = (),
    model_comparison: Sequence[Mapping[str, Any]] = (),
) -> list[Path]:
    """Generate only figures supported by actual persisted evidence."""
    output_directory.mkdir(parents=True, exist_ok=True)
    paths: list[Path] = []
    numeric_columns: list[str] = []
    for column in [*(predictors or []), *([outcome] if outcome else [])]:
        if column not in frame:
            continue
        numeric = pd.to_numeric(frame[column], errors="coerce")
        finite_count = int(np.isfinite(numeric.to_numpy(dtype=float)).sum())
        if finite_count >= 2 and numeric.dropna().nunique() >= 2:
            numeric_columns.append(column)
    outcome_is_numeric = False
    if outcome and outcome in frame:
        nonmissing_outcome = frame[outcome].dropna()
        numeric_outcome = pd.to_numeric(
            nonmissing_outcome,
            errors="coerce",
        )
        outcome_is_numeric = bool(
            len(nonmissing_outcome) > 0
            and numeric_outcome.notna().all()
        )
        values = numeric_outcome.dropna().to_numpy()
        if values.size:
            paths.append(
                _save_distribution(
                    output_directory / f"{prefix}-variable-distribution.png",
                    values,
                    outcome,
                )
            )
        elif not nonmissing_outcome.empty:
            paths.append(
                _save_categorical_bar(
                    output_directory / f"{prefix}-categorical-bar.png",
                    nonmissing_outcome,
                    outcome,
                )
            )
    if (
        outcome
        and group
        and outcome in frame
        and group in frame
        and outcome_is_numeric
    ):
        paths.append(
            _save_group_boxplot(
                output_directory / f"{prefix}-group-boxplot.png",
                frame,
                outcome,
                group,
            )
        )
        paths.append(
            _save_group_means(
                output_directory / f"{prefix}-group-means-ci.png",
                frame,
                outcome,
                group,
            )
        )
    if len(numeric_columns) >= 2:
        paths.append(
            _save_correlation_heatmap(
                output_directory / f"{prefix}-correlation-heatmap.png",
                frame[numeric_columns],
            )
        )
    if (
        outcome
        and predictors
        and outcome in frame
        and predictors[0] in frame
        and len(
            frame[[predictors[0], outcome]]
            .apply(pd.to_numeric, errors="coerce")
            .dropna()
        )
        >= 2
    ):
        paths.append(
            _save_scatter_fit(
                output_directory / f"{prefix}-scatter-fit.png",
                frame,
                predictors[0],
                outcome,
            )
        )
    diagnostic_payload = dict(diagnostics or {})
    fitted = _array(diagnostic_payload.get("fitted_values"))
    residuals = _array(diagnostic_payload.get("residuals"))
    if fitted.size and fitted.size == residuals.size:
        paths.append(
            _save_residual_plot(
                output_directory / f"{prefix}-residuals-fitted.png",
                fitted,
                residuals,
            )
        )
        paths.append(
            _save_qq_plot(
                output_directory / f"{prefix}-qq-plot.png",
                residuals,
            )
        )
    cook = _array(diagnostic_payload.get("cooks_distance"))
    leverage = _array(diagnostic_payload.get("leverage"))
    if cook.size:
        paths.append(
            _save_influence(
                output_directory / f"{prefix}-influence-cook.png",
                cook,
                leverage if leverage.size == cook.size else None,
            )
        )
    if coefficients:
        paths.append(
            _save_coefficients(
                output_directory / f"{prefix}-coefficients-ci.png",
                coefficients,
            )
        )
    if regularization_path:
        paths.append(
            _save_regularization_path(
                output_directory / f"{prefix}-coefficient-path.png",
                regularization_path,
            )
        )
    truth = _array(binary_truth, dtype=int)
    probability = _array(binary_probability)
    if truth.size and truth.size == probability.size and np.unique(truth).size == 2:
        paths.extend(
            [
                _save_roc(
                    output_directory / f"{prefix}-roc-curve.png",
                    truth,
                    probability,
                ),
                _save_calibration(
                    output_directory / f"{prefix}-calibration.png",
                    truth,
                    probability,
                ),
                _save_confusion(
                    output_directory / f"{prefix}-confusion-matrix.png",
                    truth,
                    probability >= classification_threshold,
                ),
            ]
        )
    bootstrap_array = _array(bootstrap_values)
    if bootstrap_array.size:
        paths.append(
            _save_bootstrap(
                output_directory / f"{prefix}-bootstrap-distribution.png",
                bootstrap_array,
            )
        )
    if model_comparison:
        comparison_path = _save_model_comparison(
            output_directory / f"{prefix}-model-comparison.png",
            model_comparison,
        )
        if comparison_path is not None:
            paths.append(comparison_path)
    return paths


def _save_distribution(path: Path, values: np.ndarray, label: str) -> Path:
    fig, axis = plt.subplots(figsize=(6.4, 4.2))
    axis.hist(
        values,
        bins=min(20, max(5, int(np.sqrt(values.size)))),
        density=True,
        alpha=0.65,
        color="#3366cc",
        label="Histogram density",
    )
    if values.size >= 3 and np.ptp(values) > 0:
        grid, density = estimate_density_curve(values)
        axis.plot(grid, density, color="#cc3333", label="Gaussian KDE")
        axis.legend()
    axis.set(title=f"Distribution of {label}", xlabel=label, ylabel="Density")
    return _finish(fig, path)


def _save_categorical_bar(
    path: Path,
    values: pd.Series,
    label: str,
) -> Path:
    counts = values.astype(str).value_counts(dropna=False).sort_index()
    fig, axis = plt.subplots(figsize=(6.4, 4.2))
    positions = np.arange(len(counts))
    axis.bar(positions, counts.to_numpy(dtype=float), color="#3366cc")
    axis.set_xticks(positions, [str(item) for item in counts.index])
    axis.set(
        title=f"Category counts for {label}",
        xlabel=label,
        ylabel="Count",
    )
    return _finish(fig, path)


def _save_group_boxplot(path: Path, frame: pd.DataFrame, outcome: str, group: str) -> Path:
    labels: list[str] = []
    values: list[np.ndarray] = []
    for name, subset in frame.groupby(group, dropna=False):
        numeric = pd.to_numeric(subset[outcome], errors="coerce").dropna().to_numpy()
        if numeric.size:
            labels.append(str(name))
            values.append(numeric)
    fig, axis = plt.subplots(figsize=(6.8, 4.4))
    axis.boxplot(values, tick_labels=labels)
    axis.set(title=f"{outcome} by {group}", xlabel=group, ylabel=outcome)
    return _finish(fig, path)


def _save_group_means(path: Path, frame: pd.DataFrame, outcome: str, group: str) -> Path:
    labels: list[str] = []
    means: list[float] = []
    errors: list[float] = []
    for name, subset in frame.groupby(group, dropna=False):
        values = pd.to_numeric(subset[outcome], errors="coerce").dropna().to_numpy()
        if values.size:
            labels.append(str(name))
            means.append(float(np.mean(values)))
            errors.append(
                0.0
                if values.size < 2
                else float(
                    stats.t.ppf(0.975, values.size - 1)
                    * np.std(values, ddof=1)
                    / np.sqrt(values.size)
                )
            )
    fig, axis = plt.subplots(figsize=(6.8, 4.4))
    positions = np.arange(len(labels))
    axis.errorbar(positions, means, yerr=errors, fmt="o", capsize=4, color="#3366cc")
    axis.set_xticks(positions, labels)
    axis.set(title="Group means and 95% confidence intervals", ylabel=outcome)
    return _finish(fig, path)


def _save_correlation_heatmap(path: Path, frame: pd.DataFrame) -> Path:
    correlation = frame.apply(pd.to_numeric, errors="coerce").corr().to_numpy()
    labels = [str(column) for column in frame.columns]
    fig, axis = plt.subplots(figsize=(6.2, 5.2))
    image = axis.imshow(correlation, vmin=-1, vmax=1, cmap="coolwarm")
    axis.set_xticks(np.arange(len(labels)), labels, rotation=45, ha="right")
    axis.set_yticks(np.arange(len(labels)), labels)
    axis.set_title("Pearson correlation matrix")
    fig.colorbar(image, ax=axis, shrink=0.8)
    return _finish(fig, path)


def _save_scatter_fit(
    path: Path,
    frame: pd.DataFrame,
    predictor: str,
    outcome: str,
) -> Path:
    pair = frame[[predictor, outcome]].apply(pd.to_numeric, errors="coerce").dropna()
    x = pair[predictor].to_numpy()
    y = pair[outcome].to_numpy()
    fig, axis = plt.subplots(figsize=(6.4, 4.4))
    axis.scatter(x, y, s=18, alpha=0.7, color="#3366cc")
    if x.size >= 2 and np.ptp(x) > 0:
        coefficients = np.polyfit(x, y, deg=1)
        order = np.argsort(x)
        axis.plot(x[order], np.polyval(coefficients, x[order]), color="#cc3333")
    axis.set(title="Observed relationship with linear fit", xlabel=predictor, ylabel=outcome)
    return _finish(fig, path)


def _save_residual_plot(path: Path, fitted: np.ndarray, residuals: np.ndarray) -> Path:
    fig, axis = plt.subplots(figsize=(6.4, 4.4))
    axis.scatter(fitted, residuals, s=18, alpha=0.7)
    axis.axhline(0, color="#cc3333", linewidth=1)
    axis.set(title="Residuals versus fitted values", xlabel="Fitted", ylabel="Residual")
    return _finish(fig, path)


def _save_qq_plot(path: Path, residuals: np.ndarray) -> Path:
    fig, axis = plt.subplots(figsize=(5.2, 5.2))
    stats.probplot(residuals, dist="norm", plot=axis)
    axis.set_title("Normal Q-Q plot of residuals")
    return _finish(fig, path)


def _save_influence(path: Path, cook: np.ndarray, leverage: np.ndarray | None) -> Path:
    fig, axis = plt.subplots(figsize=(6.6, 4.3))
    x = np.arange(cook.size)
    axis.stem(x, cook, linefmt="#3366cc", markerfmt=" ", basefmt=" ")
    axis.axhline(4 / max(cook.size, 1), color="#cc3333", linestyle="--", label="4/n")
    axis.set(title="Cook distance", xlabel="Observation", ylabel="Cook distance")
    if leverage is not None:
        high = np.flatnonzero(
            (cook > 4 / max(cook.size, 1))
            | (leverage > 2 * np.mean(leverage))
        )
        for index in high[:20]:
            axis.annotate(str(index), (index, cook[index]))
    axis.legend()
    return _finish(fig, path)


def _save_coefficients(path: Path, rows: Sequence[Mapping[str, Any]]) -> Path:
    usable = [
        row
        for row in rows
        if _finite(row.get("estimate"))
        and _finite(row.get("ci_lower"))
        and _finite(row.get("ci_upper"))
    ]
    fig, axis = plt.subplots(figsize=(7.2, max(3.5, 0.38 * len(usable) + 1.5)))
    estimates = np.array([float(row["estimate"]) for row in usable])
    lower = np.array([float(row["ci_lower"]) for row in usable])
    upper = np.array([float(row["ci_upper"]) for row in usable])
    positions = np.arange(len(usable))
    axis.errorbar(
        estimates,
        positions,
        xerr=np.vstack([estimates - lower, upper - estimates]),
        fmt="o",
        capsize=3,
    )
    axis.axvline(0, color="#777777", linewidth=1)
    axis.set_yticks(positions, [str(row.get("term", "")) for row in usable])
    axis.set(title="Coefficient estimates and confidence intervals", xlabel="Estimate")
    return _finish(fig, path)


def _save_regularization_path(
    path: Path,
    rows: Sequence[Mapping[str, Any]],
) -> Path:
    frame = pd.DataFrame(rows)
    if not {"alpha", "term", "coefficient"}.issubset(frame.columns):
        raise ValueError("Regularization path rows need alpha, term, and coefficient.")
    fig, axis = plt.subplots(figsize=(6.8, 4.5))
    for term, subset in frame.groupby("term"):
        subset = subset.sort_values("alpha")
        axis.plot(subset["alpha"], subset["coefficient"], label=str(term))
    axis.set_xscale("log")
    axis.set(title="Regularization coefficient path", xlabel="Alpha", ylabel="Coefficient")
    if frame["term"].nunique() <= 10:
        axis.legend(fontsize=8)
    return _finish(fig, path)


def _save_roc(path: Path, truth: np.ndarray, probability: np.ndarray) -> Path:
    from sklearn.metrics import roc_auc_score, roc_curve

    false_positive, true_positive, _ = roc_curve(truth, probability)
    auc = roc_auc_score(truth, probability)
    fig, axis = plt.subplots(figsize=(5.4, 5.0))
    axis.plot(false_positive, true_positive, label=f"AUC={auc:.3f}")
    axis.plot([0, 1], [0, 1], linestyle="--", color="#777777")
    axis.set(
        title="Receiver operating characteristic",
        xlabel="False-positive rate",
        ylabel="True-positive rate",
    )
    axis.legend()
    return _finish(fig, path)


def _save_calibration(path: Path, truth: np.ndarray, probability: np.ndarray) -> Path:
    from sklearn.calibration import calibration_curve

    observed, predicted = calibration_curve(
        truth,
        probability,
        n_bins=min(10, max(3, truth.size // 10)),
        strategy="quantile",
    )
    fig, axis = plt.subplots(figsize=(5.4, 5.0))
    axis.plot(predicted, observed, marker="o")
    axis.plot([0, 1], [0, 1], linestyle="--", color="#777777")
    axis.set(
        title="Calibration plot",
        xlabel="Mean predicted probability",
        ylabel="Observed event fraction",
    )
    return _finish(fig, path)


def _save_confusion(path: Path, truth: np.ndarray, predicted: np.ndarray) -> Path:
    from sklearn.metrics import confusion_matrix

    matrix = confusion_matrix(truth, predicted, labels=[0, 1])
    fig, axis = plt.subplots(figsize=(5.0, 4.4))
    image = axis.imshow(matrix, cmap="Blues")
    for row in range(2):
        for column in range(2):
            axis.text(column, row, str(matrix[row, column]), ha="center", va="center")
    axis.set_xticks([0, 1], ["0", "1"])
    axis.set_yticks([0, 1], ["0", "1"])
    axis.set(
        title="Confusion matrix",
        xlabel="Predicted class",
        ylabel="Observed class",
    )
    fig.colorbar(image, ax=axis, shrink=0.8)
    return _finish(fig, path)


def _save_bootstrap(path: Path, values: np.ndarray) -> Path:
    fig, axis = plt.subplots(figsize=(6.4, 4.2))
    axis.hist(values, bins=min(30, max(8, int(np.sqrt(values.size)))), color="#3366cc")
    lower, upper = np.quantile(values, [0.025, 0.975])
    axis.axvline(lower, color="#cc3333", linestyle="--")
    axis.axvline(upper, color="#cc3333", linestyle="--")
    axis.set(title="Bootstrap sampling distribution", xlabel="Bootstrap statistic")
    return _finish(fig, path)


def _save_model_comparison(
    path: Path,
    rows: Sequence[Mapping[str, Any]],
) -> Path | None:
    candidates = [
        row
        for row in rows
        if _finite(row.get("cv_rmse", row.get("rmse")))
    ]
    if not candidates:
        return None
    names = [str(row.get("model", "")) for row in candidates]
    values = [
        float(row.get("cv_rmse", row.get("rmse")))
        for row in candidates
    ]
    fig, axis = plt.subplots(figsize=(6.8, 4.4))
    axis.bar(names, values, color="#3366cc")
    axis.set(title="Model comparison", ylabel="RMSE (lower is better)")
    axis.tick_params(axis="x", rotation=25)
    return _finish(fig, path)


def _finish(fig: plt.Figure, path: Path) -> Path:
    fig.tight_layout()
    fig.savefig(path, dpi=180)
    plt.close(fig)
    return path


def _array(values: Any, dtype: Any = float) -> np.ndarray:
    if values is None:
        return np.asarray([], dtype=dtype)
    return np.asarray(values, dtype=dtype).reshape(-1)


def _finite(value: Any) -> bool:
    try:
        return bool(np.isfinite(float(value)))
    except (TypeError, ValueError):
        return False
