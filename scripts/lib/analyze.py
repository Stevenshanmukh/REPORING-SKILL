"""Decide which slides apply and build per-slide data payloads.

The output is the canonical `analysis.json` consumed by Claude (for commentary)
and by `build_deck.py` (for assembly). The build script does no conditional
logic — it just iterates `slides[]` in order. All eligibility decisions live
here in `build_analysis`, in one place, where they're easy to audit and adjust.

This module is period-aware (weekly vs monthly) and registry-driven:

  * The set of slides emitted comes from `slide_registry.SLIDE_REGISTRY`.
  * Slide eligibility = data presence ∧ ¬force_skip, OR force_include override.
  * The headline KPI comes from `kpi.resolve_kpi` (config → inference → default).
  * Table columns come from `columns.resolve_columns` (config → sensible default).

Result: dropping a new CSV (e.g. shopping_performance.csv) doesn't require
touching this file once its builder is registered. A new client config that
wants different columns or a different KPI doesn't require code changes.
"""
from __future__ import annotations
from datetime import date
from typing import Any

import pandas as pd

from . import aggregate
from . import currency as currency_mod
from . import quality
from .aggregate import Period


class EmptyDataError(ValueError):
    """Raised when daily_performance has no rows. Distinguishable from generic
    ValueError so generate_data.py can render a filter-aware message before
    exiting cleanly.
    """


# Sentinel for "builder ran but produced no slide, here's why" — surfaced in
# analysis['skipped_slides'] so the user can see e.g. "yoy_compare skipped
# because account has no same-month-last-year data." Compare with returning
# None, which means "this slide silently doesn't apply" (e.g. ga4_context
# when GA4 data is empty — no point logging the obvious).
def skipped(reason: str, recommendation: str | None = None) -> dict:
    out = {"_skipped": True, "reason": reason}
    if recommendation:
        out["recommendation"] = recommendation
    return out


def _is_skip(payload) -> bool:
    return isinstance(payload, dict) and payload.get("_skipped") is True
from .columns import (
    ColumnSpec, resolve_columns,
    DEFAULT_POP_TABLE_COLUMNS, DEFAULT_CAMPAIGN_COLUMNS, DEFAULT_GEO_COLUMNS,
)
from .kpi import KpiDef, resolve_kpi
from .slide_registry import SLIDE_REGISTRY, known_tables, resolve_slide_aliases


# -------- period-aware label helpers --------

def _delta_acronym(kind: str) -> str:
    return "MoM" if kind == "monthly" else "WoW"


def _previous_window_label(kind: str) -> str:
    return "Previous Month" if kind == "monthly" else "Previous Week"


def _period_word(kind: str) -> str:
    return "Month" if kind == "monthly" else "Week"


# -------- public entry point --------

