"""Branded matplotlib charts.

Design intent: charts should not look "matplotlib default." Specifically:
  - Brand colors (deep blue primary, light blue accent) only
  - No top/right spines, no chart gridlines except a faint horizontal
  - Generous padding inside the figure
  - Sans-serif typography from the brand stack
  - No legend boxes/frames — small inline labels instead
"""
from __future__ import annotations
from pathlib import Path
from typing import Any

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker as mtick
from matplotlib.lines import Line2D
from matplotlib.patches import Patch

from . import brand as bd


# Chart canvas size in inches at 200 dpi → produces 2000x1000 px images that
# embed cleanly into the deck at the slide-content size.
CHART_W = 10.0
CHART_H = 5.0
DPI = 200


def _axis_formatter(format_token: str, currency_symbol: str = "$"):
    """Return a matplotlib tick-formatter callable for a KPI format token.

    Centralized so chart and table renderers can stay in sync on how each
    KPI's unit appears. Tokens line up with kpi.KpiDef.format.
    """
    if format_token == "currency":
        return lambda v, _: f"{currency_symbol}{v:,.0f}"
    if format_token == "ratio":
        return lambda v, _: f"{v:.1f}x"
    if format_token == "percent":
        return lambda v, _: f"{v * 100:.0f}%"
    return lambda v, _: f"{v:g}"


def _apply_style(brand: bd.Brand) -> None:
    """Set rcParams once per chart render. Cheap, idempotent."""
    plt.rcParams.update({
        "font.family": brand.font_stack,
        "font.size": 11,
        "axes.edgecolor": brand.muted,
        "axes.labelcolor": brand.muted,
        "axes.titlecolor": brand.ink,
        "axes.titleweight": "bold",
        "xtick.color": brand.muted,
        "ytick.color": brand.muted,
        "axes.spines.top": False,
        "axes.spines.right": False,
        # Grid is configured explicitly per-axes (horizontal only) below; we keep
        # the rc default off here so vertical lines never sneak through.
        "axes.grid": False,
        "grid.color": brand.rule,
        "grid.linewidth": 0.7,
        "grid.linestyle": "-",
        "grid.alpha": 1.0,
        "axes.axisbelow": True,
        "figure.facecolor": brand.white,
        "axes.facecolor": brand.white,
    })


