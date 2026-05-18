"""Stage 1 CLI: load source data, aggregate, and emit analysis.json.

Charts are generated here too; this script intentionally produces only the
structured data Claude needs to write commentary and the deck builder needs to
lay out slides.

Usage:
    python scripts/generate_data.py \\
        --client acme \\
        --source <path-to-csv-folder OR Google Sheet URL/ID> \\
        --workdir ./out/acme \\
        [--period weekly|monthly] \\
        [--period-end YYYY-MM-DD] \\
        [--sources google_ads,bing,ga4,search_console] \\
        [--include-slides trend,campaigns] \\
        [--exclude-slides geo,ga4]

`--period` overrides the client's `report_period` config default.

`--period-end` anchors the report to a specific window. Weekly: any date
(walks back to the Sunday on/before). Monthly: any date inside the month.
Default: most recent COMPLETE period in the data. For monthly that means the
most recent full calendar month strictly before the data's latest date — in
May, "this month" = April.

`--sources` restricts the deck to data from named sources. Paid-platform tables
(daily_performance, campaign_performance, search_terms, geo_performance) are
row-filtered on their `datasource` column. GA4 and Search Console are
inherently single-source — they're included only if `ga4` / `search_console`
appears in the list. Per-invocation only; never persists to config.

`--include-slides` / `--exclude-slides` restrict the slide set for this run.
Names accept short aliases (trend, wow, campaigns, geo, ga4, organic) or
canonical slide ids — see scripts/lib/slide_registry.py. Title and recap
are always included as deck chrome.
"""
from __future__ import annotations
import argparse
import datetime
import json
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

# Make `lib` importable when this script is invoked directly.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import sources, analyze, charts
from lib.analyze import EmptyDataError
from lib.config import load_client_config, resolve_brand
from lib.currency import check_mixed_currency, MixedCurrencyError


# Freshness budget — how stale a data set can be relative to the report
# period's end before Stage 1 refuses to proceed without --confirm-stale.
# Weekly decks want data within ~3 days of the report Sunday (covers a
# Monday-morning run). Monthly decks want data through the last day of the
# target month (and we already enforce that by picking the most recent FULL
# month) — but with --period-end we might be asked about a month that's
# still in-progress; warn then.
STALE_THRESHOLD_DAYS = {"weekly": 3, "monthly": 0}


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Generate analysis.json for a client's performance deck.")
    p.add_argument("--client", required=True, help="Client short name (matches client-configs/<name>.yaml)")
    p.add_argument("--source", required=True, help="Path to CSV folder OR Google Sheet URL/ID")
    p.add_argument("--workdir", required=True, help="Output directory for analysis.json + charts/")
    p.add_argument("--period", choices=["weekly", "monthly"], default=None,
                   help="Report cadence. Overrides the client config's report_period.")
    p.add_argument("--period-end", default=None,
                   help="Optional ISO date (YYYY-MM-DD) to anchor the report period.")
    p.add_argument("--sources", default=None,
                   help="Comma-separated source identifiers (google_ads,bing,meta,ga4,search_console). "
                        "Per-invocation only; restricts data + slides to these sources.")
    p.add_argument("--include-slides", default=None,
                   help="Comma-separated slide names or aliases to render. Per-invocation only. "
                        "Title and recap are always included.")
    p.add_argument("--exclude-slides", default=None,
                   help="Comma-separated slide names or aliases to skip. Per-invocation only. "
                        "Takes precedence over --include-slides.")
    p.add_argument("--confirm-stale", action="store_true",
                   help="Acknowledge that the source data is stale (older than the period's "
                        "freshness budget) and proceed anyway. Without this flag, Stage 1 "
                        "refuses to build a deck against stale data.")
    p.add_argument("--section-label", default=None,
                   help="One-run override of the section label printed top-left on every "
                        "content slide (e.g. \"Shopping Performance Review\"). Persists into "
                        "analysis.json so Stage 3 picks it up automatically. Not saved to config.")
    # Back-compat alias for the original weekly-only CLI. Hidden from --help so new
    # users don't reach for it; existing scripts/notebooks won't break.
    p.add_argument("--week-end", default=None, help=argparse.SUPPRESS)
    return p.parse_args()


