"""Short, self-contained bilingual CUMCM/APMCM/MCM captions."""

from __future__ import annotations

from typing import Any, Mapping, Sequence

from .style import format_si, resolve_language


def _format_number_bits(numbers: Mapping[str, Any] | None, digits: int) -> list[str]:
    number_bits: list[str] = []
    for key, value in (numbers or {}).items():
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            number_bits.append(f"{key}={format_si(float(value), digits)}")
        else:
            number_bits.append(f"{key}={value}")
    return number_bits


def _build_english_caption(
    *,
    figure_id: str,
    purpose: str,
    xlabel: str,
    ylabel: str,
    series: Sequence[str],
    comparison: str,
    trend: str,
    units: str,
    claim: str,
    limitations: str,
    panels: Mapping[str, str] | None,
    number_bits: list[str],
) -> dict[str, str]:
    series_text = ", ".join(str(item).strip() for item in series if str(item).strip())
    axes = "; ".join(part.strip() for part in (xlabel, ylabel) if part and part.strip())
    lead = purpose.strip().rstrip(".。")
    method_parts = [
        part.strip().rstrip(".。")
        for part in (
            f"Axes: {axes}" if axes else "",
            f"Series: {series_text}" if series_text else "",
            f"Comparison: {comparison.strip()}" if comparison.strip() else "",
            "; ".join(number_bits),
        )
        if part and part.strip()
    ]
    methods = ". ".join(method_parts)
    if panels:
        panel_text = " ".join(
            f"({key}) {str(value).strip()}" for key, value in panels.items()
        )
        methods = f"{methods}. {panel_text}".strip() if methods else panel_text
    trend_text = trend.strip().rstrip(".。")
    claim_text = claim.strip().rstrip(".。")
    if claim_text and trend_text and claim_text not in trend_text:
        trend_text = f"{trend_text}. {claim_text}".strip()
    elif claim_text and not trend_text:
        trend_text = claim_text
    body = ". ".join(
        part.strip().rstrip(".。")
        for part in (lead, methods, trend_text)
        if part and part.strip()
    )
    if units and units not in body:
        body = f"{body} (Unit: {units})"
    default_methods = "Data derived from registered experimental runs."
    default_limitations = "Trends hold within the registered experimental domain."
    lim_value = limitations.strip() if limitations and limitations.strip() else default_limitations
    lim_sentence = lim_value if lim_value.endswith((".", "!", "?")) else f"{lim_value}."
    text = f"{figure_id} {body}. {lim_sentence}" if body else f"{figure_id} {lim_sentence}"
    return {
        "lead": lead,
        "methods": methods or default_methods,
        "limitations": lim_value,
        "text": text,
    }


def build_caption(
    *,
    figure_id: str,
    purpose: str,
    xlabel: str = "",
    ylabel: str = "",
    series: Sequence[str] = (),
    comparison: str = "",
    trend: str = "",
    units: str = "",
    claim: str = "",
    limitations: str = "",
    panels: Mapping[str, str] | None = None,
    numbers: Mapping[str, Any] | None = None,
    digits: int = 3,
    language: str = "zh",
    contest: str | None = None,
    context: Mapping[str, Any] | None = None,
) -> dict[str, str]:
    """Build caption.lead/methods/limitations plus a one-paragraph caption."""

    number_bits = _format_number_bits(numbers, digits)
    if resolve_language(language, contest=contest, context=context) == "en":
        return _build_english_caption(
            figure_id=figure_id,
            purpose=purpose,
            xlabel=xlabel,
            ylabel=ylabel,
            series=series,
            comparison=comparison,
            trend=trend,
            units=units,
            claim=claim,
            limitations=limitations,
            panels=panels,
            number_bits=number_bits,
        )

    series_text = "、".join(str(item) for item in series if str(item).strip())
    axes = "；".join(part for part in (xlabel, ylabel) if part)
    lead = purpose.strip().rstrip("。")
    methods = "。".join(
        part
        for part in (
            f"坐标：{axes}" if axes else "",
            f"系列：{series_text}" if series_text else "",
            f"比较：{comparison}" if comparison else "",
            "；".join(number_bits),
        )
        if part
    )
    if panels:
        panel_text = " ".join(f"({key}) {value}" for key, value in panels.items())
        methods = f"{methods} {panel_text}".strip()
    trend_text = trend.strip()
    if claim and trend_text and claim not in trend_text:
        trend_text = f"{trend_text} {claim}".strip()
    elif claim and not trend_text:
        trend_text = claim
    body = "。".join(part for part in (lead, methods, trend_text) if part)
    if units and units not in body:
        body = f"{body}（单位：{units}）"
    caption = {
        "lead": lead,
        "methods": methods or "数据来自登记实验记录。",
        "limitations": limitations or "图中趋势仅在已登记实验范围内成立。",
        "text": f"{figure_id} {body}。{limitations or '图中趋势仅在已登记实验范围内成立。'}",
    }
    return caption
