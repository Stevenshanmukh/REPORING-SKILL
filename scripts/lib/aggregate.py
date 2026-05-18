"""Period-based aggregation (weekly Mon-Sun or monthly calendar months).

The skill produces decks at two cadences:

  * weekly  — Mon-Sun windows. Default. Labels like "May 4 - May 10".
  * monthly — calendar months (1st through last). Labels like "April 2026".

The shape of every aggregated payload is identical across cadences — the
only differences are the bucket boundaries and the labels. Downstream code
(analyze.py, charts.py, deck.py) is largely period-agnostic and just renders
whatever Period objects it's handed.

Default report period (when the user doesn't pass --period-end) is the most
recent COMPLETE period in the data:
  * weekly  — most recent Mon-Sun window where Sunday <= max(date)
  * monthly — most recent full calendar month strictly before the month
              containing max(date). In May 2026, "this month" means April 2026.
              This is intentional: a monthly deck is for a finished month, not
              an in-progress one.
"""
from __future__ import annotations
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Iterable, Literal

import calendar
import platform

import pandas as pd


PeriodKind = Literal["weekly", "monthly"]


def _is_windows() -> bool:
    return platform.system() == "Windows"


def _d_fmt() -> str:
    return "%#d" if _is_windows() else "%-d"


def _m_fmt() -> str:
    return "%#m" if _is_windows() else "%-m"


@dataclass(frozen=True)
class Period:
    """A single reporting bucket.

    `kind` decides bucket boundaries and label format. `start`/`end` are
    inclusive on both ends. For weekly: start=Monday, end=Sunday. For monthly:
    start=1st, end=last day of month.
    """
    start: date
    end: date
    kind: PeriodKind

    @property
    def label(self) -> str:
        """Long form: "May 4 - May 10, 2026" (weekly) or "April 2026" (monthly).

        Long-form labels show year explicitly so they're unambiguous when read
        out of context (in slide titles, file names, commentary references).
        """
        d = _d_fmt()
        if self.kind == "monthly":
            return self.start.strftime("%B %Y")
        return (f"{self.start.strftime(f'%b {d}')} - "
                f"{self.end.strftime(f'%b {d}, %Y')}")

    @property
    def short_label(self) -> str:
        """Compact form for table headers/x-axis ticks.

        Weekly: "5/4 - 5/10". Monthly: "Apr '26".
        """
        d = _d_fmt()
        m = _m_fmt()
        if self.kind == "monthly":
            return self.start.strftime("%b '%y")
        return (f"{self.start.strftime(f'{m}/{d}')} - "
                f"{self.end.strftime(f'{m}/{d}')}")

    @property
    def filename_tag(self) -> str:
        """Sortable token to embed in output filenames.

        Weekly: "2026-05-04" (Monday of the week — sortable, unambiguous).
        Monthly: "2026-04" (year-month).
        """
        if self.kind == "monthly":
            return self.start.strftime("%Y-%m")
        return self.start.isoformat()


# -------- period determination --------

def determine_report_period(daily_df: pd.DataFrame, *, kind: PeriodKind,
                            override_end: date | None = None) -> Period:
    """Pick the report's primary period of the requested kind.

    If `override_end` is given:
      * weekly  — anchor to the Mon-Sun window ending on that Sunday (or the
                  Sunday on/before that date if it isn't a Sunday).
      * monthly — anchor to the calendar month containing that date.
    Otherwise default to the most recent complete period in the data.
    """
    if kind == "weekly":
        return _determine_weekly(daily_df, override_end)
    if kind == "monthly":
        return _determine_monthly(daily_df, override_end)
    raise ValueError(f"Unknown period kind: {kind!r}")