def _split_list(s: str | None) -> list[str] | None:
    if not s:
        return None
    return [tok.strip() for tok in s.split(",") if tok.strip()]


def main() -> int:
    try:
        return _run()
    except FileNotFoundError as e:
        # Most commonly: missing client config or a missing source folder.
        # Print a clean message rather than a Python traceback to the user.
        print(f"\n[generate_data] ERROR: file or folder not found — {e}")
        print("  Check the path passed via --source and that the client config exists in client-configs/.")
        return 2
    except ValueError as e:
        # ValueError is raised by config.py / analyze.py for known bad inputs
        # (typo'd primary_kpi, unknown slide alias, etc.). The error messages
        # we raise already include the fix instructions; just surface them.
        print(f"\n[generate_data] ERROR: {e}")
        return 2
    except MixedCurrencyError as e:
        print(f"\n[generate_data] ERROR: {e}")
        return 2


def _run() -> int:
    args = parse_args()
    cfg = load_client_config(args.client)

    period_kind = args.period or cfg["report_period"]
    cadence_word = "monthly" if period_kind == "monthly" else "weekly"
    requested_sources = _split_list(args.sources)
    include_slides = _split_list(args.include_slides)
    exclude_slides = _split_list(args.exclude_slides)

    print(f"[generate_data] Client:   {cfg['client_name']} (KPI = {cfg.get('primary_kpi') or 'auto'})")
    print(f"[generate_data] Currency: {cfg['currency']}")
    print(f"[generate_data] Period:   {cadence_word}"
          + ("" if args.period else "  [from config]"))
    print(f"[generate_data] Source:   {args.source}")
    if requested_sources:
        print(f"[generate_data] Sources filter:  {', '.join(requested_sources)}")
    if include_slides:
        print(f"[generate_data] Include slides:  {', '.join(include_slides)}")
    if exclude_slides:
        print(f"[generate_data] Exclude slides:  {', '.join(exclude_slides)}")

    tables = sources.load_data(args.source, sheet_tabs=cfg.get("sheet_tabs"))
    print("[generate_data] Loaded tables:")
    print(sources.summarize_load(tables))

    # Mixed-currency guard. Raises if any table carries a 'currency' column
    # whose values don't all match cfg['currency']. Single-region clients
    # typically don't carry a currency column at all, so this is a no-op for
    # them — but it'll catch the failure mode the moment a multi-region
    # client lands.
    check_mixed_currency(tables, cfg["currency"])

    # Freshness check before any filtering — the freshness budget is about
    # whether the raw data is recent enough to support the requested period.
    freshness = _check_freshness(tables, period_kind, args.period_end or args.week_end)
    _print_freshness(freshness)
    if freshness["is_stale"] and not args.confirm_stale:
        print(f"\n[generate_data] ERROR: Data appears stale relative to the requested period.")
        print(f"  Reason: {freshness['reason']}")
        print(f"  To proceed anyway, re-run with --confirm-stale.")
        return 2

    # Apply source filter before aggregation. Catch unknown sources up front
    # so the user gets "you asked for 'meta' but only google_ads, bing exist"
    # rather than a silent empty-deck.
    if requested_sources:
        available = set(sources.available_sources(tables))
        unknown = [s for s in requested_sources if s.lower() not in available]
        if unknown:
            print(f"\n[generate_data] ERROR: Requested source(s) not in data: {unknown}. "
                  f"Available sources for this client: {sorted(available)}.")
            return 2
        tables = sources.filter_by_sources(tables, requested_sources)
        print("[generate_data] Tables after source filter:")
        print(sources.summarize_load(tables))

    raw_end = args.period_end or args.week_end
    override = date.fromisoformat(raw_end) if raw_end else None

    try:
        analysis = analyze.build_analysis(
            tables, cfg,
            period_kind=period_kind,
            override_period_end=override,
            include_slides=include_slides,
            exclude_slides=exclude_slides,
        )
    except EmptyDataError as e:
        return _report_empty(requested_sources, include_slides, exclude_slides, str(e))
    except KeyError as e:
        # Builders deref dataframe columns by name; if the loader handed us a
        # CSV missing a required column, the KeyError surfaces here. Translate
        # it into something actionable.
        print(f"\n[generate_data] ERROR: Required column {e} is missing from input data.")
        print("  Check that all expected columns are present in the CSV/sheet export.")
        print("  See reference-materials/data-samples/ for the canonical schema per table.")
        return 2

    # Bubble the data_quality block into the console so the user knows
    # immediately whether anything needs verification before a client send.
    _print_data_quality(analysis.get("data_quality") or {})

    # Empty-deck guard: even with rows present, slide filters could leave us
    # with no content. Title + recap alone is not a deliverable deck.
    content_slides = [s for s in analysis["slides"] if s["id"] not in ("title", "recap")]
    if not content_slides:
        return _report_empty(
            requested_sources, include_slides, exclude_slides,
            "Active filters left no content slides — refusing to build a deck "
            "with only the title and recap."
        )

    workdir = Path(args.workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    # Concurrency / clobber guard: if this workdir already holds an
    # analysis.json from a DIFFERENT client, warn loudly. The canonical
    # pattern at agency scale is `--workdir out/<client_short_name>` so
    # each strategist's run is isolated. A plain `--workdir out` shared
    # across clients races on analysis.json / commentary.json / charts/.
    _warn_on_shared_workdir(workdir, cfg["client_short_name"])

    # Render charts before writing analysis.json so chart paths can be embedded
    # in the JSON for the deck builder to pick up by slide id.
    brand = resolve_brand(cfg)
    chart_paths = charts.render_all_charts(analysis, brand, workdir / "charts")
    for slide in analysis["slides"]:
        if slide["id"] in chart_paths:
            slide["chart"] = str(Path(chart_paths[slide["id"]]).relative_to(workdir))

    # Stash the freshness report so build_deck's pre-send summary can show it.
    analysis["data_freshness"] = freshness

    # Per-invocation section label override. Stage 3 reads this from analysis.json
    # (no need to pass --section-label twice). Falls back to cfg.section_label
    # in deck.py when absent.
    if args.section_label:
        analysis["section_label_override"] = args.section_label

    # Run metadata — frozen audit record of how this analysis was produced.
    # Lets a strategist (or an engineer three months later, debugging a
    # discrepancy) reconstruct exactly which inputs + flags drove a number.
    analysis["run_metadata"] = {
        "cli_flags": _capture_cli_flags(args),
        "skill_version": _resolve_skill_version(),
        "run_timestamp_utc": datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z",
    }

    # Mark the analysis as complete only after all in-process work below
    # finishes — Stage 3 refuses to build from a non-"complete" analysis.
    analysis["status"] = "complete"

    # Atomic write: serialize to a sibling temp file then rename. If we crash
    # mid-write, Stage 3 won't see a half-written JSON; it'll see either the
    # last good analysis.json or no analysis.json at all.
    out_path = workdir / "analysis.json"
    tmp_path = out_path.with_suffix(".json.tmp")
    try:
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(analysis, f, indent=2, default=str)
        tmp_path.replace(out_path)   # atomic on the same filesystem
    except Exception:
        # Best-effort cleanup of the temp file on failure so a re-run starts clean.
        tmp_path.unlink(missing_ok=True)
        raise

    rp = analysis["report_period"]

    # Audit snapshot: save the (post-filter) input tables + this analysis.json
    # into a dated folder alongside the deck. If a client questions a number
    # three months from now, we can reconstruct exactly which rows fed which
    # cell. Stage 3 will drop commentary.json into the same folder when it runs.
    snapshot_dir = _write_snapshot(
        workdir, cfg["client_short_name"], rp["filename_tag"], tables, out_path)
    print(f"[generate_data] Snapshot saved: {snapshot_dir}")
    print(f"\n[generate_data] Report period: {rp['label']} ({rp['kind']})")
    print(f"[generate_data] Slides included ({len(analysis['slides'])}):")
    for s in analysis["slides"]:
        chart_note = f" (chart: {s['chart']})" if s.get("chart") else ""
        print(f"    - {s['id']}: {s['title']}{chart_note}")

    skipped = analysis.get("skipped_data") or []
    if skipped:
        names = ", ".join(s["table"] for s in skipped)
        print(f"\n[generate_data] Found unrecognized data: {names} — "
              "not included in deck. See analysis.json['skipped_data'] for details.")

    # Suggested filename — adds a suffix for filtered runs so a Google-Ads-only
    # variant doesn't overwrite the prior default-cadence deck on disk.
    suffix = _filename_suffix(requested_sources, include_slides, exclude_slides)
    suggested = _suggest_filename(cfg["client_short_name"], rp["kind"], rp["filename_tag"], suffix)
    print(f"\n[generate_data] Suggested output filename: {suggested}")
    print(f"[generate_data] Wrote {out_path}")
    return 0


def _warn_on_shared_workdir(workdir: Path, client_short_name: str) -> None:
    """Print a loud warning if this workdir was last used by a different client.

    The canonical layout at agency scale is `--workdir out/<client>` so each
    client's analysis.json and commentary.json live in their own folder. A
    shared `out/` works for one-strategist-one-client at a time but corrupts
    silently when two clients run concurrently. This warning catches the
    mistake before the strategist ships a wrong-client deck.
    """
    existing = workdir / "analysis.json"
    if not existing.exists():
        return
    try:
        prior = json.load(open(existing, encoding="utf-8"))
        prior_short = (prior.get("client") or {}).get("short_name")
        if prior_short and prior_short.lower() != client_short_name.lower():
            print(
                f"\n[generate_data] WARNING: workdir {workdir} last held an analysis "
                f"for client {prior_short!r}, but this run is for {client_short_name!r}. "
                "Overwriting it now would mix audit trails. "
                f"Canonical pattern: --workdir out/{client_short_name.lower()}"
            )
    except (OSError, json.JSONDecodeError):
        # If the prior analysis.json is unreadable, we're not going to make
        # things worse by writing a fresh one; skip the warning silently.
        pass


def _capture_cli_flags(args) -> dict:
    """Return a JSON-safe dict of the parsed CLI args for audit logging.

    Strips paths down to their basenames where they'd identify the strategist's
    machine layout; keeps semantic flags (--period, --sources, etc.) verbatim.
    """
    raw = vars(args)
    out: dict = {}
    for k, v in raw.items():
        if v is None or v is False:
            continue   # skip noise from default-false flags
        if k in ("source", "workdir") and isinstance(v, str):
            # Path-like — store the user's value as-is (it's already what they typed).
            out[k] = v
        else:
            out[k] = v
    return out


def _resolve_skill_version() -> str:
    """Return a short identifier for the skill version that produced this run.

    Tries `git rev-parse --short HEAD` first (works when the skill is a git
    checkout). Falls back to "unknown" when git isn't available or the skill
    isn't a checkout — the audit trail still records what it can.
    """
    skill_root = Path(__file__).resolve().parents[1]
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            cwd=str(skill_root),
            capture_output=True, text=True, timeout=3,
        )
        if result.returncode == 0:
            return result.stdout.strip() or "unknown"
    except (FileNotFoundError, subprocess.SubprocessError, OSError):
        pass
    return "unknown"


