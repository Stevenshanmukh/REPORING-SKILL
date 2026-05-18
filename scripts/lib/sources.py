"""Load the 6 reporting tables from either a CSV folder or a Google Sheet URL.

Returns a dict keyed by table name, with pandas DataFrames as values. Missing
files become empty DataFrames so downstream code can rely on `.empty` rather
than KeyError-ing.

Google Sheet ingestion uses the public `gviz/tq?tqx=out:csv&sheet=NAME` endpoint,
which requires the sheet to be set to "anyone with the link can view." This is
intentionally low-friction for the first iteration; a service-account path can
be added later without changing the rest of the pipeline.
"""
from __future__ import annotations
from pathlib import Path
from typing import Any
from urllib.parse import quote
import io
import re
import urllib.request

import pandas as pd


TABLE_NAMES = (
    "daily_performance",
    "campaign_performance",
    "search_terms",
    "geo_performance",
    "ga4_summary",
    "search_console",
)


# Columns we expect for each table. We don't enforce these strictly — the loader
# just uses them to know which columns to coerce to numeric.
NUMERIC_COLUMNS = {
    "daily_performance": ("clicks", "spend", "impressions", "conversions", "conversion_value"),
    "campaign_performance": ("clicks", "spend", "avg_cpc", "impressions", "conversions", "conversion_value"),
    "search_terms": ("clicks", "spend", "impressions", "conversions", "conversion_value"),
    "geo_performance": ("clicks", "spend", "impressions", "conversions", "conversion_value"),
    "ga4_summary": ("sessions", "users", "engaged_sessions", "conversions"),
    "search_console": ("clicks", "impressions", "ctr", "position"),
}


# Columns whose absence is fatal — without these the slide builders can't
# produce sensible output. The loader validates these post-read so a missing
# column fails fast with a clear message, rather than KeyError-ing deep in
# analyze. Tables not listed here are validated lazily by the slide builders.
REQUIRED_COLUMNS = {
    "daily_performance": ("date", "spend", "clicks", "conversions"),
    "campaign_performance": ("date", "campaign", "spend", "clicks", "conversions"),
    "search_terms": ("date", "campaign", "search_term", "clicks", "spend"),
    # `country` is intentionally optional: single-country / local-services
    # clients may export geo data only at region/city level. _build_geo
    # gates its country-filter on the column's presence.
    "geo_performance": ("date", "region", "clicks", "spend"),
    "ga4_summary": ("date",),
    "search_console": ("date", "query", "clicks", "impressions"),
}


class MissingColumnsError(ValueError):
    """Raised when a loaded table is missing one or more columns the rest of
    the pipeline depends on. Carries the table name + missing column list so
    the CLI can render a single actionable message.
    """
    def __init__(self, table: str, missing: list[str], available: list[str]):
        self.table = table
        self.missing = missing
        self.available = available
        super().__init__(
            f"Table {table!r} is missing required column(s): {missing}. "
            f"Columns actually present: {available}. "
            f"Fix: add the missing column(s) to the source CSV/sheet export and re-run Stage 1."
        )


def _validate_required_columns(table: str, df) -> None:
    """If `df` is non-empty, ensure it carries every column in
    REQUIRED_COLUMNS[table]. Empty frames are tolerated (an absent table is
    handled by data-presence gating at the slide level).
    """
    if df is None or df.empty:
        return
    required = REQUIRED_COLUMNS.get(table)
    if not required:
        return
    actual = set(df.columns)
    missing = [c for c in required if c not in actual]
    if missing:
        raise MissingColumnsError(table, missing, sorted(actual))


def load_data(source: str, sheet_tabs: dict[str, str] | None = None) -> dict[str, pd.DataFrame]:
    """Load all 6 tables from a folder of CSVs or a Google Sheet URL/ID.

    `source` is either:
      - A path to a local folder containing CSV files. Matches both clean names
        (`daily_performance.csv`) and Google-Sheets-export names
        (`<Sheet name> - daily_performance.csv`).
      - A Google Sheets URL or bare sheet ID (the long alphanumeric string).
    """
    sheet_tabs = sheet_tabs or {n: n for n in TABLE_NAMES}

    if _looks_like_local_path(source):
        return _load_from_folder(Path(source))
    return _load_from_google_sheet(source, sheet_tabs)


