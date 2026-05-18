"""Sanity checks on the loaded + aggregated data before chart/table assembly.

These flags surface in `analysis.json["data_quality"]` and the warning/error
ones render as small footnotes on relevant slides (so the strategist reading
the deck sees the caveat in-context rather than digging into Stage 1's stdout).

The four checks today, with the reasoning behind each:

  1. Negative volume metrics. Clicks, spend, impressions, conversions should
     never be negative. If they are, it's almost certainly a data-export bug
     (e.g. Bing's "refund" rows leaking through) — flag as ERROR so the user
     can investigate before sending to a client.

  2. CPA / conversion outliers (>5× trailing-4-period median). Catches the
     "single-conversion week makes CPA look like it spiked to $400" case
     before the chart's tooltip does. WARNING severity — render in deck but
     don't refuse the run; the strategist may want to keep the spike visible.

  3. impressions=0 but clicks>0. Physically impossible — Bing occasionally
     emits these rows from delayed-reporting buckets. WARNING.

  4. impressions>0 and clicks>0 but spend=0. Usually means a managed-bid
     campaign at a $0 floor or, more often, a column export glitch. WARNING.

Adding a new check is a one-function add: write a `_check_*` that takes the
context dict and returns a list of flag dicts, then register it in `CHECKS`.
"""
from __future__ import annotations
from typing import Any
import pandas as pd


# Severity levels — keep these short and stable since deck.py reads them.
SEV_ERROR = "error"      # Refuse to send a deck with these (rendered in red).
SEV_WARNING = "warning"  # Render as slide footnote.
SEV_INFO = "info"        # Carried in JSON for audit, not rendered.


def run_checks(daily: pd.DataFrame, weekly_or_monthly: pd.DataFrame,
                kpi_column: str) -> dict[str, Any]:
    """Run every registered quality check and aggregate the flags.

    `daily` is the raw daily_performance frame; `weekly_or_monthly` is the
    aggregated frame the deck is built from (trailing 12 periods). `kpi_column`
    is the derived metric column for the deck's primary KPI ('cpa', 'roas', ...).
    """
    flags: list[dict[str, Any]] = []
    for check in CHECKS:
        try:
            flags.extend(check(daily, weekly_or_monthly, kpi_column))
        except Exception as exc:
            # A flaky check shouldn't fail the whole run — log as INFO so it
            # shows up in JSON, and move on.
            flags.append({
                "type": "check_error",
                "severity": SEV_INFO,
                "message": f"Quality check {check.__name__} raised: {exc!r}",
                "slides": [],
            })
    return {"flags": flags}


# -------- individual checks --------

def _check_negative_volume(daily: pd.DataFrame, periodic: pd.DataFrame,
                            kpi_column: str) -> list[dict[str, Any]]:
    """Negative spend/clicks/impressions/conversions — almost certainly an
    export artifact (e.g. refund rows). Flag at row-level granularity so the
    user can locate it in the source.
    """
    flags = []
    cols = ("spend", "clicks", "impressions", "conversions")
    for col in cols:
        if col not in daily.columns:
            continue
        bad = daily[daily[col] < 0]
        if bad.empty:
            continue
        # Render one flag per metric column; mention the first offending date
        # since listing every row would overwhelm the footnote.
        first = bad.iloc[0]
        date_str = first["date"].isoformat() if hasattr(first.get("date"), "isoformat") else str(first.get("date"))
        flags.append({
            "type": "negative_volume",
            "severity": SEV_ERROR,
            "metric": col,
            "rows_affected": int(len(bad)),
            "first_offender_date": date_str,
            "message": (f"{len(bad)} row(s) with negative {col} "
                        f"(first: {date_str}). Likely an export artifact — verify before sending."),
            # These belong on whichever slide most prominently surfaces the metric.
            "slides": _slides_for_metric(col),
        })
    return flags


def _check_kpi_outlier(daily: pd.DataFrame, periodic: pd.DataFrame,
                       kpi_column: str) -> list[dict[str, Any]]:
    """Latest period's KPI > 5× the trailing 4-period median. Common with
    sparse-conversion lead-gen clients when a single low-conversion week
    pulls CPA into the stratosphere.

    The baseline drops leading zero-spend periods (young accounts whose
    trailing window is mostly pre-launch padding) so the median reflects
    actual operating history rather than synthetic gaps.
    """
    if periodic.empty or kpi_column not in periodic.columns or len(periodic) < 2:
        return []
    active = _strip_pre_launch(periodic)
    series = active[kpi_column].dropna()
    if len(series) < 2:
        return []
    latest = series.iloc[-1]
    if latest is None or pd.isna(latest):
        return []
    baseline = series.iloc[-5:-1] if len(series) >= 5 else series.iloc[:-1]
    if baseline.empty:
        return []
    median = float(baseline.median())
    if median <= 0:
        return []
    if float(latest) >= 5 * median:
        return [{
            "type": "kpi_outlier",
            "severity": SEV_WARNING,
            "metric": kpi_column,
            "latest": round(float(latest), 2),
            "trailing_4_median": round(median, 2),
            "message": (f"Latest-period {kpi_column.upper()} ({latest:.2f}) is "
                        f">5× the trailing 4-period median ({median:.2f}). "
                        "Likely a volume-noise read rather than an efficiency break."),
            "slides": ["kpi_trend", "pop_table"],
        }]
    return []