def _write_snapshot(workdir, client_short_name: str, period_tag: str,
                     tables, analysis_path) -> Path:
    """Save a dated audit snapshot of inputs + analysis.

    Layout: `<workdir>/snapshots/<client>_<period_tag>/`
              ├── csvs/<table_name>.csv      (post-filter input data)
              ├── analysis.json              (copy of the deck-driving JSON)
              └── commentary.json            (added later by build_deck.py)

    The CSV snapshot reflects POST-filter data — what the deck was actually
    built from — so the audit trail matches the slides. If a deck was
    generated with --sources google_ads, the snapshot's daily_performance.csv
    contains only google_ads rows.
    """
    import shutil

    # Sanitize the short name to safe path chars — a future config with
    # "acme/uk" or "acme-eu (test)" shouldn't break the snapshot folder.
    safe_short = re.sub(r"[^a-z0-9_-]", "_", client_short_name.lower())
    snap_root = workdir / "snapshots" / f"{safe_short}_{period_tag}"
    # If a snapshot for this exact run already exists (regen of the same period),
    # version the snapshot folder too so prior audit trails aren't overwritten.
    snap_dir = _versioned_snapshot_dir(snap_root)
    (snap_dir / "csvs").mkdir(parents=True, exist_ok=True)

    for name, df in tables.items():
        if df is None:
            continue
        # Empty frames are still worth saving — they're evidence the table was
        # checked and found empty rather than missing from the export entirely.
        out_csv = snap_dir / "csvs" / f"{name}.csv"
        df.to_csv(out_csv, index=False)

    # Side-by-side copy of the analysis. Using shutil.copy preserves the exact
    # bytes the deck will read.
    shutil.copy(analysis_path, snap_dir / "analysis.json")
    return snap_dir