def build_analysis(tables: dict[str, pd.DataFrame], cfg: dict[str, Any],
                   *, period_kind: str,
                   override_period_end: date | None = None,
                   include_slides: list[str] | None = None,
                   exclude_slides: list[str] | None = None) -> dict[str, Any]:
    """Build analysis.json payload for the given client + period kind.

    `period_kind` is either "weekly" or "monthly". The caller (generate_data.py)
    resolves this from the CLI flag and/or client config.

    `include_slides` / `exclude_slides` are CLI-only, per-invocation slide
    filters that layer on top of config-level force_include / force_skip.
    Names can be canonical slide ids ("kpi_trend") or short aliases ("trend",
    "wow", "campaigns") — `resolve_slide_aliases` normalizes them.

    Semantics when `include_slides` is set: only the requested slide ids are
    eligible, in addition to slides flagged always_built (title, recap). A
    user asking for "just trend and campaigns" still gets the title and recap
    so the deck reads as a deck rather than a fragment.
    """
    daily = tables.get("daily_performance", pd.DataFrame())
    if daily.empty:
        # Could be: no data at all, or a source filter that removed every row.
        # generate_data.py inspects the active filters and prints the right
        # user-facing message before exiting.
        raise EmptyDataError(
            "daily_performance is empty — cannot build a report. "
            "Either the source has no data, or an active filter removed all rows."
        )

    period = aggregate.determine_report_period(
        daily, kind=period_kind, override_end=override_period_end)
    trailing_12 = aggregate.trailing_periods(period, 12)
    trailing_6 = aggregate.trailing_periods(period, 6)
    prev_period = trailing_12[-2] if len(trailing_12) >= 2 else None

    by_period_12 = aggregate.aggregate_by_period(daily, trailing_12)
    by_period_6 = aggregate.aggregate_by_period(daily, trailing_6)

    totals_this = _row_to_dict(by_period_6.iloc[-1]) if not by_period_6.empty else {}
    totals_prev = _row_to_dict(by_period_6.iloc[-2]) if len(by_period_6) >= 2 else {}

    # Resolve the primary KPI: config → inferred from data → default. Pass
    # the daily-frame columns so inference can pick ROAS when conversion_value
    # is present.
    kpi = resolve_kpi(cfg, daily_columns=set(daily.columns))

    delta_acr = _delta_acronym(period.kind)

    currency_code = cfg.get("currency", "USD")
    currency_symbol = currency_mod.symbol_for(currency_code)

    analysis: dict[str, Any] = {
        "client": {
            "name": cfg["client_name"],
            "short_name": cfg["client_short_name"],
            "website": cfg.get("client_website"),
            "primary_kpi": kpi.key,
            "primary_kpi_label": kpi.label,
            "primary_kpi_format": kpi.format,
            "conversion_label": cfg.get("conversion_label", "Conversions"),
            "currency_code": currency_code,
            "currency_symbol": currency_symbol,
        },
        "report_period": {
            "kind": period.kind,
            "start": period.start.isoformat(),
            "end": period.end.isoformat(),
            "label": period.label,
            "short_label": period.short_label,
            "filename_tag": period.filename_tag,
            "delta_acronym": delta_acr,
        },
        "previous_period": (
            {
                "kind": prev_period.kind,
                "start": prev_period.start.isoformat(),
                "end": prev_period.end.isoformat(),
                "label": prev_period.label,
            } if prev_period is not None else None
        ),
        "totals_this_period": totals_this,
        "totals_prev_period": totals_prev,
        "pop_deltas": _compute_pop_deltas(totals_this, totals_prev),
        "slides": [],
        "skipped_data": _detect_skipped_data(tables),
        # Slides the skill TRIED to build but couldn't, with reasons. Distinct
        # from skipped_data (which is about unrecognized input tables). A
        # young account will see yoy_compare and yoy_trend in here until
        # enough history accumulates.
        "skipped_slides": [],
        # Sanity-check flags. Anything with severity warning/error renders as
        # a footnote on the relevant slide(s) so the strategist sees the
        # caveat in-context, not just in Stage 1 logs.
        "data_quality": quality.run_checks(daily, by_period_12, kpi.column),
    }

    # Build slides by walking the registry. The builder context bundles up
    # everything any builder might need so each one's signature stays simple.
    ctx = _BuilderCtx(
        tables=tables, cfg=cfg, period=period,
        prev_period=prev_period,
        trailing_12=trailing_12, trailing_6=trailing_6,
        by_period_12=by_period_12, by_period_6=by_period_6,
        kpi=kpi, currency_symbol=currency_symbol,
    )

    # Two layers of slide filtering:
    #   1. Config-level (force_skip / force_include) — persistent client policy
    #   2. CLI-level (include_slides / exclude_slides) — per-invocation override
    # Resolution: CLI exclude wins over CLI include wins over config force_include
    # wins over config force_skip. Always-built slides (title, recap) survive
    # an include-only filter so the deck still has structural chrome.
    config_skip = set(cfg.get("force_skip") or [])
    config_include = set(cfg.get("force_include") or [])
    cli_include = set(resolve_slide_aliases(include_slides)) if include_slides else None
    cli_exclude = set(resolve_slide_aliases(exclude_slides)) if exclude_slides else set()

    builders = _builders_by_name()
    for spec in SLIDE_REGISTRY:
        # 0. Period kind gate — monthly-only slides quietly disappear in weekly
        #    decks (no skip log needed; their absence at weekly cadence is by design).
        if spec.period_kinds is not None and period_kind not in spec.period_kinds:
            continue
        # 1. CLI exclude is unconditional (per-invocation choice the user made).
        if spec.slide_id in cli_exclude:
            continue
        # 2. CLI include — when set, restricts the eligible set. Always-built
        #    slides survive so the deck doesn't lose its title/recap.
        if cli_include is not None and not spec.always_built and spec.slide_id not in cli_include:
            continue
        # 3. Config skip (lower priority than CLI include).
        if spec.slide_id in config_skip and (cli_include is None or spec.slide_id not in cli_include):
            continue
        # 4. Gate on data presence unless the slide is always-built or forced in.
        if not spec.always_built and spec.slide_id not in config_include and (
                cli_include is None or spec.slide_id not in cli_include):
            table = tables.get(spec.required_table or "", pd.DataFrame())
            if table.empty:
                continue
        builder = builders.get(spec.builder_name)
        if builder is None:
            raise RuntimeError(
                f"Slide registry references {spec.builder_name!r} but no such "
                f"function exists in analyze.py. Add it or remove the registry entry."
            )
        result = builder(ctx)
        if result is None:
            continue
        if _is_skip(result):
            # Explicit skip-with-reason — log it so the user sees why an
            # expected slide didn't appear. Distinguished from silent skip
            # (None) which is for slides whose absence is unremarkable.
            analysis["skipped_slides"].append({
                "slide_id": spec.slide_id,
                "reason": result["reason"],
                **({"recommendation": result["recommendation"]}
                   if "recommendation" in result else {}),
            })
            continue
        analysis["slides"].append(result)

    return analysis


# -------- builder context --------

