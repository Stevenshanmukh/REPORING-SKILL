"""KPI definitions — named entries for the metrics that can drive a deck.

The skill supports a fixed set of well-defined "primary KPI" choices. Each
client config names one (`primary_kpi: CPA`), and that choice controls:

  * the trend chart's line series
  * the rightmost column of the period-over-period table
  * which derived metric column is referenced everywhere downstream

The registry is intentionally code-defined rather than YAML-driven. Adding a
new KPI is a one-line PR; it does not need an expression parser, because the
math for "cost per X" or "return on Y" is well-defined and stable. If a client
genuinely needs a bespoke formula, add it here as a named entry rather than
inviting a free-form formula string into config (which would invite both
typos and unsafe eval).

Resolution priority (analyze.py):
  1. Explicit client config (`primary_kpi: CPL`)
  2. Inferred from data (`conversion_value` column present → default to ROAS)
  3. Reasonable default (CPA)
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class KpiDef:
    """A primary-KPI choice the deck can be built around.

    `column` is the derived metric column produced by aggregate._add_derived_metrics.
    Two KPIs may share a column (e.g. CPA and CPL — same math, different label)
    because the difference between them is presentational, not arithmetic.

    `format` is a token consumed by deck.py's value formatter and chart axis
    formatter. Currently: "currency" ($X.XX), "ratio" (X.XXx), "percent" (X.X%).

    `lower_is_better` tells the deck which direction is good. CPA / CPL / CPM
    are cost metrics — lower is good. ROAS / ROI are return metrics — higher
    is good. Used for color-coding deltas in the pop_table.

    `requires` lists the raw input columns that must exist on the daily-perf
    frame for this KPI to be computable. Used by the inference step.
    """
    key: str               # config token — uppercase, e.g. "CPA"
    label: str             # display label on slides — e.g. "CPA"
    description: str       # one-liner — used for error messages and docs
    column: str            # derived metric column name (in aggregate output)
    format: str            # "currency" | "ratio" | "percent"
    lower_is_better: bool
    requires: tuple[str, ...]  # required raw input columns


# The registry. Add entries here when a new KPI is needed; nothing else has to
# change downstream as long as the formula is computed in aggregate.py.
KPI_REGISTRY: dict[str, KpiDef] = {
    "CPA": KpiDef(
        key="CPA", label="CPA",
        description="Cost per acquisition — spend divided by conversions",
        column="cpa", format="currency", lower_is_better=True,
        requires=("spend", "conversions"),
    ),
    "CPL": KpiDef(
        key="CPL", label="CPL",
        description="Cost per lead — same math as CPA, lead-gen naming",
        column="cpa",   # shares the column; only label differs
        format="currency", lower_is_better=True,
        requires=("spend", "conversions"),
    ),
    "CPM": KpiDef(
        key="CPM", label="CPM",
        description="Cost per mille — spend per 1,000 impressions (awareness)",
        column="cpm", format="currency", lower_is_better=True,
        requires=("spend", "impressions"),
    ),
    "ROAS": KpiDef(
        key="ROAS", label="ROAS",
        description="Return on ad spend — revenue divided by spend",
        column="roas", format="ratio", lower_is_better=False,
        requires=("spend", "conversion_value"),
    ),
    "ROI": KpiDef(
        key="ROI", label="ROI",
        description="Return on investment — (revenue - spend) / spend, %",
        column="roi", format="percent", lower_is_better=False,
        requires=("spend", "conversion_value"),
    ),
}


def resolve_kpi(cfg: dict, daily_columns: set[str] | None = None) -> KpiDef:
    """Pick the KPI for this deck, honoring config → inference → default.

    `daily_columns` is the set of columns available on daily_performance.
    Used for the inference step when config doesn't specify a KPI. Pass an
    empty set / None to skip inference and fall through to the default.
    """
    key = (cfg.get("primary_kpi") or "").strip().upper()
    if key:
        if key not in KPI_REGISTRY:
            options = ", ".join(sorted(KPI_REGISTRY))
            raise ValueError(
                f"primary_kpi={key!r} is not a known KPI. Valid options: {options}. "
                f"To add a new one, define it in scripts/lib/kpi.py."
            )
        return KPI_REGISTRY[key]

    if daily_columns and "conversion_value" in daily_columns:
        return KPI_REGISTRY["ROAS"]
    return KPI_REGISTRY["CPA"]


def format_value(kpi: KpiDef, value: float | None) -> str:
    """Render a KPI value in the form appropriate for its format token.

    None always renders as an em-dash so empty rows read cleanly. Sharing the
    formatter between charts and tables keeps the units consistent in a deck.
    """
    if value is None:
        return "—"
    fmt = kpi.format
    if fmt == "currency":
        return f"${value:,.2f}"
    if fmt == "ratio":
        return f"{value:.2f}x"
    if fmt == "percent":
        # `value` is expected to be a fraction (0.27 means 27%). For ROI this
        # matches the formula in aggregate.py.
        return f"{value * 100:.1f}%"
    return f"{value}"


def chart_tick_format(kpi: KpiDef) -> Callable[[float, int], str]:
    """Return a matplotlib tick formatter callable for this KPI's axis."""
    fmt = kpi.format
    if fmt == "currency":
        return lambda v, _: f"${v:,.0f}"
    if fmt == "ratio":
        return lambda v, _: f"{v:.1f}x"
    if fmt == "percent":
        return lambda v, _: f"{v * 100:.0f}%"
    return lambda v, _: f"{v:g}"