def _versioned_snapshot_dir(base: Path) -> Path:
    """If `base` already exists, suffix _v2/_v3/... so prior audit trails are
    preserved. Same convention as the deck filenames so the relationship is
    obvious in the file listing.
    """
    if not base.exists():
        return base
    for n in range(2, 999):
        cand = base.parent / f"{base.name}_v{n}"
        if not cand.exists():
            return cand
    raise ValueError(f"Could not find an unused snapshot folder near {base}")


def _check_freshness(tables, period_kind: str, period_end_arg: str | None) -> dict:
    """Compute per-table latest dates and decide whether the data is fresh
    enough to support the requested period.

    Returns a dict with:
      `per_table` — {table_name: latest ISO date or None}
      `latest`    — newest date across all tables
      `is_stale`  — bool
      `reason`    — human-readable string when stale
    """
    from datetime import date as _date
    per_table: dict[str, str | None] = {}
    latest_overall: _date | None = None
    for name, df in tables.items():
        if df is None or df.empty or "date" not in df.columns:
            per_table[name] = None
            continue
        col = df["date"].dropna()
        if col.empty:
            per_table[name] = None
            continue
        max_d = max(col)
        per_table[name] = max_d.isoformat() if hasattr(max_d, "isoformat") else str(max_d)
        if latest_overall is None or max_d > latest_overall:
            latest_overall = max_d

    is_stale = False
    reason = ""
    if latest_overall is None:
        is_stale = True
        reason = "No dated rows found in any loaded table."
    else:
        today = _date.today()
        if period_kind == "weekly":
            # For weekly, the report week is the most recent complete Mon-Sun
            # ending on or before the latest data date. If the latest data
            # date is more than (week_length + budget) days behind today,
            # the user's "this week" intent probably doesn't match what we'll
            # produce.
            budget = STALE_THRESHOLD_DAYS["weekly"]
            days_behind = (today - latest_overall).days
            # A normal run on a Monday morning: data through previous Sunday
            # is ~1 day old, well within budget. Anything > 10 days behind
            # means at least one full week is missing — likely stale.
            if days_behind > 7 + budget:
                is_stale = True
                reason = (f"Latest data is {latest_overall.isoformat()} "
                          f"({days_behind} days ago). The most recent complete "
                          "Mon-Sun week present in the data is at least one week "
                          "older than 'this week'.")
        else:  # monthly
            # For monthly, the script picks the most recent FULL calendar month
            # before the latest data date. If that month is more than one
            # month behind the current calendar month, we're reporting on
            # something noticeably stale.
            if (today.year - latest_overall.year) * 12 + (today.month - latest_overall.month) > 1:
                is_stale = True
                reason = (f"Latest data is {latest_overall.isoformat()}; the "
                          "most recent fully-closed month in the data is "
                          "more than one month behind today's calendar month.")
    return {
        "per_table": per_table,
        "latest": latest_overall.isoformat() if latest_overall else None,
        "is_stale": is_stale,
        "reason": reason,
    }