class _BuilderCtx:
    """Bundle of state any per-slide builder might want. Saves us from passing
    a different combination of args into every builder.
    """
    def __init__(self, *, tables, cfg, period, prev_period,
                 trailing_12, trailing_6, by_period_12, by_period_6, kpi,
                 currency_symbol: str = "$"):
        self.tables: dict[str, pd.DataFrame] = tables
        self.cfg: dict[str, Any] = cfg
        self.period: Period = period
        self.prev_period: Period | None = prev_period
        self.trailing_12: list[Period] = trailing_12
        self.trailing_6: list[Period] = trailing_6
        self.by_period_12: pd.DataFrame = by_period_12
        self.by_period_6: pd.DataFrame = by_period_6
        self.kpi: KpiDef = kpi
        self.currency_symbol: str = currency_symbol

    @property
    def kind(self) -> str:
        return self.period.kind

    @property
    def period_word(self) -> str:
        return _period_word(self.kind)


def _builders_by_name() -> dict[str, Any]:
    """Map registry builder_name strings to the actual functions in this module."""
    return {
        "_build_title": _build_title,
        "_build_yoy_compare": _build_yoy_compare,
        "_build_kpi_trend": _build_kpi_trend,
        "_build_pop_table": _build_pop_table,
        "_build_campaign_perf": _build_campaign_perf,
        "_build_nonbrand_campaign_perf": _build_nonbrand_campaign_perf,
        "_build_search_terms": _build_search_terms,
        "_build_geo": _build_geo,
        "_build_ga4_context": _build_ga4_context,
        "_build_search_console": _build_search_console,
        "_build_yoy_trend": _build_yoy_trend,
        "_build_recap": _build_recap,
    }


# -------- per-slide builders --------

def _build_title(ctx: _BuilderCtx) -> dict[str, Any]:
    cadence_word = "Monthly" if ctx.kind == "monthly" else "Weekly"
    return {
        "id": "title",
        "type": "title",
        "title": f"{ctx.cfg['client_name']} — {cadence_word} Performance",
        "subtitle": ctx.period.label,
    }


# Default metric column set for the YoY same-month comparison. Same canonical
# ids the column registry understands, so a client config can override with
# the same vocabulary as pop_table_columns.
DEFAULT_YOY_COMPARE_METRICS = ["spend", "clicks", "conversions", "kpi"]


def _build_yoy_compare(ctx: _BuilderCtx) -> dict[str, Any] | None:
    """Same-month YoY comparison: a transposed table where each row is a metric
    and columns are [Metric label, last year value, this year value, YoY %].

    Skips with a logged reason in three cases:
      1. Partial-month run — the report's month hasn't closed yet (current
         month). Reason: a partial-vs-full YoY comparison would be misleading;
         either the user should re-run for the prior full month, or we'd need
         a period-equivalent comparison (May 1-14 2025 vs May 1-14 2026)
         which we don't do today.
      2. No data exists for the same month last year — typical for accounts
         under 12 months old. Naturally resolves itself once history accrues.
      3. The slide config is empty / all metrics unresolvable.

    The slide payload also flags the comparison-period activity level via
    `low_baseline_warning` so commentary can call it out when last year's
    same-month had near-zero spend (which makes YoY % volatile).
    """
    daily = ctx.tables.get("daily_performance", pd.DataFrame())
    if daily.empty or "date" not in daily.columns:
        return None

    period = ctx.period
    latest_data_date = max(daily["date"].dropna())

    # Partial-month detection: the report period extends past the data we have.
    # In default monthly mode the aggregator picks the most recent FULL month,
    # so this only trips when --period-end was used to anchor an in-progress month.
    if period.end > latest_data_date:
        return skipped(
            reason=(f"Report period {period.label} is partial — data ends "
                    f"{latest_data_date.isoformat()}, before the month closes. "
                    "Partial-vs-full YoY would be misleading."),
            recommendation="Run the deck for the prior full month to enable YoY comparison.",
        )

    # Same month, one year earlier
    prev_year = period.start.year - 1
    prev_start = period.start.replace(year=prev_year)
    # Use the period.end day-of-month from last year. For Feb 29 in a leap year,
    # replace(year=...) raises; fall back to last day of that month.
    try:
        prev_end = period.end.replace(year=prev_year)
    except ValueError:
        from calendar import monthrange
        last_day = monthrange(prev_year, period.end.month)[1]
        prev_end = period.end.replace(year=prev_year, day=last_day)

    prev_window = daily[(daily["date"] >= prev_start) & (daily["date"] <= prev_end)]
    if prev_window.empty:
        return skipped(
            reason=(f"No data for {prev_start.strftime('%B %Y')} — same-month-last-year "
                    "comparison unavailable for this account."),
            recommendation=("This slide will start appearing automatically once the "
                            "account has 12+ months of history."),
        )

    # Aggregate both windows. aggregate_window with no group_by returns a single-
    # row frame with sums of every numeric column plus derived KPIs.
    this_agg = aggregate.aggregate_window(daily, period.start, period.end)
    prev_agg = aggregate.aggregate_window(daily, prev_start, prev_end)
    if this_agg.empty or prev_agg.empty:
        return skipped(
            reason=f"Aggregation produced empty results for {prev_start.strftime('%B %Y')} or {period.label}.",
        )

    this_row = this_agg.iloc[0]
    prev_row = prev_agg.iloc[0]

    kpi = ctx.kpi
    metric_ids = ctx.cfg.get("yoy_compare_metrics") or DEFAULT_YOY_COMPARE_METRICS
    cols = resolve_columns(
        metric_ids, kpi_column_id=kpi.key.lower(),
        conversion_label=ctx.cfg.get("conversion_label"),
        period_word=ctx.period_word,
    )

    rows: list[dict[str, Any]] = []
    for col in cols:
        if not col.can_show_delta:
            # Identifier-style columns (period, campaign, location) don't make
            # sense as YoY metric rows — skip rather than render a nonsense row.
            continue
        # The kpi column reads from analysis-time `kpi` field; for the
        # aggregated frame, that maps back to the actual KPI column name.
        source = kpi.column if col.field == "kpi" else col.field
        prev_v = float(prev_row[source]) if source in prev_row and pd.notna(prev_row[source]) else None
        this_v = float(this_row[source]) if source in this_row and pd.notna(this_row[source]) else None
        delta = aggregate.pop_delta(this_v, prev_v)
        rows.append({
            "metric_id": col.id,
            "metric_label": col.header,
            "format": col.format,
            "prev_value": prev_v,
            "this_value": this_v,
            "yoy_delta": delta,
        })

    if not rows:
        return skipped(reason="No comparable metrics resolved for yoy_compare.")

    # Flag thin-baseline situation so commentary can soften YoY language.
    low_baseline = False
    if "spend" in prev_row and pd.notna(prev_row.get("spend")):
        # Heuristic: < $100 in same-month-last-year spend means percentages
        # will swing wildly even on small absolute moves.
        low_baseline = float(prev_row["spend"]) < 100.0

    prev_label = prev_start.strftime("%B %Y")
    return {
        "id": "yoy_compare",
        "type": "yoy_compare",
        "title": f"Year-Over-Year — {period.label} vs {prev_label}",
        "primary_kpi": kpi.key,
        "primary_kpi_label": kpi.label,
        "currency_symbol": ctx.currency_symbol,
        "period_kind": ctx.kind,
        "this_period_label": period.label,
        "prev_period_label": prev_label,
        "columns": [
            {"header": "Metric", "align": "left"},
            {"header": prev_label, "align": "right"},
            {"header": period.label, "align": "right"},
            {"header": "YoY", "align": "right"},
        ],
        "rows": rows,
        "low_baseline_warning": low_baseline,
    }