def render_kpi_trend(slide: dict[str, Any], brand: bd.Brand, out_path: Path) -> None:
    """12-period spend (bars) + KPI (line) on twin axes.

    Period-agnostic — the bars are weekly or monthly depending on what the
    analysis built. For CPA clients, periods with 0 conversions have null KPI;
    the line is drawn with gaps rather than zero spikes, since CPA is
    undefined when conversions == 0 (not "$0").

    Series identity lives in a header legend strip at the top of the chart
    (color swatch + label, dynamic to the period kind and KPI). Y-axis labels
    are intentionally omitted — the tick formatters carry the unit ($X vs Xx
    vs integer), and the legend carries the series name. This keeps the plot
    self-explanatory without forcing a viewer to interpret two axes plus
    inline trail labels.
    """
    _apply_style(brand)

    periods = slide["periods"]
    spend = slide["spend_by_period"]
    kpi = slide["kpi_by_period"]
    # Both label and format come from the slide payload so this chart works
    # uniformly for CPA / CPL / CPM / ROAS / ROI without any KPI-specific
    # branches here. The label drives the legend; the format drives the
    # right-axis tick formatter.
    kpi_label = slide.get("primary_kpi_label") or slide.get("primary_kpi") or "KPI"
    kpi_format = slide.get("primary_kpi_format", "currency")
    currency_symbol = slide.get("currency_symbol", "$")
    period_word = "months" if slide.get("period_kind") == "monthly" else "weeks"
    # Analyze.py trims leading empty periods, so this count reflects what's
    # actually plotted — "last 3 months" when the account is young.
    n_periods = len(periods)

    fig, ax_spend = plt.subplots(figsize=(CHART_W, CHART_H), dpi=DPI)
    # Extra top room reserved for the header legend; bottom unchanged for tick labels.
    fig.subplots_adjust(left=0.08, right=0.92, top=0.82, bottom=0.18)

    # Bars: spend on left axis
    x = list(range(len(periods)))
    ax_spend.bar(x, spend, color=brand.primary, width=0.6,
                 edgecolor="none", zorder=2)
    ax_spend.yaxis.grid(True)   # horizontal only
    ax_spend.xaxis.grid(False)
    ax_spend.yaxis.set_major_formatter(
        mtick.FuncFormatter(_axis_formatter("currency", currency_symbol)))
    ax_spend.set_xticks(x)
    ax_spend.set_xticklabels(periods, rotation=0, fontsize=9)

    # Line: KPI on right axis, plotted only where KPI is defined.
    ax_kpi = ax_spend.twinx()
    ax_kpi.spines["top"].set_visible(False)
    # Right axis is informational — keep its own spine visible but gridlines
    # off so they don't double-up with the left axis grid.
    ax_kpi.grid(False)
    kpi_x = [i for i, v in enumerate(kpi) if v is not None]
    kpi_y = [v for v in kpi if v is not None]
    if kpi_x:
        ax_kpi.plot(kpi_x, kpi_y, color=brand.accent, linewidth=2.4,
                    marker="o", markersize=5, markerfacecolor=brand.accent,
                    markeredgecolor=brand.white, markeredgewidth=1.0, zorder=3)
    ax_kpi.yaxis.set_major_formatter(
        mtick.FuncFormatter(_axis_formatter(kpi_format, currency_symbol)))

    _add_header_legend(
        fig,
        [
            ("bar", brand.primary, f"Spend (last {n_periods} {period_word})"),
            ("line", brand.accent, kpi_label),
        ],
        brand,
    )

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight",
                facecolor=brand.white, edgecolor="none")
    plt.close(fig)


def _add_header_legend(fig, series: list[tuple[str, str, str]],
                        brand: bd.Brand) -> None:
    """Place a frameless legend strip just above the plot area.

    `series` is a list of (style, color_hex, label) where style is "bar"
    (small filled square swatch) or "line" (line + marker, matching the chart).
    Layout: horizontal, left-aligned at the plot's left edge so it reads with
    the chart rather than floating above it.
    """
    handles = []
    for style, color, label in series:
        if style == "bar":
            handles.append(Patch(facecolor=color, edgecolor="none", label=label))
        else:  # "line" — match the plot line: thicker stroke + filled marker
            handles.append(Line2D(
                [0], [0], color=color, linewidth=2.4,
                marker="o", markersize=5,
                markerfacecolor=color, markeredgecolor=brand.white,
                markeredgewidth=1.0, label=label,
            ))
    leg = fig.legend(
        handles=handles,
        loc="upper left",
        bbox_to_anchor=(0.08, 0.96),    # aligned with subplot's left edge
        frameon=False,
        ncol=len(handles),
        fontsize=11,
        handlelength=1.4,
        handletextpad=0.55,
        columnspacing=2.6,
    )
    for text in leg.get_texts():
        text.set_color(brand.ink)