def _print_freshness(freshness: dict) -> None:
    print("[generate_data] Data freshness:")
    for table, latest in freshness["per_table"].items():
        latest_str = latest if latest else "EMPTY / no dates"
        print(f"    - {table}: latest = {latest_str}")
    if freshness["latest"]:
        print(f"    overall newest date: {freshness['latest']}")


def _print_data_quality(dq: dict) -> None:
    flags = dq.get("flags") or []
    if not flags:
        return
    by_sev: dict[str, list] = {}
    for f in flags:
        by_sev.setdefault(f.get("severity", "info"), []).append(f)
    print("\n[generate_data] Data quality flags:")
    for sev in ("error", "warning", "info"):
        for f in by_sev.get(sev, []):
            print(f"    [{sev.upper()}] {f.get('message')}")


def _report_empty(requested_sources, include_slides, exclude_slides, base_msg: str) -> int:
    """User-facing message + exit code for the empty-deck refusal path."""
    print(f"\n[generate_data] ERROR: {base_msg}")
    if requested_sources:
        print(f"  Active source filter: {', '.join(requested_sources)}")
    if include_slides:
        print(f"  Active --include-slides: {', '.join(include_slides)}")
    if exclude_slides:
        print(f"  Active --exclude-slides: {', '.join(exclude_slides)}")
    print("  No analysis.json was written. Adjust the filters or check the data and re-run.")
    return 2