def _build_kpi_trend(ctx: _BuilderCtx) -> dict[str, Any]:
    kpi = ctx.kpi
    period_word = ctx.period_word
    by_period_12 = ctx.by_period_12

    if by_period_12.empty:
        return {"id": "kpi_trend", "type": "kpi_trend",
                "title": f"12-{period_word} Spend & {kpi.label}",
                "primary_kpi": kpi.key, "primary_kpi_label": kpi.label,
                "primary_kpi_format": kpi.format,
                "period_kind": ctx.kind,
                "periods": [], "spend_by_period": [], "kpi_by_period": []}

    trimmed = _trim_leading_zero(by_period_12, anchor="spend")
    n = len(trimmed)
    title = f"{n}-{period_word} Spend & {kpi.label}"

    return {
        "id": "kpi_trend",
        "type": "kpi_trend",
        "title": title,
        "primary_kpi": kpi.key,
        "primary_kpi_label": kpi.label,
        "primary_kpi_format": kpi.format,
        "currency_symbol": ctx.currency_symbol,
        "period_kind": ctx.kind,
        "periods": [w for w in trimmed["period_short_label"].tolist()],
        "spend_by_period": [round(float(v), 2) for v in trimmed["spend"].tolist()],
        "kpi_by_period": [
            (round(float(v), 4) if pd.notna(v) else None)
            for v in trimmed[kpi.column].tolist()
        ] if kpi.column in trimmed.columns else [None] * n,
        "conversions_by_period": (
            [int(v) for v in trimmed["conversions"].tolist()]
            if "conversions" in trimmed.columns else []
        ),
    }


def _build_pop_table(ctx: _BuilderCtx) -> dict[str, Any]:
    kpi = ctx.kpi
    period_word = ctx.period_word
    delta_acr = _delta_acronym(ctx.kind)

    by_period_6 = _trim_leading_zero(ctx.by_period_6, anchor="spend").reset_index(drop=True)

    column_ids = ctx.cfg.get("pop_table_columns") or DEFAULT_POP_TABLE_COLUMNS
    columns = resolve_columns(
        column_ids,
        kpi_column_id=kpi.key.lower(),
        conversion_label=ctx.cfg.get("conversion_label"),
        period_word=period_word,
    )

    rows = []
    for i, r in by_period_6.iterrows():
        row = {
            "period": r["period_short_label"],
            "is_latest": (i == len(by_period_6) - 1),
            # KPI value goes into a normalized "kpi" field so the "kpi" column
            # spec can read it regardless of which actual KPI is in play.
            "kpi": (round(float(r[kpi.column]), 4) if kpi.column in r and pd.notna(r[kpi.column]) else None),
        }
        # Copy through any raw metric columns the row has — the column renderer
        # picks what it needs by spec.field.
        for raw in ("spend", "clicks", "impressions", "conversions",
                    "conversion_value", "cpc", "cpm", "ctr"):
            if raw in r:
                v = r[raw]
                row[raw] = (None if pd.isna(v) else
                            (int(v) if raw in ("clicks", "impressions", "conversions") else float(v)))
        rows.append(row)

    if len(rows) >= 2:
        latest, prev = rows[-1], rows[-2]
        # Compute period-over-period deltas for whichever metric columns the
        # table actually surfaces — saves us computing deltas no one looks at.
        deltas: dict[str, float | None] = {}
        for col in columns:
            if not col.can_show_delta:
                continue
            curr_v = latest.get(col.field)
            prev_v = prev.get(col.field)
            deltas[col.id] = aggregate.pop_delta(curr_v, prev_v)
        latest["pop_deltas"] = deltas

    return {
        "id": "pop_table",
        "type": "pop_table",
        "title": f"{period_word}-Over-{period_word} Performance",
        "primary_kpi": kpi.key,
        "primary_kpi_label": kpi.label,
        "primary_kpi_format": kpi.format,
        "period_kind": ctx.kind,
        "delta_acronym": delta_acr,
        "columns": [_column_to_dict(c, kpi) for c in columns],
        "rows": rows,
    }


