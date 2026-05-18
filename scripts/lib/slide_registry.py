"""Declarative slide registry — what slides exist, what data they need.

`analyze.py` walks this registry in order and emits the slides that have
the data to support them. Adding a new slide type is a two-step task:
write its builder function in `analyze.py`, then register it here. No
if-ladder updates required.

Inclusion rules (applied per slide, in this order):
  1. If slide_id is in cfg["force_skip"], skip — full stop.
  2. If always_built=True, the builder runs unconditionally (title, recap).
  3. Otherwise the required_table must be present and non-empty in `tables`,
     UNLESS slide_id is in cfg["force_include"] (in which case the builder
     still runs and decides for itself whether it can produce output).
  4. Some builders short-circuit internally (e.g. the non-brand campaign
     slide requires ≥2 non-brand campaigns) — they return None, and analyze
     drops them.

`required_table` is the canonical filename (without extension) the loader
uses — same names that appear in client-configs' `sheet_tabs` map. Listed
explicitly here so the "what data drives what slide" mapping is visible
in one place rather than buried in builder code.

`is_chart` marks slides whose payload should be passed to a chart renderer
(produces a PNG); used by charts.render_all_charts.
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Callable


@dataclass(frozen=True)
class SlideSpec:
    slide_id: str
    builder_name: str       # function name in analyze.py — looked up dynamically
                            # so this module has no cyclic import with analyze
    required_table: str | None
    always_built: bool = False
    is_chart: bool = False
    # Which period kinds this slide applies to. None = both weekly and monthly.
    # ("monthly",) = monthly-only (e.g. YoY slides, which would be misleading
    # at weekly cadence even if 12+ months of data existed).
    period_kinds: tuple[str, ...] | None = None


# Order matters — analyze.py builds slides in this sequence, which is also
# the order they appear in the deck.
SLIDE_REGISTRY: tuple[SlideSpec, ...] = (
    SlideSpec(slide_id="title", builder_name="_build_title",
              required_table=None, always_built=True),

    # YoY same-month compare — sits right after title in monthly decks. Builder
    # returns a skip-with-reason when same-month-last-year data is absent or
    # when the report period is a partial (in-progress) month. Monthly-only —
    # weekly cadence already has WoW deltas and YoY at weekly granularity
    # would be misleading (week numbers across years don't align cleanly).
    SlideSpec(slide_id="yoy_compare", builder_name="_build_yoy_compare",
              required_table="daily_performance",
              period_kinds=("monthly",)),

    # kpi_trend and pop_table are content slides driven by daily_performance.
    # They're NOT always_built so include-slide filters can restrict to just
    # one of them (or neither). They'll render by default whenever
    # daily_performance has rows, which is the normal case — and if
    # daily_performance is empty, build_analysis raises EmptyDataError before
    # we ever reach slide assembly. So nothing is lost by making them
    # data-gated like the rest.
    SlideSpec(slide_id="kpi_trend", builder_name="_build_kpi_trend",
              required_table="daily_performance", is_chart=True),

    SlideSpec(slide_id="pop_table", builder_name="_build_pop_table",
              required_table="daily_performance"),

    SlideSpec(slide_id="campaign_perf", builder_name="_build_campaign_perf",
              required_table="campaign_performance"),

    SlideSpec(slide_id="nonbrand_campaign_perf",
              builder_name="_build_nonbrand_campaign_perf",
              required_table="campaign_performance"),

    SlideSpec(slide_id="search_terms", builder_name="_build_search_terms",
              required_table="search_terms"),

    SlideSpec(slide_id="geo", builder_name="_build_geo",
              required_table="geo_performance"),

    SlideSpec(slide_id="ga4_context", builder_name="_build_ga4_context",
              required_table="ga4_summary", is_chart=True),

    SlideSpec(slide_id="organic_context", builder_name="_build_search_console",
              required_table="search_console"),

    # Multi-year YoY trend — placed just before recap as the long-arc closer.
    # Renders only when the data spans 2+ complete calendar years. Builder
    # logs a skip reason otherwise (young accounts naturally graduate into this
    # slide as they accumulate history). Monthly-only.
    SlideSpec(slide_id="yoy_trend", builder_name="_build_yoy_trend",
              required_table="daily_performance",
              period_kinds=("monthly",), is_chart=True),

    SlideSpec(slide_id="recap", builder_name="_build_recap",
              required_table=None, always_built=True),
)


def known_tables() -> set[str]:
    """The set of table names any slide in the registry knows how to consume.

    `analyze.py` uses this to identify "unrecognized" tables — anything the
    loader pulled in that isn't claimed by a slide. Those get logged to
    analysis["skipped_data"] so the user sees them rather than having them
    silently ignored.
    """
    return {s.required_table for s in SLIDE_REGISTRY if s.required_table}


# Short-form aliases for slide ids. Users in natural language say "trend" not
# "kpi_trend", "WoW" not "pop_table", "campaigns" not "campaign_perf". The
# CLI's --include-slides / --exclude-slides flags accept either canonical
# slide ids or any of these aliases.
#
# A single alias may resolve to MULTIPLE slide ids ("campaigns" pulls in both
# the main and non-brand variants) so the value is always a list. Whoever maps
# user prompts to flags (Claude in the skill) doesn't need to remember the
# canonical ids — they can pass the natural words and the resolver handles it.
SLIDE_ALIASES: dict[str, list[str]] = {
    # Trend / KPI chart
    "trend": ["kpi_trend"],
    "kpi": ["kpi_trend"],
    "kpi_trend": ["kpi_trend"],
    # Period-over-period table
    "wow": ["pop_table"],
    "wow_table": ["pop_table"],
    "mom": ["pop_table"],
    "mom_table": ["pop_table"],
    "pop": ["pop_table"],
    "pop_table": ["pop_table"],
    "period_table": ["pop_table"],
    # Campaign tables — "campaigns" covers both main + non-brand by default
    "campaign": ["campaign_perf"],
    "campaigns": ["campaign_perf", "nonbrand_campaign_perf"],
    "campaign_perf": ["campaign_perf"],
    "campaign_performance": ["campaign_perf"],
    "nonbrand": ["nonbrand_campaign_perf"],
    "non_brand": ["nonbrand_campaign_perf"],
    "nonbrand_campaign_perf": ["nonbrand_campaign_perf"],
    # Search terms
    "search_terms": ["search_terms"],
    "queries": ["search_terms"],
    "terms": ["search_terms"],
    # Geo
    "geo": ["geo"],
    "geography": ["geo"],
    "regions": ["geo"],
    "states": ["geo"],
    # GA4
    "ga4": ["ga4_context"],
    "ga4_context": ["ga4_context"],
    "ga4_summary": ["ga4_context"],
    "site": ["ga4_context"],
    "site_context": ["ga4_context"],
    # YoY slides (monthly-only)
    "yoy": ["yoy_compare", "yoy_trend"],
    "yoy_compare": ["yoy_compare"],
    "yoy_trend": ["yoy_trend"],
    "year_over_year": ["yoy_compare", "yoy_trend"],
    "multi_year": ["yoy_trend"],
    # Search Console
    "organic": ["organic_context"],
    "organic_context": ["organic_context"],
    "search_console": ["organic_context"],
    "sc": ["organic_context"],
    # Title / recap — exposed for completeness; usually not filtered.
    "title": ["title"],
    "recap": ["recap"],
    "summary": ["recap"],
}


def resolve_slide_aliases(names: list[str]) -> list[str]:
    """Expand a list of short-form slide names into canonical slide ids.

    Unknown names raise ValueError with the list of valid aliases — typos in
    --include-slides / --exclude-slides should fail at Stage 1 with a clear
    error rather than silently no-op.
    """
    out: list[str] = []
    for name in names:
        key = name.strip().lower()
        if not key:
            continue
        if key not in SLIDE_ALIASES:
            options = ", ".join(sorted(set(SLIDE_ALIASES)))
            raise ValueError(
                f"Unknown slide name {name!r}. Known names/aliases: {options}."
            )
        for canonical in SLIDE_ALIASES[key]:
            if canonical not in out:
                out.append(canonical)
    return out
