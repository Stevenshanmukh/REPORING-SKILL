"""Column registry — declarative table columns shared across slide types.

Table slides (pop_table, campaign_perf, geo, etc.) all render tabular data
where each column is one of a handful of well-known metrics. Centralizing
those definitions here lets the client config say:

    pop_table_columns: [period, spend, clicks, conversions, cpa]
    campaign_columns:  [campaign, spend, clicks, transactions, revenue, roas]

…rather than requiring code changes when an ecommerce client wants
"transactions" instead of "conversions". Header text adapts to client context
where appropriate (the "Conversions" column honors `cfg.conversion_label`;
the "Period" column reads "Week" or "Month" per the report kind).

Adding a new column is a one-line addition to COLUMN_REGISTRY. The deck's
table renderer reads ColumnSpec.format to decide how to render each value,
so a new column type only requires registering it here.
"""
from __future__ import annotations
from dataclasses import dataclass


@dataclass(frozen=True)
class ColumnSpec:
    """Declarative spec for one column in a table slide.

    `field` is the key into the row dict from analyze.py — multiple columns
    can share a field (e.g. "leads" and "transactions" both read "conversions"
    because the underlying number is the same; only the header label differs).

    `format` is consumed by deck.py's value renderer. Tokens line up with
    kpi.format_value where it makes sense: "currency", "ratio", "percent",
    plus "integer" and "text" for non-KPI columns.

    `can_show_delta` controls whether the period-over-period delta strip
    appears below the latest row's value in pop_table. Identifier columns
    (period, campaign, location) don't get deltas.

    `align` controls table cell alignment — numerics right-aligned by
    convention, labels left.
    """
    id: str
    header: str
    field: str
    format: str           # "currency" | "integer" | "ratio" | "percent" | "text"
    can_show_delta: bool = True
    align: str = "right"  # "left" | "right" | "center"


# The registry. The "right" set of columns to surface is opinionated per slide
# type via DEFAULT_*_COLUMNS below; per-client config can override.
COLUMN_REGISTRY: dict[str, ColumnSpec] = {
    # --- Identifier columns (no deltas, left-aligned) ---
    "period": ColumnSpec(
        id="period", header="Week", field="period", format="text",
        can_show_delta=False, align="left",
    ),
    "campaign": ColumnSpec(
        id="campaign", header="Campaign", field="campaign", format="text",
        can_show_delta=False, align="left",
    ),
    "location": ColumnSpec(
        id="location", header="Location", field="location", format="text",
        can_show_delta=False, align="left",
    ),
    "search_term": ColumnSpec(
        id="search_term", header="Search term", field="term", format="text",
        can_show_delta=False, align="left",
    ),

    # --- Volume metrics ---
    "spend": ColumnSpec(id="spend", header="Spend", field="spend", format="currency"),
    "clicks": ColumnSpec(id="clicks", header="Clicks", field="clicks", format="integer"),
    "impressions": ColumnSpec(id="impressions", header="Impressions",
                              field="impressions", format="integer"),
    "conversions": ColumnSpec(id="conversions", header="Conversions",
                              field="conversions", format="integer"),
    # Aliases that share the conversions field — different verticals call the
    # same number different things, and the header should match the vertical.
    "leads": ColumnSpec(id="leads", header="Leads", field="conversions", format="integer"),
    "transactions": ColumnSpec(id="transactions", header="Transactions",
                                field="conversions", format="integer"),

    # --- Money / return ---
    "revenue": ColumnSpec(id="revenue", header="Revenue",
                          field="conversion_value", format="currency"),

    # --- Efficiency / rate metrics ---
    "cpc": ColumnSpec(id="cpc", header="Avg. CPC", field="cpc", format="currency"),
    "cpa": ColumnSpec(id="cpa", header="CPA", field="kpi", format="currency"),
    "cpl": ColumnSpec(id="cpl", header="CPL", field="kpi", format="currency"),
    "cpm": ColumnSpec(id="cpm", header="CPM", field="cpm", format="currency"),
    "ctr": ColumnSpec(id="ctr", header="CTR", field="ctr", format="percent"),
    "roas": ColumnSpec(id="roas", header="ROAS", field="kpi", format="ratio"),
    "roi": ColumnSpec(id="roi", header="ROI", field="kpi", format="percent"),
}


# Sensible defaults per slide type. Per-client config overrides these.
# The "kpi" column id is special — it resolves at slide-build time to whichever
# column matches the deck's primary_kpi (e.g. CPA, ROAS, …). This avoids
# hardcoding the KPI name into every client config.
DEFAULT_POP_TABLE_COLUMNS = ["period", "spend", "clicks", "conversions", "kpi"]
DEFAULT_CAMPAIGN_COLUMNS = ["campaign", "spend", "clicks", "cpc", "conversions", "kpi"]
DEFAULT_GEO_COLUMNS = ["location", "spend", "clicks", "impressions", "conversions"]


def resolve_columns(column_ids: list[str], *,
                    kpi_column_id: str,
                    conversion_label: str | None = None,
                    period_word: str | None = None) -> list[ColumnSpec]:
    """Materialize a list of column-id strings into ColumnSpec objects.

    Substitutions:
      * "kpi" → the ColumnSpec for the deck's primary KPI (e.g. "cpa"). Keeps
        client configs from having to know whether the KPI is CPA or ROAS.
      * The "conversions" column's header swaps in `conversion_label` if set
        (e.g. "New Leads" instead of "Conversions"). Same logic for "leads"
        and "transactions" — they're the same field with different labels,
        and client config can rename further if desired.
      * The "period" column's header swaps to "Month" when period_word is set
        to "Month"; defaults to "Week".

    Unknown column ids raise — typos in config should fail fast at Stage 1
    rather than produce a silently-broken slide.
    """
    out: list[ColumnSpec] = []
    for col_id in column_ids:
        if col_id == "kpi":
            col_id = kpi_column_id
        if col_id not in COLUMN_REGISTRY:
            options = ", ".join(sorted(COLUMN_REGISTRY))
            raise ValueError(
                f"Unknown column id {col_id!r}. Known columns: {options}. "
                f"Define new columns in scripts/lib/columns.py."
            )
        spec = COLUMN_REGISTRY[col_id]
        # Per-context header overrides
        if spec.id == "conversions" and conversion_label:
            spec = ColumnSpec(**{**spec.__dict__, "header": conversion_label})
        if spec.id == "period" and period_word:
            spec = ColumnSpec(**{**spec.__dict__, "header": period_word})
        out.append(spec)
    return out