def _build_campaign_perf(ctx: _BuilderCtx) -> dict[str, Any] | None:
    df = ctx.tables.get("campaign_performance", pd.DataFrame())
    if df.empty:
        return None
    grouped = aggregate.aggregate_window(
        df, ctx.period.start, ctx.period.end, group_by=["campaign"])
    if grouped.empty:
        return None
    grouped = grouped.sort_values("spend", ascending=False)
    return _campaign_slide_payload(
        slide_id="campaign_perf",
        title=f"Campaign Performance — {_previous_window_label(ctx.kind)}",
        grouped=grouped, ctx=ctx,
    )


def _build_nonbrand_campaign_perf(ctx: _BuilderCtx) -> dict[str, Any] | None:
    """Only emit when there are 2+ non-brand campaigns. With 1 or 0 the slide
    duplicates the main campaign slide; skip rather than show a near-empty top-10.

    Also skipped silently for clients that don't use brand/non-brand naming
    conventions at all (no `nonbrand_marker` configured) — the concept of a
    non-brand slide doesn't apply to ecommerce, awareness, or programmatic
    clients whose campaigns aren't split that way.
    """
    df = ctx.tables.get("campaign_performance", pd.DataFrame())
    if df.empty:
        return None
    markers = ctx.cfg.get("nonbrand_marker") or []
    if not markers:
        return None
    nb_df = df[_campaign_matches_any(df["campaign"], markers)]
    grouped = aggregate.aggregate_window(
        nb_df, ctx.period.start, ctx.period.end, group_by=["campaign"])
    if grouped.empty or len(grouped) < 2:
        return None
    grouped = grouped.sort_values("spend", ascending=False).head(10)
    return _campaign_slide_payload(
        slide_id="nonbrand_campaign_perf",
        title="Non-Brand Campaign Performance",
        grouped=grouped, ctx=ctx,
    )


def _campaign_slide_payload(*, slide_id: str, title: str,
                            grouped: pd.DataFrame, ctx: _BuilderCtx) -> dict[str, Any]:
    """Shared shape for the campaign-style slides — one row per campaign with
    config-driven columns just like the pop_table.
    """
    kpi = ctx.kpi
    column_ids = ctx.cfg.get("campaign_columns") or DEFAULT_CAMPAIGN_COLUMNS
    columns = resolve_columns(
        column_ids,
        kpi_column_id=kpi.key.lower(),
        conversion_label=ctx.cfg.get("conversion_label"),
        period_word=ctx.period_word,
    )
    rows = []
    for _, r in grouped.iterrows():
        row = {
            "campaign": r["campaign"],
            "kpi": (round(float(r[kpi.column]), 4)
                    if kpi.column in r and pd.notna(r.get(kpi.column))
                    else None),
        }
        for raw in ("spend", "clicks", "impressions", "conversions",
                    "conversion_value", "cpc", "cpm", "ctr"):
            if raw in r:
                v = r[raw]
                row[raw] = (None if pd.isna(v) else
                            (int(v) if raw in ("clicks", "impressions", "conversions") else float(v)))
        rows.append(row)
    return {
        "id": slide_id,
        "type": "campaign_table",
        "title": title,
        "primary_kpi": kpi.key,
        "primary_kpi_label": kpi.label,
        "primary_kpi_format": kpi.format,
        "period_kind": ctx.kind,
        "columns": [_column_to_dict(c, kpi) for c in columns],
        "rows": rows,
    }