def _check_conversion_outlier(daily: pd.DataFrame, periodic: pd.DataFrame,
                               kpi_column: str) -> list[dict[str, Any]]:
    """Latest period's conversion count > 5× the trailing 4-period median.

    Same pre-launch trim as the KPI outlier check: young accounts whose
    trailing window is mostly synthetic zeros would always trip a >5× rule
    against a zero-padded baseline. The fix is to compute the baseline only
    over periods where the account was actually running.
    """
    if periodic.empty or "conversions" not in periodic.columns or len(periodic) < 2:
        return []
    active = _strip_pre_launch(periodic)
    series = active["conversions"].dropna()
    if len(series) < 2:
        return []
    latest = series.iloc[-1]
    baseline = series.iloc[-5:-1] if len(series) >= 5 else series.iloc[:-1]
    if baseline.empty:
        return []
    median = float(baseline.median())
    if median <= 0:
        return []
    if float(latest) >= 5 * median:
        return [{
            "type": "conversion_outlier",
            "severity": SEV_WARNING,
            "metric": "conversions",
            "latest": int(latest),
            "trailing_4_median": round(median, 1),
            "message": (f"Latest-period conversions ({int(latest)}) are "
                        f">5× the trailing 4-period median ({median:.1f}). "
                        "Worth confirming this is real demand and not a tracking dupe."),
            "slides": ["kpi_trend", "pop_table"],
        }]
    return []


def _strip_pre_launch(periodic: pd.DataFrame) -> pd.DataFrame:
    """Drop leading rows where spend == 0 — these represent pre-launch
    periods whose presence in the trailing window would skew medians and
    fire false-positive outlier warnings for any young account.

    Mirrors the trim logic in analyze.py so chart/table baselines and
    quality-check baselines agree on "when this account started running."
    """
    if periodic.empty or "spend" not in periodic.columns:
        return periodic
    nonzero = periodic["spend"] > 0
    if not nonzero.any():
        return periodic
    first_idx = nonzero.idxmax()
    return periodic.loc[first_idx:].reset_index(drop=True)


def _check_clicks_without_impressions(daily: pd.DataFrame, periodic: pd.DataFrame,
                                       kpi_column: str) -> list[dict[str, Any]]:
    """impressions=0 but clicks>0 — physically impossible, usually a Bing
    delayed-reporting artifact. Warning rather than error since these rows
    typically don't materially distort weekly totals.
    """
    if daily.empty or "impressions" not in daily.columns or "clicks" not in daily.columns:
        return []
    bad = daily[(daily["impressions"] == 0) & (daily["clicks"] > 0)]
    if bad.empty:
        return []
    first = bad.iloc[0]
    date_str = first["date"].isoformat() if hasattr(first.get("date"), "isoformat") else str(first.get("date"))
    return [{
        "type": "clicks_without_impressions",
        "severity": SEV_WARNING,
        "rows_affected": int(len(bad)),
        "first_offender_date": date_str,
        "message": (f"{len(bad)} row(s) record clicks with zero impressions "
                    f"(first: {date_str}). Likely a reporting-delay artifact."),
        "slides": ["pop_table", "campaign_perf"],
    }]


def _check_clicks_without_spend(daily: pd.DataFrame, periodic: pd.DataFrame,
                                 kpi_column: str) -> list[dict[str, Any]]:
    """impressions>0 + clicks>0 but spend=0 — typically a column-export glitch
    or a $0-floor managed-bid line. Worth surfacing but rarely material.
    """
    if daily.empty or not {"impressions", "clicks", "spend"}.issubset(daily.columns):
        return []
    bad = daily[(daily["impressions"] > 0) & (daily["clicks"] > 0) & (daily["spend"] == 0)]
    if bad.empty:
        return []
    first = bad.iloc[0]
    date_str = first["date"].isoformat() if hasattr(first.get("date"), "isoformat") else str(first.get("date"))
    return [{
        "type": "clicks_without_spend",
        "severity": SEV_WARNING,
        "rows_affected": int(len(bad)),
        "first_offender_date": date_str,
        "message": (f"{len(bad)} row(s) record clicks with zero spend "
                    f"(first: {date_str}). Check whether the spend column "
                    "is missing from a platform export."),
        "slides": ["pop_table"],
    }]


# Registry. Order doesn't matter — flags are aggregated.
CHECKS = [
    _check_negative_volume,
    _check_kpi_outlier,
    _check_conversion_outlier,
    _check_clicks_without_impressions,
    _check_clicks_without_spend,
]


def _slides_for_metric(col: str) -> list[str]:
    """Which slides should carry a footnote when a flag pertains to `col`."""
    return {
        "spend": ["kpi_trend", "pop_table", "campaign_perf"],
        "clicks": ["pop_table", "campaign_perf", "search_terms"],
        "impressions": ["pop_table", "geo"],
        "conversions": ["kpi_trend", "pop_table", "campaign_perf"],
    }.get(col, ["pop_table"])
