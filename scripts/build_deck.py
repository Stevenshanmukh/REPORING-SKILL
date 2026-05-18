"""Stage 3 CLI: assemble the final .pptx from analysis + commentary + charts.

Reads:
    <workdir>/analysis.json    — slide list, data payloads, chart paths
    <workdir>/commentary.json  — Claude-written commentary keyed by slide id
    <workdir>/charts/*.png     — chart images (referenced from analysis.json)

Writes:
    <output>                   — the final .pptx

Filename convention (period-aware):
    Weekly:  <Client>_Weekly_<YYYY-MM-DD>.pptx   (Monday of the report week)
    Monthly: <Client>_Monthly_<YYYY-MM>.pptx     (year-month of the report)
Stage 1 prints the suggested filename for the current report — prefer that.

Regeneration:
    If the requested output file already exists, this script auto-suffixes
    the new file `_v2`, `_v3`, … so a re-run never silently clobbers a deck
    that may already be in the user's review. Pass `--overwrite` to skip the
    auto-versioning (use when you really do want to replace the existing file
    — e.g. after fixing a commentary typo).

    To regenerate just the deck assembly without re-pulling data, leave the
    cached analysis.json + commentary.json in place and re-run this script.
    To regenerate commentary too, leave analysis.json in place, rewrite
    commentary.json, then re-run. Stage 1 only needs to re-run when source
    data has changed.
"""
from __future__ import annotations
import argparse
import json
import re
import sys
from pathlib import Path


def _sanitize_short_name(name: str) -> str:
    """Match the path sanitization used by generate_data._write_snapshot so
    Stage 3 finds the snapshot folder Stage 1 created when the client short
    name contains characters that aren't safe for a path component.
    """
    return re.sub(r"[^a-z0-9_-]", "_", name.lower())

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib import deck
from lib.config import load_client_config, resolve_brand


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Assemble the performance deck from analysis + commentary.")
    p.add_argument("--client", required=True, help="Client short name")
    p.add_argument("--workdir", required=True, help="Directory containing analysis.json and charts/")
    p.add_argument("--output", required=True, help="Path for the output .pptx")
    p.add_argument("--commentary", default=None,
                   help="Path to commentary.json (defaults to <workdir>/commentary.json)")
    p.add_argument("--overwrite", action="store_true",
                   help="If the output file exists, replace it instead of auto-suffixing _v2/_v3/...")
    p.add_argument("--section-label", default=None,
                   help="One-run override of the section label printed on every content slide. "
                        "Takes priority over both the analysis.json override and the client config value.")
    return p.parse_args()


def main() -> int:
    try:
        return _run()
    except FileNotFoundError as e:
        print(f"\n[build_deck] ERROR: {e}")
        return 2
    except ValueError as e:
        print(f"\n[build_deck] ERROR: {e}")
        return 2


def _run() -> int:
    args = parse_args()
    cfg = load_client_config(args.client)
    brand = resolve_brand(cfg)

    workdir = Path(args.workdir)
    analysis_path = workdir / "analysis.json"
    if not analysis_path.exists():
        raise FileNotFoundError(
            f"analysis.json not found at {analysis_path}. "
            "Run generate_data.py first to produce it."
        )
    with open(analysis_path, encoding="utf-8") as f:
        analysis = json.load(f)

    # Defense against a half-written analysis: Stage 1 sets status="complete"
    # only after every chart renders and the JSON is atomically swapped in.
    # If we see anything else, Stage 1 didn't finish — bail rather than ship
    # a deck from incomplete data.
    if analysis.get("status") != "complete":
        raise ValueError(
            f"analysis.json at {analysis_path} is not marked complete "
            f"(status={analysis.get('status')!r}). Re-run generate_data.py "
            "to produce a fresh, complete analysis before building the deck."
        )

    commentary_path = Path(args.commentary) if args.commentary else workdir / "commentary.json"
    if commentary_path.exists():
        with open(commentary_path, encoding="utf-8") as f:
            commentary = json.load(f)
    else:
        print(f"[build_deck] No commentary file at {commentary_path} — slides will render without commentary.")
        print(f"            (Write commentary to {commentary_path} and re-run this script to add it.)")
        commentary = {}

    requested = Path(args.output)
    requested.parent.mkdir(parents=True, exist_ok=True)
    output = requested if args.overwrite else _versioned_path(requested)
    if output != requested:
        print(f"[build_deck] {requested.name} already exists; writing {output.name} instead. "
              "Use --overwrite to replace.")

    # Section label priority: CLI flag > analysis.json override (set by Stage 1) > config > skill default.
    section_label = (
        args.section_label
        or analysis.get("section_label_override")
        or cfg.get("section_label")
        or deck.DEFAULT_SECTION_LABEL
    )
    deck.build_deck(analysis, commentary, workdir, brand, output,
                    section_label=section_label)

    print(f"[build_deck] Wrote {output} ({len(analysis['slides'])} slides)")

    # Copy commentary.json + the final .pptx into the audit snapshot folder
    # Stage 1 created. If multiple regens happened, find the most-recent
    # snapshot folder for this period_tag — that's the run this deck belongs to.
    _copy_into_snapshot(
        workdir,
        cfg["client_short_name"],
        analysis.get("report_period", {}).get("filename_tag"),
        commentary_path if commentary else None,
        output,
    )

    _print_pre_send_summary(analysis, commentary, output)
    return 0