def _build_search_terms(ctx: _BuilderCtx) -> dict[str, Any] | None:
    """Top search terms, split branded vs non-branded when the client uses
    that naming convention. For clients without brand/non-brand markers
    (ecommerce, awareness, etc.), the slide renders as a single flat "Top
    Search Terms" table — same data, no split.
    """
    df = ctx.tables.get("search_terms", pd.DataFrame())
    if df.empty:
        return None
    brand_markers = ctx.cfg.get("brand_marker") or []
    nb_markers = ctx.cfg.get("nonbrand_marker") or []
    has_split = bool(brand_markers and nb_markers)

    in_window = df[(df["date"] >= ctx.period.start) & (df["date"] <= ctx.period.end)].copy()
    if in_window.empty:
        return None
    in_window["search_term"] = in_window["search_term"].fillna("").astype(str).str.strip()
    in_window = in_window[in_window["search_term"] != ""]
    if in_window.empty:
        return None

    def _top(slice_: pd.DataFrame, n: int = 8) -> list[dict[str, Any]]:
        if slice_.empty:
            return []
        g = slice_.groupby("search_term", as_index=False).agg(
            clicks=("clicks", "sum"),
            spend=("spend", "sum"),
            conversions=("conversions", "sum"),
        )
        g = g[g["clicks"] > 0]
        if g.empty:
            return []
        g["cpc"] = g.apply(lambda r: (r["spend"] / r["clicks"]) if r["clicks"] else 0.0, axis=1)
        g = g.sort_values(["clicks", "spend"], ascending=[False, False]).head(n)
        return [
            {"term": r["search_term"], "clicks": int(r["clicks"]),
             "spend": round(float(r["spend"]), 2), "conversions": int(r["conversions"]),
             "cpc": round(float(r["cpc"]), 2)}
            for _, r in g.iterrows()
        ]

    if has_split:
        branded = in_window[_campaign_matches_any(in_window["campaign"], brand_markers)]
        nonbranded = in_window[_campaign_matches_any(in_window["campaign"], nb_markers)]
        if branded.empty and nonbranded.empty:
            return None
        return {
            "id": "search_terms",
            "type": "search_terms_split",
            "title": f"Top Search Terms — {_previous_window_label(ctx.kind)}",
            "period_kind": ctx.kind,
            "currency_symbol": ctx.currency_symbol,
            "branded": _top(branded),
            "nonbranded": _top(nonbranded),
        }

    # No brand markers configured — render a single flat top-N list. The deck
    # builder routes by `type`, so a different slide-type id ensures it gets
    # the flat renderer rather than the split one (added in deck.py).
    top = _top(in_window, n=15)
    if not top:
        return None
    return {
        "id": "search_terms",
        "type": "search_terms_flat",
        "title": f"Top Search Terms — {_previous_window_label(ctx.kind)}",
        "period_kind": ctx.kind,
        "currency_symbol": ctx.currency_symbol,
        "terms": top,
    }


def _build_geo(ctx: _BuilderCtx) -> dict[str, Any] | None:
    df = ctx.tables.get("geo_performance", pd.DataFrame())
    if df.empty:
        return None
    granularity = ctx.cfg.get("geo_granularity", "region")
    col = "region" if granularity == "region" else ("country" if granularity == "country" else "region")
    if col not in df.columns:
        return None
    in_window = df[(df["date"] >= ctx.period.start) & (df["date"] <= ctx.period.end)].copy()
    if in_window.empty:
        return None
    if granularity == "region" and ctx.cfg.get("country") and "country" in in_window.columns:
        in_window = in_window[in_window["country"] == ctx.cfg["country"]]
    in_window[col] = in_window[col].fillna("").astype(str).str.strip()
    # Drop rows with no geo signal — Bing often reports empty regions; we'd
    # rather under-report than headline a misleading "Unknown" row.
    in_window = in_window[in_window[col] != ""]
    if in_window.empty:
        return None
    grouped = aggregate.aggregate_window(in_window, ctx.period.start, ctx.period.end, group_by=[col])
    if grouped.empty:
        return None
    sort_col = "conversions" if grouped["conversions"].sum() > 0 else "clicks"
    grouped = grouped.sort_values([sort_col, "spend"], ascending=[False, False]).head(10)
    grouped = grouped.rename(columns={col: "location"})
    rows = []
    for _, r in grouped.iterrows():
        row = {"location": r["location"]}
        for raw in ("spend", "clicks", "impressions", "conversions"):
            if raw in r:
                v = r[raw]
                row[raw] = (None if pd.isna(v) else
                            (int(v) if raw in ("clicks", "impressions", "conversions") else float(v)))
        rows.append(row)

    column_ids = ctx.cfg.get("geo_columns") or DEFAULT_GEO_COLUMNS
    columns = resolve_columns(
        column_ids, kpi_column_id=ctx.kpi.key.lower(),
        conversion_label=ctx.cfg.get("conversion_label"),
        period_word=ctx.period_word,
    )
    # Header rewrite for the "location" column based on granularity
    granularity_label = {"region": "State / Region", "country": "Country",
                         "city": "City"}.get(granularity, "Location")
    columns = [
        ColumnSpec(**{**c.__dict__, "header": granularity_label}) if c.id == "location" else c
        for c in columns
    ]
    return {
        "id": "geo",
        "type": "geo_table",
        "title": f"Geographic Performance — Top {granularity_label}s",
        "period_kind": ctx.kind,
        "currency_symbol": ctx.currency_symbol,
        "granularity": granularity,
        "columns": [_column_to_dict(c, ctx.kpi) for c in columns],
        "rows": rows,
    }


