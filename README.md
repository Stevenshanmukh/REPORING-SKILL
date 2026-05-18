# Forest Digital — Performance Reporting Skill

A Claude Skill that turns a paid-media client's data (Google Ads / Bing / GA4 / Search Console exports) into a branded weekly or monthly performance deck (`.pptx`), with charts, tables, and senior-strategist-tone commentary written by Claude. Built for digital marketing agencies that ship recurring client decks.

**👉 First time here? Start with [QUICKSTART.md](QUICKSTART.md) — it walks you from download to first deck in about 10 minutes.**

This README is the reference index. For the in-conversation workflow (what Claude does when the skill triggers), see [`SKILL.md`](SKILL.md).

## What it produces

A `.pptx` deck with:

- Title slide (client name + period label, branded cover)
- 12-period (weekly) or N-period (monthly, auto-trimmed for young accounts) spend & KPI trend chart
- Period-over-period (WoW or MoM) performance table with directional deltas
- Campaign performance, with optional brand vs non-brand split
- Top search terms (split or flat)
- Geographic performance
- GA4 site context, Search Console organic context
- Multi-year YoY trend + same-month YoY compare (monthly mode, when 2+ years of data exist)
- Recap + blank Next Steps for the strategist

Plus a per-run audit snapshot (CSVs + analysis.json + commentary.json + the `.pptx`) so any number that shipped can be reconstructed months later.

## Requirements

- Python 3.11 or newer
- Dependencies in [`requirements.txt`](requirements.txt): `pandas`, `matplotlib`, `python-pptx`, `pyyaml`, `Pillow`
- Claude Desktop, Claude Code, or claude.ai (the skill runs anywhere with a filesystem + Python)

## Install

### Recommended — two-click install for Claude Desktop users

1. Download **`forest-digital-reporting.skill`** from the [latest GitHub Release](https://github.com/Stevenshanmukh/REPORING-SKILL/releases/latest).
2. Open Claude Desktop → Settings → Capabilities → Skills → "Add Skill" → upload the file.

Then install the Python dependencies on your machine (the skill's scripts currently run on your local Python — cloud execution is on the roadmap):

```
pip install pandas matplotlib python-pptx PyYAML Pillow
```

You can now ask Claude things like *"build this week's deck for Acme"* and the skill will trigger automatically.

### Alternative — clone the repo (developers / contributors)

If you want to modify the skill, run integration tests, or build your own `.skill` package:

1. Clone the repo:
   ```
   git clone https://github.com/Stevenshanmukh/REPORING-SKILL.git
   cd REPORING-SKILL
   ```
2. Install dependencies:
   ```
   pip install -r requirements.txt
   ```
3. Verify with the bundled example:
   ```
   pytest -q
   ```
   All 10 integration tests should pass against synthetic Acme Outdoor data in `reference-materials/example-data/`.

## First run — the Acme example

The repo ships with an example client (`acme`) backed by synthetic CSVs. Build a deck end-to-end:

```
# Stage 1 — aggregate data, render charts, write analysis.json
python scripts/generate_data.py \
  --client acme \
  --source reference-materials/example-data \
  --workdir out/acme

# Stage 2 — write commentary
# Edit out/acme/commentary.json by hand or have Claude write it (see SKILL.md
# and references/commentary-guide.md for the voice/scope rules)

# Stage 3 — assemble the .pptx
python scripts/build_deck.py \
  --client acme \
  --workdir out/acme \
  --output out/acme/Acme_Weekly_2026-05-04_v1.pptx
```

The deck lands at `out/acme/Acme_Weekly_2026-05-04_v1.pptx` along with an audit snapshot at `out/acme/snapshots/acme_2026-05-04/`. Open the `.pptx` in PowerPoint or Google Slides — that's what a real client deck will look like.

## Onboarding your first real client

1. **Config**: copy `client-configs/_template.yaml` to `client-configs/<short_name>.yaml` and fill in the required fields (`client_name`, `client_short_name`, `country`, `geo_granularity`). Set `primary_kpi`, `currency`, `report_period`, and optional `brand_marker` / `nonbrand_marker` if your client splits campaigns that way.

2. **Data**: drop the six standard CSV exports (daily_performance, campaign_performance, search_terms, geo_performance, ga4_summary, search_console) into a folder, OR point `--source` at a Google Sheet URL (the sheet must be shared "anyone with the link can view").

3. **Brand** (if white-labeling): drop the client's logo at `templates/clients/<short_name>_logo.png`, configure `brand_overrides` in the YAML. See [`references/brand-onboarding.md`](references/brand-onboarding.md) for the full convention.

4. **Run** the three stages, same shape as the Acme example. The workdir pattern is `out/<short_name>/` so multiple clients can run concurrently without clobbering each other.

5. **Review**: Stage 3 prints a pre-send summary (headline numbers, slide list, data quality flags, freshness check). The Next Steps slide is intentionally left blank for the strategist to fill in during review — see [`references/commentary-guide.md`](references/commentary-guide.md) for the rule on what commentary may and may not say.

## Repo layout

| Path | What's there |
|---|---|
| [`SKILL.md`](SKILL.md) | The Claude-facing skill instructions (what Claude reads when the skill triggers) |
| [`scripts/`](scripts/) | The three-stage CLI: `generate_data.py` (Stage 1) + `build_deck.py` (Stage 3) + `lib/` |
| `scripts/lib/` | Implementation modules: aggregate, analyze, charts, deck, columns, kpi, slide_registry, sources, config, currency, quality, brand |
| [`client-configs/`](client-configs/) | `_template.yaml` for new clients + the `acme.yaml` example |
| [`reference-materials/example-data/`](reference-materials/example-data/) | Synthetic CSVs for the Acme example (numbers are fake) |
| [`references/`](references/) | `commentary-guide.md` (voice + scope rules), `brand-onboarding.md` (logo / brand-override workflow) |
| [`templates/`](templates/) | Default logo + title hero (placeholders — replace per agency) |
| [`tests/`](tests/) | pytest integration suite |
| `out/` | Working directory — gitignored, never commit. Stage 1 and Stage 3 write here. |

## Customizing for your agency

The repo ships with placeholder Blue Forest Digital brand defaults (blue palette, BFD wordmark). To make this your agency's skill:

1. Replace `templates/logo.png` and `templates/title_hero.jpg` with your agency's defaults.
2. Edit `scripts/lib/brand.py` constants (`PRIMARY`, `ACCENT`, etc.) and the `Brand` dataclass default `wordmark` to match your agency.
3. Per-client white-labeling stays the same — `brand_overrides` in each client config supersedes the defaults.

## Distribution

Each tagged release attaches a `forest-digital-reporting.skill` zip to the [GitHub Releases page](https://github.com/Stevenshanmukh/REPORING-SKILL/releases) for one-click install into Claude Desktop. To build a `.skill` locally during development, run skill-creator's `package_skill.py` against a clean copy of the repo (use `git archive HEAD | tar -x` into a staging directory first so `_private/` and `out/` aren't bundled).

## License

MIT — see [`LICENSE`](LICENSE).

## Status

v1.0.0 — production-ready for paid-search and paid-media clients with standard CSV exports. The roadmap (multi-currency FX, ecom/SaaS-specific KPIs like AOV and MQL→SQL funnels, locale-aware number formatting, performance scaling beyond ~100k rows, snapshot encryption) is open. Contributions welcome.