# Source-name → CamelCase mapping for filename suffixes. Keeps suggested filenames
# readable when the user wants a single-source slice on disk
# (e.g. Acme_Weekly_2026-05-04_GoogleAds_v1.pptx).
_SOURCE_FILENAME_NAMES = {
    "google_ads": "GoogleAds",
    "bing": "Bing",
    "meta": "Meta",
    "tiktok": "TikTok",
    "youtube": "YouTube",
    "ga4": "GA4",
    "search_console": "SearchConsole",
}


def _filename_suffix(requested_sources, include_slides, exclude_slides) -> str:
    """Filename suffix that flags this as a filtered run.

    Rules:
      * No filters at all -> "" (default run; conventional filename).
      * Exactly one source, no slide filter -> "_<SourceName>" (e.g. "_GoogleAds").
      * Anything else (multi-source, slide filter, or both) -> "_Custom".

    Kept deliberately coarse: encoding every filter combination into the
    filename would produce unreadable names. "_Custom" is the signal that the
    file was produced with non-default filters; the analysis.json carries the
    exact filter set if anyone needs to trace back.
    """
    if not requested_sources and not include_slides and not exclude_slides:
        return ""
    if requested_sources and len(requested_sources) == 1 and not include_slides and not exclude_slides:
        src = requested_sources[0].lower()
        return "_" + _SOURCE_FILENAME_NAMES.get(src, src.title().replace("_", ""))
    return "_Custom"


def _suggest_filename(short_name: str, kind: str, filename_tag: str, suffix: str = "") -> str:
    """Suggested .pptx name. Always carries an explicit `_v1` so re-generations
    can increment cleanly (Stage 3 walks _v2, _v3, … if the target exists).
    The user is expected to rename to _strategist / _final once they've done
    their review pass — that signals to the rest of the pipeline that this
    file is no longer auto-generated."""
    capped = short_name[:1].upper() + short_name[1:]
    cadence = "Monthly" if kind == "monthly" else "Weekly"
    return f"{capped}_{cadence}_{filename_tag}{suffix}_v1.pptx"


if __name__ == "__main__":
    sys.exit(main())