def render_ga4_trend(slide: dict[str, Any], brand: bd.Brand, out_path: Path) -> None:
    """GA4 per-period sessions (bars) + conversions (line, secondary axis).

    Period-agnostic — bars are weekly or monthly per the analysis. Sessions
    tell you whether traffic is steady; conversions are the lead signal.

    Visual conventions match `render_kpi_trend`: header legend strip at top,
    no inline trail labels, no y-axis text (tick formatters carry the units —
    integers on both axes for GA4). This keeps every trend chart in the deck
    looking like the same family.
    """
    _apply_style(brand)

    periods = slide["periods"]
    sessions = slide.get("sessions_by_period") or []
    conversions = slide.get("conversions_by_period") or []
    period_word = "months" if slide.get("period_kind") == "monthly" else "weeks"
    n_periods = len(periods)

    fig, ax_s = plt.subplots(figsize=(CHART_W, CHART_H), dpi=DPI)
    # Match kpi_trend's top margin so the legend strip lands at the same height.
    fig.subplots_adjust(left=0.08, right=0.92, top=0.82, bottom=0.18)

    x = list(range(len(periods)))
    if sessions:
        ax_s.bar(x, sessions, color=brand.primary, width=0.6,
                 edgecolor="none", zorder=2)
        ax_s.yaxis.grid(True)
        ax_s.xaxis.grid(False)
        ax_s.yaxis.set_major_formatter(
            mtick.FuncFormatter(lambda v, _: f"{int(v):,}"))
    ax_s.set_xticks(x)
    ax_s.set_xticklabels(periods, rotation=0, fontsize=9)

    if conversions:
        ax_c = ax_s.twinx()
        ax_c.spines["top"].set_visible(False)
        ax_c.grid(False)
        ax_c.plot(x, conversions, color=brand.accent, linewidth=2.4,
                  marker="o", markersize=5, markerfacecolor=brand.accent,
                  markeredgecolor=brand.white, markeredgewidth=1.0, zorder=3)
        ax_c.yaxis.set_major_formatter(
            mtick.FuncFormatter(lambda v, _: f"{int(v):,}"))

    # Build the legend dynamically — only include series we actually plotted.
    legend_series: list[tuple[str, str, str]] = []
    if sessions:
        legend_series.append(
            ("bar", brand.primary, f"Sessions (last {n_periods} {period_word})"))
    if conversions:
        legend_series.append(("line", brand.accent, "Conversions"))
    if legend_series:
        _add_header_legend(fig, legend_series, brand)

    fig.savefig(out_path, dpi=DPI, bbox_inches="tight",
                facecolor=brand.white, edgecolor="none")
    plt.close(fig)


def render_yoy_trend(slide: dict[str, Any], brand: bd.Brand, out_path: Path) -> None:
    """Multi-year monthly KPI line chart.

    One line per year. Year styling progresses from light/thin (oldest) to
    deep/thick (most recent), with the current year marked by a highlighted
    point on the report month. Fixed Jan-Dec x-axis so years line up
    visually for seasonality reads.
    """
    _apply_style(brand)
    years = slide["years"]
    series_by_year = {s["year"]: s["kpi_by_month"] for s in slide["year_series"]}
    month_labels = slide["month_labels"]
    current_year = slide["current_year"]
    current_month_idx = slide["current_month_index"]
    kpi_label = slide.get("primary_kpi_label", "KPI")
    kpi_format = slide.get("primary_kpi_format", "currency")
    currency_symbol = slide.get("currency_symbol", "$")

    fig, ax = plt.subplots(figsize=(CHART_W, CHART_H), dpi=DPI)
    fig.subplots_adjust(left=0.08, right=0.92, top=0.82, bottom=0.18)

    x = list(range(12))
    ax.set_xticks(x)
    ax.set_xticklabels(month_labels, fontsize=9)
    # Pin the x-axis to the full Jan-Dec range so years line up visually for
    # seasonality reads. Without this, matplotlib autoscales to the data range
    # and a young current year (Jan-Apr only) would compress everything left.
    ax.set_xlim(-0.5, 11.5)
    ax.yaxis.grid(True)
    ax.xaxis.grid(False)
    ax.yaxis.set_major_formatter(mtick.FuncFormatter(_axis_formatter(kpi_format, currency_symbol)))

    # Progressive styling: older years are lighter/thinner, current year is
    # the brand primary at full weight. We blend between brand.accent (light
    # cyan) and brand.primary (deep blue) as years advance.
    n = len(years)
    legend_series: list[tuple[str, str, str]] = []
    for i, year in enumerate(years):
        is_current = (year == current_year)
        # Progress 0..1 across years; current year forced to deepest tone.
        t = (i / max(n - 1, 1))
        # Color: linear interpolate accent → primary in RGB space.
        color = _blend_brand_color(brand.accent, brand.primary, t if not is_current else 1.0)
        linewidth = 1.0 + 1.4 * t
        if is_current:
            linewidth = max(linewidth, 2.6)
        ys = series_by_year.get(year, [None] * 12)
        # Plot non-null segments so gaps appear where months have no data.
        present_x = [xi for xi, v in zip(x, ys) if v is not None]
        present_y = [v for v in ys if v is not None]
        ax.plot(present_x, present_y, color=color, linewidth=linewidth,
                marker="o" if is_current else None,
                markersize=4, markerfacecolor=color,
                markeredgecolor=brand.white, markeredgewidth=0.8,
                zorder=3 if is_current else 2)
        # Highlight the current report month with a larger filled marker.
        if is_current and 0 <= current_month_idx < 12 and ys[current_month_idx] is not None:
            ax.plot([current_month_idx], [ys[current_month_idx]],
                    marker="o", markersize=8,
                    markerfacecolor=color, markeredgecolor=brand.white,
                    markeredgewidth=1.5, linestyle="None", zorder=4)
        legend_series.append(("line_colored", color, str(year)))

    _add_header_legend_with_colors(fig, legend_series, brand)
    fig.savefig(out_path, dpi=DPI, bbox_inches="tight",
                facecolor=brand.white, edgecolor="none")
    plt.close(fig)