def _determine_weekly(daily_df: pd.DataFrame, override_end: date | None) -> Period:
    if override_end is not None:
        sunday = override_end - timedelta(days=(override_end.weekday() - 6) % 7)
        return Period(start=sunday - timedelta(days=6), end=sunday, kind="weekly")

    if daily_df.empty or "date" not in daily_df.columns:
        raise ValueError("Cannot determine report week: daily_performance is empty.")
    latest = max(daily_df["date"].dropna())
    days_back = (latest.weekday() - 6) % 7
    sunday = latest - timedelta(days=days_back)
    return Period(start=sunday - timedelta(days=6), end=sunday, kind="weekly")


def _determine_monthly(daily_df: pd.DataFrame, override_end: date | None) -> Period:
    """Pick the most recent FULL calendar month.

    "Full" means: every day in the month is on/before the latest data date.
    In practice, in May we want April, never May-to-date. The user can override
    by passing --period-end pointing into a specific month.
    """
    if override_end is not None:
        return _month_period(override_end.year, override_end.month)

    if daily_df.empty or "date" not in daily_df.columns:
        raise ValueError("Cannot determine report month: daily_performance is empty.")
    latest = max(daily_df["date"].dropna())

    # If we don't have data through the last day of `latest`'s month, that month
    # is in-progress — step back one month. Otherwise step back one month anyway,
    # because a monthly report is for the most recent month that has CLOSED, not
    # the one we're currently in. Either way: report on (latest.month - 1).
    if latest.month == 1:
        return _month_period(latest.year - 1, 12)
    return _month_period(latest.year, latest.month - 1)


def _month_period(year: int, month: int) -> Period:
    last_day = calendar.monthrange(year, month)[1]
    return Period(start=date(year, month, 1), end=date(year, month, last_day),
                  kind="monthly")


def trailing_periods(report_period: Period, count: int) -> list[Period]:
    """Return `count` consecutive periods of the same kind ending with
    `report_period`, oldest first.
    """
    if report_period.kind == "weekly":
        return _trailing_weeks(report_period, count)
    if report_period.kind == "monthly":
        return _trailing_months(report_period, count)
    raise ValueError(f"Unknown period kind: {report_period.kind!r}")


def _trailing_weeks(report_period: Period, count: int) -> list[Period]:
    out: list[Period] = []
    for i in range(count - 1, -1, -1):
        start = report_period.start - timedelta(days=7 * i)
        out.append(Period(start=start, end=start + timedelta(days=6), kind="weekly"))
    return out


def _trailing_months(report_period: Period, count: int) -> list[Period]:
    # Walk backwards month by month from report_period.
    out: list[Period] = []
    y, m = report_period.start.year, report_period.start.month
    months = [(y, m)]
    for _ in range(count - 1):
        m -= 1
        if m == 0:
            m = 12
            y -= 1
        months.append((y, m))
    months.reverse()
    for (yy, mm) in months:
        out.append(_month_period(yy, mm))
    return out


# -------- aggregation --------

def aggregate_by_period(df: pd.DataFrame, periods: Iterable[Period]) -> pd.DataFrame:
    """Sum metric columns within each period. One row per period, in order.

    Missing dates contribute zeroes — important for sparse-conversion clients
    so the trend table doesn't gap out. Works identically for weekly and monthly
    inputs; the caller decides the bucket boundaries.
    """
    periods = list(periods)
    metric_cols = _numeric_metric_cols(df)
    rows = []
    for p in periods:
        if df.empty:
            slice_ = pd.DataFrame()
        else:
            mask = (df["date"] >= p.start) & (df["date"] <= p.end)
            slice_ = df.loc[mask]
        row = {
            "period_start": p.start, "period_end": p.end,
            "period_label": p.label, "period_short_label": p.short_label,
            "period_kind": p.kind,
        }
        for col in metric_cols:
            row[col] = float(slice_[col].sum()) if not slice_.empty else 0.0
        rows.append(row)
    out = pd.DataFrame(rows)
    return _add_derived_metrics(out)