def _copy_into_snapshot(workdir: Path, client_short_name: str,
                         period_tag: str | None,
                         commentary_src: Path | None,
                         pptx_src: Path) -> None:
    """Drop commentary.json + the final .pptx into the audit snapshot folder
    Stage 1 produced.

    If snapshots have been versioned (`_v2` etc. because of regen), copy into
    the most recent one — the audit trail belongs with the latest snapshot,
    not an earlier audit point. If no snapshot exists (Stage 1 wasn't run
    here), the copy is a quiet no-op so build still succeeds.

    The .pptx is the rendered deliverable; together with the CSVs +
    analysis.json + commentary.json already in the folder, the snapshot is
    self-contained for reconstruction of any number that ever shipped.
    """
    import shutil
    if not period_tag:
        return
    base = workdir / "snapshots" / f"{_sanitize_short_name(client_short_name)}_{period_tag}"
    if not base.exists():
        return
    candidates = sorted(
        [p for p in base.parent.iterdir()
         if p.is_dir() and (p.name == base.name or p.name.startswith(base.name + "_v"))],
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    if not candidates:
        return
    snap = candidates[0]
    if commentary_src and commentary_src.exists():
        shutil.copy(commentary_src, snap / "commentary.json")
    if pptx_src.exists():
        # Preserve the exact filename the strategist sees on disk so the
        # snapshot matches the deck-versioning convention (_v1, _v2, ...).
        shutil.copy(pptx_src, snap / pptx_src.name)
    print(f"[build_deck] Snapshot updated: {snap}")


_VERSION_TAIL_RE = re.compile(r"_v(\d+)$")
_VERSION_ANY_RE = re.compile(r"_v\d+")


def _versioned_path(target: Path) -> Path:
    """Auto-suffix the path to avoid overwriting an existing deck.

    Two cases the canonical workflow produces:
    - Target ends in `_vN`: bump the counter. `_v1` exists → `_v2`, etc.
    - Target has no `_vN` (someone bypassed Stage 1's suggested filename):
      treat the bare name as version 1, so the next file is `_v2`.

    Pathological case: `Report_v1_final_v2.pptx` (a `_vN` mid-stem AND a
    version tail). Only the trailing `_vN` is treated as the version suffix;
    a one-time warning prints so the strategist sees that the rename
    convention diverged from the skill's expectation.
    """
    if not target.exists():
        return target
    stem, suffix = target.stem, target.suffix

    if _VERSION_TAIL_RE.search(stem) and len(_VERSION_ANY_RE.findall(stem)) > 1:
        print(
            f"[build_deck] WARNING: filename {target.name!r} contains multiple "
            "'_vN' tokens. Only the trailing one is treated as the version "
            "suffix; if you renamed the file manually, consider stripping the "
            "extra '_vN' to avoid confusion in future regens."
        )

    m = _VERSION_TAIL_RE.search(stem)
    if m:
        base = stem[: m.start()]   # everything before the trailing `_vN`
        start = int(m.group(1)) + 1
    else:
        base = stem
        start = 2
    for n in range(start, 999):
        candidate = target.with_name(f"{base}_v{n}{suffix}")
        if not candidate.exists():
            return candidate
    raise ValueError(f"Could not find an unused versioned filename near {target}")


def _print_pre_send_summary(analysis: dict, commentary: dict, output: Path) -> None:
    """Pre-send summary printed at the tail of Stage 3.

    The shape is intentionally compact and human-scannable: period, slides,
    headline numbers, data caveats, file path, confirmation prompt. The Claude
    using the skill is expected to read this back to the user and pause for
    confirmation before treating the deck as ready to send.
    """
    rp = analysis.get("report_period") or {}
    client = analysis.get("client") or {}
    currency = client.get("currency_symbol", "$")
    totals = analysis.get("totals_this_period") or {}
    deltas = analysis.get("pop_deltas") or {}
    fresh = analysis.get("data_freshness") or {}
    dq = (analysis.get("data_quality") or {}).get("flags") or []
    skipped = analysis.get("skipped_slides") or []

    delta_word = "MoM" if rp.get("kind") == "monthly" else "WoW"

    print("\n" + "=" * 72)
    print("PRE-SEND SUMMARY")
    print("=" * 72)
    print(f"Client:   {client.get('name', '?')}")
    print(f"Period:   {rp.get('label', '?')} ({rp.get('kind', '?')})")
    print(f"File:     {output}")

    # Headline numbers — KPI, spend, conversions, with the period-over-period delta
    spend = totals.get("spend")
    conv = totals.get("conversions")
    kpi_col = (client.get("primary_kpi") or "").lower()
    kpi_val = totals.get(kpi_col)
    print()
    print("Headline numbers:")
    if spend is not None:
        delta = _fmt_pct(deltas.get("spend"))
        print(f"  Spend:        {currency}{spend:,.2f}{delta}")
    if conv is not None:
        delta = _fmt_pct(deltas.get("conversions"))
        try:
            print(f"  {client.get('conversion_label', 'Conversions')}:        {int(conv):,}{delta}")
        except Exception:
            print(f"  {client.get('conversion_label', 'Conversions')}:        {conv}{delta}")
    if kpi_val is not None and kpi_col:
        delta = _fmt_pct(deltas.get(kpi_col))
        kpi_fmt = client.get("primary_kpi_format", "currency")
        rendered = _render_kpi_value(kpi_val, kpi_fmt, currency)
        print(f"  {client.get('primary_kpi_label', kpi_col.upper())}:          {rendered}{delta}")

    # Slides included
    print()
    print(f"Slides ({len(analysis.get('slides') or [])}):")
    for s in analysis.get("slides") or []:
        # ASCII-safe markers so Windows cp1252 console doesn't choke. The
        # deck itself (a .pptx) uses UTF-8 internally and renders unicode fine.
        has_comm = "x" if commentary.get(s["id"]) else " "
        print(f"  [{has_comm}] {s['id']}: {s.get('title', '')}")

    if skipped:
        print()
        print(f"Slides skipped ({len(skipped)}):")
        for s in skipped:
            print(f"  - {s['slide_id']}: {s.get('reason', '')}")
            if s.get("recommendation"):
                # ASCII arrow so Windows cp1252 console doesn't choke on a print.
                print(f"      -> {s['recommendation']}")

    # Data freshness
    if fresh.get("latest"):
        print()
        print(f"Data freshness: latest data {fresh['latest']}"
              + (" — stale per period budget" if fresh.get("is_stale") else " — fresh"))

    if dq:
        print()
        print(f"Data quality flags ({len(dq)}):")
        for f in dq:
            sev = f.get("severity", "info").upper()
            print(f"  [{sev}] {f.get('message')}")
    else:
        print()
        print("Data quality: no flags raised.")

    print()
    print("Ready to send? Reply 'yes' to confirm or describe changes.")
    print("(You can regenerate just the deck without re-pulling data by editing "
          "commentary.json and re-running this script; --overwrite skips auto-versioning.)")
    print("=" * 72)


def _render_kpi_value(value: float, fmt: str, currency: str) -> str:
    if value is None:
        return "—"
    if fmt == "currency":
        return f"{currency}{value:,.2f}"
    if fmt == "ratio":
        return f"{value:.2f}x"
    if fmt == "percent":
        return f"{value * 100:.1f}%"
    return str(value)


def _fmt_pct(d: float | None) -> str:
    """Render a period-over-period delta as a parenthesized signed percent."""
    if d is None:
        return ""
    sign = "+" if d >= 0 else ""
    return f"  ({sign}{d * 100:.1f}%)"


if __name__ == "__main__":
    sys.exit(main())