def _build_ga4_context(ctx: _BuilderCtx) -> dict[str, Any] | None:
    df = ctx.tables.get("ga4_summary", pd.DataFrame())
    if df.empty:
        return None
    by_period = aggregate.aggregate_by_period(df, ctx.trailing_12)
    if by_period.empty:
        return None
    by_period = _trim_leading_zero(by_period, anchor="sessions")
    this_p = by_period.iloc[-1]
    prev_p = by_period.iloc[-2] if len(by_period) >= 2 else None
    delta_acr = _delta_acronym(ctx.kind)
    return {
        "id": "ga4_context",
        "type": "ga4_summary",
        "title": "Website Traffic Context (GA4)",
        "period_kind": ctx.kind,
        "currency_symbol": ctx.currency_symbol,
        "delta_acronym": delta_acr,
        "periods": by_period["period_short_label"].tolist(),
        "sessions_by_period": [int(v) for v in by_period["sessions"].tolist()] if "sessions" in by_period.columns else [],
        "users_by_period": [int(v) for v in by_period["users"].tolist()] if "users" in by_period.columns else [],
        "conversions_by_period": [int(v) for v in by_period["conversions"].tolist()] if "conversions" in by_period.columns else [],
        "this_period": {
            "sessions": int(this_p.get("sessions", 0)),
            "users": int(this_p.get("users", 0)),
            "conversions": int(this_p.get("conversions", 0)),
        },
        "pop_deltas": {
            "sessions": aggregate.pop_delta(
                float(this_p.get("sessions", 0)),
                float(prev_p.get("sessions", 0)) if prev_p is not None else None),
            "conversions": aggregate.pop_delta(
                float(this_p.get("conversions", 0)),
                float(prev_p.get("conversions", 0)) if prev_p is not None else None),
        } if prev_p is not None else {},
    }


def _build_search_console(ctx: _BuilderCtx) -> dict[str, Any] | None:
    df = ctx.tables.get("search_console", pd.DataFrame())
    if df.empty:
        return None
    in_window = df[(df["date"] >= ctx.period.start) & (df["date"] <= ctx.period.end)].copy()
    if in_window.empty:
        return None
    grouped = in_window.groupby("query", as_index=False).agg(
        clicks=("clicks", "sum"),
        impressions=("impressions", "sum"),
    )
    pos = in_window.groupby("query").apply(
        lambda g: (g["position"] * g["impressions"]).sum() / g["impressions"].sum()
        if g["impressions"].sum() else 0.0,
        include_groups=False,
    ).reset_index(name="position")
    grouped = grouped.merge(pos, on="query", how="left")
    grouped["ctr"] = grouped.apply(
        lambda r: (r["clicks"] / r["impressions"]) if r["impressions"] else 0.0, axis=1)
    sort_col = "clicks" if grouped["clicks"].sum() > 0 else "impressions"
    grouped = grouped.sort_values([sort_col, "impressions"], ascending=[False, False]).head(10)
    rows = [
        {"query": r["query"], "clicks": int(r["clicks"]), "impressions": int(r["impressions"]),
         "ctr": round(float(r["ctr"]), 4), "position": round(float(r["position"]), 1)}
        for _, r in grouped.iterrows()
    ]
    return {
        "id": "organic_context",
        "type": "search_console_table",
        "title": "Organic Search Context (Search Console)",
        "period_kind": ctx.kind,
        "columns": ["Query", "Clicks", "Impressions", "CTR", "Avg. Position"],
        "rows": rows,
    }


def _build_yoy_trend(ctx: _BuilderCtx) -> dict[str, Any] | None:
    """Multi-year monthly KPI line chart.

    Renders only when the data spans 2+ complete calendar years (so there's a
    real "lines on top of each other" story to tell). Years older than the
    current/most-recent year are styled progressively lighter/thinner; the
    current year gets the heaviest stroke and a highlighted marker on the
    report month.

    A "complete year" here means at least one row of data in that calendar
    year — we're not requiring 12 months of every year, since the typical
    first-year-of-data case is partial-Jan through partial-Dec. The threshold
    is "2+ distinct years present"; if only 2026 is in the data, skip.
    """
    daily = ctx.tables.get("daily_performance", pd.DataFrame())
    if daily.empty or "date" not in daily.columns:
        return None

    # Years present in the data — pandas dates store as python date objects in
    # this codebase, so .year works directly.
    years = sorted({d.year for d in daily["date"].dropna()})
    if len(years) < 2:
        return skipped(
            reason=f"Data spans only {len(years)} calendar year(s) ({', '.join(str(y) for y in years)}). "
                   "Multi-year trend needs 2+ years to be meaningful.",
            recommendation="This slide will start appearing automatically once the account has 2+ calendar years of history.",
        )

    # Aggregate daily → monthly per year. Reuse aggregate_window for each
    # calendar month; missing months contribute None to the KPI series so the
    # chart can draw gaps rather than zero spikes.
    kpi = ctx.kpi
    from calendar import monthrange

    year_series: list[dict[str, Any]] = []
    for year in years:
        month_values: list[float | None] = [None] * 12
        for m in range(1, 13):
            last_day = monthrange(year, m)[1]
            month_start = date(year, m, 1)
            month_end = date(year, m, last_day)
            agg = aggregate.aggregate_window(daily, month_start, month_end)
            if agg.empty:
                continue
            row = agg.iloc[0]
            v = row.get(kpi.column)
            if v is not None and pd.notna(v):
                month_values[m - 1] = round(float(v), 4)
        year_series.append({"year": year, "kpi_by_month": month_values})

    current_year = ctx.period.start.year
    current_month_idx = ctx.period.start.month - 1   # 0-indexed for Jan-Dec axis

    return {
        "id": "yoy_trend",
        "type": "yoy_trend",
        "title": f"Multi-Year {kpi.label} Trend — {' / '.join(str(y) for y in years)}",
        "primary_kpi": kpi.key,
        "primary_kpi_label": kpi.label,
        "primary_kpi_format": kpi.format,
        "currency_symbol": ctx.currency_symbol,
        "period_kind": ctx.kind,
        "years": years,
        "current_year": current_year,
        "current_month_index": current_month_idx,
        "year_series": year_series,
        # Month labels for the x-axis — fixed Jan-Dec.
        "month_labels": ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                         "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"],
    }