def aggregate_window(df: pd.DataFrame, start: date, end: date,
                     group_by: list[str] | None = None) -> pd.DataFrame:
    """Sum metrics over a single date window, optionally grouped by extra dims.

    Period-agnostic — the caller passes start/end from whatever Period they're
    summarizing.
    """
    if df.empty or "date" not in df.columns:
        return pd.DataFrame()
    mask = (df["date"] >= start) & (df["date"] <= end)
    slice_ = df.loc[mask].copy()
    if slice_.empty:
        return pd.DataFrame()
    metric_cols = _numeric_metric_cols(slice_)
    if group_by:
        grouped = slice_.groupby(group_by, dropna=False)[metric_cols].sum().reset_index()
    else:
        grouped = slice_[metric_cols].sum().to_frame().T
    return _add_derived_metrics(grouped)


def _add_derived_metrics(df: pd.DataFrame) -> pd.DataFrame:
    """Compute CPC, CPA, CPM, CTR, ROAS, ROI where their inputs are present.

    All derived metrics are computed unconditionally when their input columns
    exist — the KPI registry decides which one gets the spotlight on a deck.
    Decoupling computation from selection means a single client can switch from
    CPA to CPL to ROAS without re-aggregating.
    """
    if df.empty:
        return df
    if "spend" in df.columns and "clicks" in df.columns:
        df["cpc"] = df.apply(
            lambda r: (r["spend"] / r["clicks"]) if r["clicks"] else 0.0, axis=1)
    if "spend" in df.columns and "conversions" in df.columns:
        df["cpa"] = df.apply(
            lambda r: (r["spend"] / r["conversions"]) if r["conversions"] else None, axis=1)
    if "spend" in df.columns and "impressions" in df.columns:
        # CPM convention: spend per 1,000 impressions. Undefined when
        # impressions == 0; emit None so charts gap rather than show $0.
        df["cpm"] = df.apply(
            lambda r: (1000.0 * r["spend"] / r["impressions"]) if r["impressions"] else None,
            axis=1)
    if "clicks" in df.columns and "impressions" in df.columns:
        df["ctr"] = df.apply(
            lambda r: (r["clicks"] / r["impressions"]) if r["impressions"] else 0.0, axis=1)
    if "conversion_value" in df.columns and "spend" in df.columns:
        df["roas"] = df.apply(
            lambda r: (r["conversion_value"] / r["spend"]) if r["spend"] else 0.0, axis=1)
        # ROI as a fraction (0.27 means +27%). The deck's percent formatter
        # converts to display form. Undefined when spend == 0.
        df["roi"] = df.apply(
            lambda r: ((r["conversion_value"] - r["spend"]) / r["spend"]) if r["spend"] else None,
            axis=1)
    return df


def _numeric_metric_cols(df: pd.DataFrame) -> list[str]:
    """All numeric, summable columns in the frame, excluding identifiers and dims."""
    if df.empty:
        return []
    EXCLUDE = {"date", "datasource", "campaign", "country", "region", "city",
               "search_term", "query",
               "period_start", "period_end", "period_label", "period_short_label",
               "period_kind",
               # legacy column names from the weekly-only era — kept here so a
               # mixed-version cache or test fixture won't get summed.
               "week_start", "week_end", "week_label", "week_short_label",
               # Derived metrics — these are computed from primary metrics by
               # _add_derived_metrics. Summing them would produce nonsense
               # (e.g. summed CPAs don't equal a true period CPA).
               "cpc", "cpa", "cpm", "ctr", "roas", "roi", "position", "avg_cpc"}
    out = []
    for col in df.columns:
        if col in EXCLUDE:
            continue
        if pd.api.types.is_numeric_dtype(df[col]):
            out.append(col)
    return out


def pop_delta(curr: float | None, prev: float | None) -> float | None:
    """Period-over-period delta: (curr - prev) / prev, or None if not computable.

    "WoW" in weekly mode and "MoM" in monthly mode are the same arithmetic;
    only the labels differ.
    """
    if curr is None or prev is None:
        return None
    if prev == 0:
        return None
    return (curr - prev) / prev