def _looks_like_local_path(source: str) -> bool:
    """Treat anything that exists as a directory as a local path, else assume URL/ID."""
    try:
        return Path(source).is_dir()
    except OSError:
        return False


def _load_from_folder(folder: Path) -> dict[str, pd.DataFrame]:
    """Find each expected CSV by suffix matching so naming-quirky exports still work.

    Also surfaces any CSVs that don't match a known table name — these get
    loaded into the tables dict under their stem so analyze.py can log them
    in `skipped_data`. This way, when a client drops `youtube_performance.csv`
    into the source folder, the user sees in Stage 1's output that the file
    was loaded but no slide knows how to use it — rather than the file being
    silently ignored.
    """
    files = list(folder.glob("*.csv"))
    out: dict[str, pd.DataFrame] = {}
    matched_paths: set[Path] = set()
    for table in TABLE_NAMES:
        # Prefer exact-name match (`daily_performance.csv`), then any file whose
        # stem ends with the table name (`... - daily_performance.csv`).
        match = None
        for f in files:
            stem = f.stem.lower()
            if stem == table:
                match = f
                break
            if stem.endswith(table) or stem.endswith(f"- {table}"):
                match = f
        if match is None:
            out[table] = pd.DataFrame()
            continue
        out[table] = _read_csv(match, table)
        _validate_required_columns(table, out[table])
        matched_paths.add(match)

    # Load every other CSV in the folder under its stem. The key here is what
    # analyze._detect_skipped_data will compare against slide_registry.known_tables(),
    # so it has to be a stable, lowercased identifier.
    for f in files:
        if f in matched_paths:
            continue
        stem_key = _normalize_extra_stem(f.stem)
        if stem_key in out:
            # Don't clobber an already-loaded table if normalization collides.
            continue
        try:
            out[stem_key] = _read_csv(f, stem_key)
        except Exception as exc:
            print(f"[sources] Could not read unrecognized CSV {f.name!r}: {exc}")
            out[stem_key] = pd.DataFrame()
    return out


def _normalize_extra_stem(stem: str) -> str:
    """Turn '<Sheet name> - youtube_performance' into 'youtube_performance'.

    Mirrors the suffix-matching used for known tables so the same naming quirks
    don't confuse the skipped-data report.
    """
    s = stem.lower().strip()
    # Strip the common "... - name" prefix Google Sheets adds on export.
    if " - " in s:
        s = s.split(" - ")[-1].strip()
    return s.replace(" ", "_")


def _load_from_google_sheet(source: str, sheet_tabs: dict[str, str]) -> dict[str, pd.DataFrame]:
    sheet_id = _extract_sheet_id(source)
    out: dict[str, pd.DataFrame] = {}
    for table in TABLE_NAMES:
        tab_name = sheet_tabs.get(table, table)
        url = (
            f"https://docs.google.com/spreadsheets/d/{sheet_id}"
            f"/gviz/tq?tqx=out:csv&sheet={quote(tab_name)}"
        )
        try:
            with urllib.request.urlopen(url, timeout=30) as resp:
                raw = resp.read()
            df = _read_csv(io.BytesIO(raw), table)
        except Exception as exc:
            # Tab might not exist for this client; treat as empty and continue.
            print(f"[sources] Could not load tab {tab_name!r}: {exc}")
            df = pd.DataFrame()
        out[table] = df
        _validate_required_columns(table, df)
    return out


def _extract_sheet_id(source: str) -> str:
    m = re.search(r"/spreadsheets/d/([a-zA-Z0-9_-]+)", source)
    if m:
        return m.group(1)
    # Bare ID — Google Sheet IDs are >40 chars of [A-Za-z0-9_-].
    if re.fullmatch(r"[a-zA-Z0-9_-]{30,}", source):
        return source
    raise ValueError(f"Could not parse a Google Sheet ID from: {source!r}")