def _build_recap(ctx: _BuilderCtx) -> dict[str, Any]:
    return {
        "id": "recap",
        "type": "recap",
        "title": "Recap & Next Steps",
    }


# -------- helpers --------

def _campaign_matches_any(campaign_series: pd.Series, markers: list[str]) -> pd.Series:
    """Return a boolean Series: True where the campaign name contains any of
    the markers as a substring (case-sensitive, matching the prior behavior).
    Used by search_terms and nonbrand_campaign_perf to support clients with
    inconsistent brand-naming conventions across platforms.
    """
    if not markers:
        # No markers configured — nothing matches. Callers should already have
        # short-circuited before getting here; this is defensive.
        return pd.Series(False, index=campaign_series.index)
    s = campaign_series.astype(str)
    mask = pd.Series(False, index=s.index)
    for m in markers:
        mask = mask | s.str.contains(m, regex=False, na=False)
    return mask


def _trim_leading_zero(by_period: pd.DataFrame, *, anchor: str) -> pd.DataFrame:
    """Drop leading rows where `anchor` == 0. Keeps trailing zeros (meaningful pauses).

    `anchor` is the metric column we use as the "did anything happen this period?"
    signal — `spend` for paid-platform tables, `sessions` for GA4. Trimming uses
    a single column rather than "all metrics zero" to avoid accidentally keeping
    a period where, say, organic sessions exist but the account hadn't launched
    paid yet.

    If every row is zero (no activity anywhere), returns the frame unchanged so
    charts still render their axis structure rather than collapsing.
    """
    if by_period.empty or anchor not in by_period.columns:
        return by_period
    nonzero = by_period[anchor] > 0
    if not nonzero.any():
        return by_period
    first_idx = nonzero.idxmax()
    return by_period.loc[first_idx:].reset_index(drop=True)


def _row_to_dict(row: pd.Series) -> dict[str, Any]:
    out = {}
    for k, v in row.items():
        if k.startswith("period_"):
            continue
        if pd.isna(v):
            out[k] = None
        elif isinstance(v, (int, float)):
            out[k] = round(float(v), 4)
        else:
            out[k] = v
    return out


def _compute_pop_deltas(this_: dict[str, Any], prev: dict[str, Any]) -> dict[str, Any]:
    out = {}
    if not this_ or not prev:
        return out
    for k in ("spend", "clicks", "impressions", "conversions",
              "cpa", "cpc", "cpm", "ctr", "roas", "roi"):
        if k in this_ and k in prev:
            out[k] = aggregate.pop_delta(this_.get(k), prev.get(k))
    return out


def _detect_skipped_data(tables: dict[str, pd.DataFrame]) -> list[dict[str, Any]]:
    """Identify loaded tables that no slide in SLIDE_REGISTRY knows how to use.

    Returned entries are surfaced in analysis.json["skipped_data"] and in the
    Stage-1 console summary so the user sees that a CSV was loaded but not used,
    rather than discovering it silently dropped.
    """
    known = known_tables()
    skipped = []
    for name, df in tables.items():
        if name in known:
            continue
        if df is None or df.empty:
            continue
        skipped.append({
            "table": name,
            "rows": int(len(df)),
            "columns": [str(c) for c in df.columns],
        })
    return skipped


def _column_to_dict(spec: ColumnSpec, kpi: KpiDef) -> dict[str, Any]:
    """Serialize a ColumnSpec for analysis.json so deck.py can render without
    re-importing the column registry. The "format" token rides along so the
    renderer doesn't need to know the column's identity to format its value.

    Headers for "kpi"-resolved columns inherit the KPI's display label so the
    deck shows "CPA" / "CPL" / "ROAS" consistently with the trend chart.
    """
    header = spec.header
    if spec.field == "kpi":
        header = kpi.label
    return {
        "id": spec.id,
        "header": header,
        "field": spec.field,
        "format": spec.format,
        "can_show_delta": spec.can_show_delta,
        "align": spec.align,
    }