def _blend_brand_color(hex_a: str, hex_b: str, t: float) -> str:
    """Linear-blend two hex colors in RGB space. t=0 → hex_a, t=1 → hex_b."""
    t = max(0.0, min(1.0, t))
    a = bd.hex_to_rgb(hex_a)
    b = bd.hex_to_rgb(hex_b)
    mixed = tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))
    return "#{:02X}{:02X}{:02X}".format(*mixed)


def _add_header_legend_with_colors(fig, series, brand: bd.Brand) -> None:
    """Variant of _add_header_legend for the YoY trend chart where each year
    is a line with its own color. Multi-line legend that wraps gracefully
    when there are many years.
    """
    handles = [
        Line2D([0], [0], color=color, linewidth=2.4, marker="o",
               markersize=4, markerfacecolor=color, markeredgecolor=brand.white,
               markeredgewidth=0.8, label=label)
        for (_, color, label) in series
    ]
    leg = fig.legend(
        handles=handles, loc="upper left", bbox_to_anchor=(0.08, 0.96),
        frameon=False, ncol=len(handles),
        fontsize=11, handlelength=1.4, handletextpad=0.55, columnspacing=2.0,
    )
    for text in leg.get_texts():
        text.set_color(brand.ink)


def render_all_charts(analysis: dict[str, Any], brand: bd.Brand,
                      charts_dir: Path) -> dict[str, str]:
    """Render every chart the analysis calls for. Returns {slide_id: chart_path}."""
    charts_dir.mkdir(parents=True, exist_ok=True)
    out: dict[str, str] = {}
    for slide in analysis["slides"]:
        if slide["type"] == "kpi_trend":
            path = charts_dir / f"{slide['id']}.png"
            render_kpi_trend(slide, brand, path)
            out[slide["id"]] = str(path)
        elif slide["type"] == "ga4_summary":
            path = charts_dir / f"{slide['id']}.png"
            render_ga4_trend(slide, brand, path)
            out[slide["id"]] = str(path)
        elif slide["type"] == "yoy_trend":
            path = charts_dir / f"{slide['id']}.png"
            render_yoy_trend(slide, brand, path)
            out[slide["id"]] = str(path)
    return out