def _read_csv(path_or_buf: Any, table: str) -> pd.DataFrame:
    df = pd.read_csv(path_or_buf)
    # Standardize columns: lowercase, strip
    df.columns = [c.strip().lower() for c in df.columns]
    if "date" in df.columns:
        df["date"] = pd.to_datetime(df["date"], errors="coerce").dt.date
    for col in NUMERIC_COLUMNS.get(table, ()):
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").fillna(0)
    return df


# Tables that carry per-row `datasource` tags and can be row-filtered.
SOURCE_TAGGED_TABLES = (
    "daily_performance",
    "campaign_performance",
    "search_terms",
    "geo_performance",
)

# Tables that are inherently single-source — they don't have a datasource column,
# so the filter treats them as named virtual sources. If the source name isn't in
# the requested set, the whole table is cleared.
VIRTUAL_SOURCE_TABLES = {
    "ga4_summary": "ga4",
    "search_console": "search_console",
}


def filter_by_sources(tables: dict[str, pd.DataFrame],
                      requested: list[str]) -> dict[str, pd.DataFrame]:
    """Return a new tables dict with rows / tables outside `requested` removed.

    `requested` is a list of source identifiers — values that appear in the
    `datasource` column of the paid tables (e.g. "google_ads", "bing", "meta"),
    plus the virtual names "ga4" and "search_console" which represent the
    inherently-single-source tables of the same name.

    Filtering semantics:
      * For tables with a `datasource` column: keep only rows where datasource
        is in `requested`. If none match, the resulting table is empty.
      * For virtual-source tables: keep the table as-is if its source name is
        in `requested`; otherwise replace with an empty frame.
      * Tables that are neither (unrecognized extras the loader picked up) pass
        through untouched — they're already surfaced in skipped_data and don't
        participate in source filtering.

    This is a non-mutating helper: the original `tables` dict is left alone.
    """
    if not requested:
        return tables
    req = {s.strip().lower() for s in requested}
    out: dict[str, pd.DataFrame] = {}
    for name, df in tables.items():
        if name in SOURCE_TAGGED_TABLES:
            if df.empty or "datasource" not in df.columns:
                out[name] = df
                continue
            out[name] = df[df["datasource"].astype(str).str.lower().isin(req)].reset_index(drop=True)
        elif name in VIRTUAL_SOURCE_TABLES:
            virt = VIRTUAL_SOURCE_TABLES[name]
            out[name] = df if virt in req else df.iloc[0:0]
        else:
            out[name] = df
    return out


def available_sources(tables: dict[str, pd.DataFrame]) -> list[str]:
    """All source identifiers actually present in the loaded data.

    Useful for diagnostic messages — if the user asks for a source that isn't
    in this list, we can explain which sources are available before refusing.
    """
    found: set[str] = set()
    for name in SOURCE_TAGGED_TABLES:
        df = tables.get(name, pd.DataFrame())
        if df.empty or "datasource" not in df.columns:
            continue
        for v in df["datasource"].dropna().astype(str).str.lower().unique():
            found.add(v)
    for name, virt in VIRTUAL_SOURCE_TABLES.items():
        if not tables.get(name, pd.DataFrame()).empty:
            found.add(virt)
    return sorted(found)


def summarize_load(tables: dict[str, pd.DataFrame]) -> str:
    """Human-readable diagnostic of what was loaded."""
    lines = []
    for name, df in tables.items():
        if df.empty:
            lines.append(f"  {name}: EMPTY")
        else:
            date_range = ""
            if "date" in df.columns and not df["date"].isna().all():
                date_range = f"  ({df['date'].min()} -> {df['date'].max()})"
            lines.append(f"  {name}: {len(df)} rows{date_range}")
    return "\n".join(lines)
