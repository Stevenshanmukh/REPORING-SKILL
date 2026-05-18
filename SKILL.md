---
name: forest-digital-reporting
description: Generates polished, branded paid-media performance decks (.pptx) for a digital marketing agency's clients at either a weekly or monthly cadence. Trigger this skill any time the user asks to build, generate, or refresh a weekly OR monthly deck, weekly/monthly report, paid-search/paid-media performance report, or performance review for a named client (e.g. "build this week's deck for <client>," "build this month's deck for <client>," "refresh <client>'s monthly numbers," "generate the weekly for <client>," "April recap for <client>"). Also use it whenever the user mentions paid-media reporting, weekly/monthly client decks, client-facing performance presentations, or asks Claude to turn a folder of CSV exports or a Google Sheet of marketing data into a delivery-ready slide deck. The skill loads client data, aggregates into either Monday-Sunday weeks or calendar months, generates branded charts, writes senior-strategist commentary, and assembles a .pptx that opens cleanly in PowerPoint and Google Slides.
---

# Forest Digital — Performance Reporting Skill

This skill turns a client's marketing data into a branded performance deck at either of two cadences:

- **Weekly** (Mon-Sun): tactical, reactive — "what happened this week"
- **Monthly** (calendar month): strategic — "what happened in April"

The deck-builder is deterministic; the commentary is written by you (Claude) based on the data the skill aggregates. The slide list, brand, and structure are identical across cadences — only the time window, labels, comparison basis (WoW vs MoM), and commentary tone differ.

## When to use

User says things like:

**Weekly:**
- "Build this week's deck for Acme"
- "Generate the weekly report for \<client\>"
- "Paid search performance report for the week"

**Monthly:**
- "Build this month's deck for Acme"
- "April recap for \<client\>"
- "Monthly paid-media review"

If they say "this month" / "last month" without further qualification, that means the **most recent FULL calendar month** — never the in-progress current month. In May 2026, "this month's deck" means April data, not May-to-date. (The aggregator enforces this.)

If the user names a client but you don't have a config for them (no `client-configs/<short_name>.yaml`), pause and tell them — onboarding a new client needs that file first (see "Adding a new client").

### Detecting which period the user wants

1. "weekly", "this week", "last week", "WoW" → `--period weekly`
2. "monthly", "this month", "last month", "April recap", "MoM" → `--period monthly`
3. Otherwise → the client config's `report_period` default

When the choice is genuinely ambiguous, default to the config and mention which cadence you used so the user can correct.

## What you produce

A `.pptx` file at a user-supplied (or sensible default) output path.

**The slide list is data-driven, not fixed.** A standard paid-search client lands at 9 slides; a sparse client could be 6; a fully-loaded multi-platform client could be 14. The skill includes a slide when (a) the underlying data table is present and non-empty AND (b) config doesn't suppress it. There's no minimum or maximum.

Slides the skill knows how to build today (in deck order):

1. **Title** — always
2. **Year-Over-Year — [month] vs same month last year** — *monthly mode only*, when same-month-last-year has data
3. **N-Period Spend & KPI trend** — combo chart, primary KPI overlay
4. **Period-Over-Period Performance** — trailing 6 periods with WoW or MoM deltas
5. **Campaign Performance** — when `campaign_performance` has rows
6. **Non-Brand Campaign Performance** — when ≥2 non-brand campaigns exist
7. **Top Search Terms** — when `search_terms` has rows
8. **Geographic Performance** — when `geo_performance` has rows
9. **GA4 Site Context** — when `ga4_summary` has rows
10. **Organic Search Context** — when `search_console` has rows
11. **Multi-Year KPI Trend** — *monthly mode only*, when data spans 2+ calendar years
12. **Recap & Next Steps** — always

### Year-over-year slides (monthly mode only)

Two YoY slides surface automatically in monthly decks when the data supports them. They're never built in weekly mode (week-numbers don't align cleanly across years, and YoY at weekly granularity is misleading more often than useful).

**`yoy_compare` — Same-month YoY comparison**

A transposed table — one row per metric, columns for last year's value, this year's value, and YoY %. Default metrics: Spend, Clicks, Conversions, primary KPI. Override per client with `yoy_compare_metrics:` in YAML (same column vocabulary as `pop_table_columns`).

Skipped (with reason logged to `analysis["skipped_slides"]`) when:
- The report period is partial — the month hasn't closed yet (typically only happens when `--period-end` anchors an in-progress month). Recommendation surfaced: "Run the deck for the prior full month."
- No data exists for the same month one year prior. Recommendation: "This slide will start appearing once the account has 12+ months of history."

When same-month-last-year has very thin spend (< $100), the payload sets `low_baseline_warning: true` so commentary can flag the YoY % as volatile rather than trend-bearing.

**`yoy_trend` — Multi-year KPI line chart**

A line chart with one line per calendar year of data, Jan-Dec x-axis. Older years are rendered light/thin, the current year deep/thick with a highlighted marker on the report month. This is the long-arc context slide — useful for seasonality reads and trajectory framing.

Renders only when 2+ distinct calendar years are present in the data. Otherwise skipped with: "This slide will start appearing once the account has 2+ calendar years of history."

### Slide-inclusion overrides

Slide-inclusion overrides live in client config:
- `force_skip: [ga4_context]` — drops the slide even if data is present
- `force_include: [...]` — runs a builder even with empty data (rarely useful; builder still decides whether to return anything)

Slide IDs are listed in `scripts/lib/slide_registry.py`.

**Filename convention:**
- Weekly: `<Client>_Weekly_<YYYY-MM-DD>.pptx` — Monday of the report week
- Monthly: `<Client>_Monthly_<YYYY-MM>.pptx` — year-month

Stage 1 prints the suggested filename for the current run — use that unless the user asks for something specific.

## Primary KPI

The KPI determines the trend chart's line series, the rightmost column of the period-over-period table, and what the commentary emphasizes. Five named KPIs are supported (defined in `scripts/lib/kpi.py`):

| Key | Math | Format | Direction | When to use |
|---|---|---|---|---|
| `CPA` | spend / conversions | $X.XX | lower is better | lead-gen, generic conversions |
| `CPL` | spend / conversions | $X.XX | lower is better | lead-gen with "Lead" terminology |
| `CPM` | 1000 × spend / impressions | $X.XX | lower is better | awareness / reach campaigns |
| `ROAS` | conversion_value / spend | X.XXx | higher is better | ecommerce / direct response |
| `ROI` | (conversion_value − spend) / spend | X.X% | higher is better | when conversion_value is profit |

Resolution priority:
1. Explicit config (`primary_kpi: CPL`)
2. Inferred from data (`conversion_value` present → ROAS)
3. Default: CPA

To add a new KPI, register it in `scripts/lib/kpi.py` — no other code needs to change.

## Custom table columns (optional)

Tables default to a sensible paid-media layout. Per client, you can override the column list:

```yaml
# Defaults (no config needed for paid-search lead-gen):
# pop_table_columns: [period, spend, clicks, conversions, kpi]
# campaign_columns:  [campaign, spend, clicks, cpc, conversions, kpi]
# geo_columns:       [location, spend, clicks, impressions, conversions]

# Ecommerce example:
pop_table_columns: [period, spend, clicks, transactions, revenue, kpi]
campaign_columns:  [campaign, spend, clicks, transactions, revenue, kpi]

# Awareness / CPM example:
pop_table_columns: [period, spend, impressions, clicks, kpi]
```

The special id `kpi` resolves to whichever column matches `primary_kpi` (CPA, ROAS, CPM, …) — so you don't have to update column lists when you swap KPIs. Column ids and aliases (`leads`, `transactions`, `revenue`, etc.) are defined in `scripts/lib/columns.py`. Typos in config fail at Stage 1 with the list of valid options.

## Per-invocation filters (parsing the user's prompt)

The user can shape a single deck from the prompt without touching config. Three filter types, all CLI flags on Stage 1 (`generate_data.py`), all per-invocation only — never persisted to config:

- `--sources <a,b,c>` — restrict to named data sources
- `--include-slides <a,b,c>` — render only these slides (plus title + recap)
- `--exclude-slides <a,b,c>` — drop these slides

When the user's prompt asks for any of these, parse it into the right flags before running Stage 1.

### Source filter (`--sources`)

Source identifiers and the data they represent:

| Identifier | Source |
|---|---|
| `google_ads` | Google Ads (rows in paid tables tagged `datasource=google_ads`) |
| `bing` | Microsoft Advertising / Bing Ads |
| `meta` | Meta / Facebook Ads |
| `tiktok` | TikTok Ads |
| `youtube` | YouTube Ads |
| `ga4` | Google Analytics 4 (the whole `ga4_summary` table) |
| `search_console` | Google Search Console (the whole `search_console` table) |

Natural-language → flag mapping:

| User says | Flag |
|---|---|
| "Google Ads only" | `--sources google_ads` |
| "Bing only" | `--sources bing` |
| "Meta only" | `--sources meta` |
| "Google Ads and Bing" / "Google + Bing" | `--sources google_ads,bing` |
| "paid search" / "search only" | `--sources google_ads,bing` |
| "all paid" / "paid media" | `--sources google_ads,bing,meta` |
| "exclude Meta" (when client runs it) | `--sources google_ads,bing` (i.e. everything except Meta) |
| "with site context" / "include analytics" | add `ga4` / `search_console` to whatever list you'd otherwise pass |

If the user names a source the client doesn't actually run, Stage 1 fails with a list of available sources for that client — don't guess; tell the user what's available.

### Slide filter (`--include-slides` / `--exclude-slides`)

Slide ids and short aliases the CLI accepts (canonical id in **bold**):

| Slide | Accepts |
|---|---|
| **yoy_compare** | yoy_compare *(monthly only)* |
| **kpi_trend** | trend, kpi, kpi_trend |
| **pop_table** | wow, wow_table, mom, mom_table, pop, pop_table, period_table |
| **campaign_perf** | campaign, campaign_perf, campaign_performance |
| **nonbrand_campaign_perf** | nonbrand, non_brand, nonbrand_campaign_perf |
| (both campaign slides at once) | campaigns |
| **search_terms** | search_terms, queries, terms |
| **geo** | geo, geography, regions, states |
| **ga4_context** | ga4, ga4_context, ga4_summary, site, site_context |
| **organic_context** | organic, organic_context, search_console, sc |
| **yoy_trend** | yoy_trend, multi_year *(monthly only)* |
| (both YoY slides) | yoy, year_over_year |
| **title** / **recap** | title, recap, summary (rarely filtered — they're always rendered) |

Natural-language → flag mapping:

| User says | Flag |
|---|---|
| "just the trend slide" | `--include-slides trend` |
| "just trend and WoW" | `--include-slides trend,wow` |
| "just campaigns and search terms" | `--include-slides campaigns,search_terms` |
| "skip the geo slide" | `--exclude-slides geo` |
| "no GA4" / "skip analytics" | `--exclude-slides ga4` |
| "drop the organic slide" | `--exclude-slides organic` |

`--exclude-slides` takes precedence over `--include-slides`. Title and recap are deck chrome — they're always rendered regardless of include filters, so a "just trend" request becomes a 3-slide deck (title + trend + recap) rather than a single-slide fragment.

### Combining filters

The user can mix and match: `"weekly deck for Acme, Google Ads only, just trend and campaigns"` becomes:

```
python scripts/generate_data.py --client acme --source <...> --workdir out/acme \
  --sources google_ads --include-slides trend,campaigns
```

### Filename suffix for filtered runs

Stage 1's "Suggested output filename" appends a suffix so filtered slices don't overwrite the canonical deck on disk:

| Run | Filename |
|---|---|
| Default (no filters) | `Acme_Weekly_2026-05-04_v1.pptx` |
| Single source only | `Acme_Weekly_2026-05-04_GoogleAds_v1.pptx` |
| Multiple sources or any slide filter | `Acme_Weekly_2026-05-04_Custom_v1.pptx` |

Use the filename Stage 1 prints — the suffix logic is in the CLI, you don't need to construct it yourself.

### Empty-deck refusal

If filters leave no content slides (only title + recap), Stage 1 refuses to build and exits non-zero with a message naming the active filters. Don't run Stage 3 — tell the user what they asked for produced nothing, and suggest either dropping a filter or pointing them at the available sources for the client. Common causes:

- `--sources meta` for a client that doesn't run Meta
- `--include-slides ga4` for a client without GA4 data
- An over-restrictive include that filters out everything driven by available data

## Production-readiness behaviors

These were added before the first real client send. They harden the run path and surface anything that would otherwise be subtle.

### Data freshness

Stage 1 checks the latest date in each loaded table and refuses to proceed if the data is stale relative to the requested period. Budgets:

- **Weekly**: latest data must be within ~10 days of today (data > 10 days behind means at least one full week is missing).
- **Monthly**: the most recent fully-closed month in the data must be within one calendar month of today.

When stale, Stage 1 prints the specific reason and exits non-zero. Override with `--confirm-stale` once you've reviewed and decided to proceed anyway. The freshness report (per-table latest dates + overall newest) is included in every Stage 1 summary and persisted to `analysis.json["data_freshness"]`.

### Sanity checks (data quality)

Before charts and tables are built, `analyze.py` runs a battery of cheap correctness checks and emits findings to `analysis["data_quality"]["flags"]`. Each flag has a severity:

- **error** — refuse-to-send territory (e.g. negative spend/clicks/impressions/conversions; "verify before sending")
- **warning** — render in deck as a small footnote on relevant slides (e.g. latest-period CPA > 5× trailing 4-period median; clicks recorded with zero impressions)
- **info** — diagnostic only, not rendered

Adding a new check: write a function in `scripts/lib/quality.py` matching the `_check_*` signature and register it in `CHECKS`. The slide footnote is keyed by `flag["slides"]`.

### Currency

Every monetary value in the deck (axis ticks, table cells, summary) uses the symbol resolved from the client's `currency` config (default `USD`). The map lives in `scripts/lib/currency.py`; unknown ISO codes fall back to a code-prefix (`BRL 1,200.00`) rather than failing.

If any source table contains a `currency` column whose values disagree with the config, Stage 1 raises `MixedCurrencyError` and refuses to roll up the data. Fix at the export level (filter to one currency, or convert before export) rather than in the skill.

### Pre-send summary

After Stage 3 writes the .pptx, it prints a structured summary to stdout: client, period, file path, headline numbers (spend / conversion-label / KPI with period-over-period deltas), slide list with commentary checkmarks, skipped-slide reasons, freshness status, data quality flags, and a confirmation prompt:

> "Ready to send? Reply 'yes' to confirm or describe changes."

When you're driving the skill on behalf of the user, **read this summary back to them and pause for confirmation** before treating the deck as deliverable. Don't paste the .pptx path until they've signed off.

### Regeneration without re-pulling data

The workdir caches `analysis.json` and `commentary.json`. To regenerate the deck without re-running Stage 1:

- **Polish commentary only** → edit `<workdir>/commentary.json` and re-run `build_deck.py`. No data refresh needed.
- **Re-render charts** → re-run `build_deck.py`; charts come from the analysis.json's referenced paths (already in `<workdir>/charts/`). Stage 1 re-runs only when source data has changed.

### Auto-versioning

Stage 1's suggested filename always carries `_v1` (e.g. `Acme_Weekly_2026-05-04_v1.pptx`). Stage 3 increments to `_v2`, `_v3`, … if the target already exists. Pass `--overwrite` to skip the auto-versioning when you really do mean to replace the existing file.

After the strategist's review pass, rename the file to `_strategist` or `_final` — that signals to the rest of the pipeline (and to your own file listing) that the deck is no longer auto-generated and shouldn't be touched by another regen.

### Audit snapshots

Every Stage 1 run writes a dated audit snapshot alongside the deck:

```
<workdir>/snapshots/<client>_<period_tag>/
  ├── csvs/
  │   ├── daily_performance.csv
  │   ├── campaign_performance.csv
  │   └── …
  ├── analysis.json
  └── commentary.json    (added by Stage 3 once commentary is written)
```

The CSVs are the **post-filter** data — what the deck was actually built from. If a deck was generated with `--sources google_ads`, the snapshot's `daily_performance.csv` contains only google_ads rows. This means three months from now, when a client questions a specific number, you can open the snapshot folder for that exact period and reconstruct what fed each cell.

Regen behavior: if a snapshot folder for the same `<client>_<period_tag>` already exists, the new run lands in `_v2`, `_v3`, etc. so prior audit points are preserved.

### Actionable error messages

Stage 1 and Stage 3 wrap known failure modes with human-readable messages that name the problem and suggest the fix:

- Missing client config → "No config found for client 'foo'. Expected at: …"
- Bad `primary_kpi` token → "primary_kpi 'XPA' is not a known KPI. Valid options: CPA, CPL, …"
- Required CSV column missing → "Table 'daily_performance' is missing required column(s): ['spend']. Fix: add the missing column to the source CSV/sheet export and re-run Stage 1."
- Source folder/file not found → "file or folder not found — …"
- Mixed currencies in data → spelled-out conflict + three fix options

If you see a raw Python traceback reach the user, it's a bug — wrap it.

## Three-stage workflow

You drive the skill in three stages. Don't skip the human-judgment stage in the middle — that's where the deck stops being a generated artifact and starts being agency work.

### Stage 1 — Aggregate the data

```
python scripts/generate_data.py \
  --client <short_name> \
  --source <path-to-csv-folder OR Google Sheet URL/ID> \
  --workdir out \
  [--period weekly|monthly] \
  [--period-end YYYY-MM-DD] \
  [--sources google_ads,bing,...] \
  [--include-slides trend,campaigns] \
  [--exclude-slides geo,ga4]
```

- `--client` matches a file in `client-configs/<short_name>.yaml`. The bundled `acme` example ships pre-configured.
- `--source` is a local folder of CSVs or a Google Sheet URL/ID (requires "anyone with the link can view").
- `--period` overrides the config's `report_period`.
- `--period-end` anchors the report to a specific window. Weekly: any date (script walks to the Sunday on/before). Monthly: any date inside the target month. Default: most recent complete period.
- `--sources` / `--include-slides` / `--exclude-slides` — per-invocation filters. See the **Per-invocation filters** section above for parsing guidance.

This produces:
- `<workdir>/analysis.json` — slide payloads + KPI metadata + skipped_data log
- `<workdir>/charts/*.png` — branded chart images

Skim `analysis.json` to understand the shape of the period. Pay attention to:
- `report_period` / `previous_period` — date ranges and `kind` (weekly/monthly)
- `client.primary_kpi*` — which KPI the deck is built around
- `totals_this_period` / `pop_deltas` — the headline arc
- `slides[]` — exactly which slides will appear, in order
- `skipped_data[]` — any loaded tables the skill didn't know how to use (typically: a CSV the user dropped in but no slide builder exists for yet). If non-empty, mention this to the user so they know nothing went silently missing.

If `daily_performance` is empty, the script raises. Don't proceed — diagnose the source.

### Stage 2 — Write the commentary

Read `references/commentary-guide.md` carefully — that guide is the single biggest determinant of whether the deck reads like agency work or like generated output. The short version:

- Senior-strategist voice. Causal, not descriptive. Specific. No filler.
- **Retrospective and analytical only.** Describe what changed, by how much, likely why. Never write predictions, "we should" statements, or forward-looking recommendations. The Next Steps slide is the strategist's territory — leave it blank for them to fill in during review. See the **Scope** section at the top of `references/commentary-guide.md`.
- **Tone shifts with period**: weekly is tactical/reactive; monthly is strategic/synthesizing.
- Reference the actual KPI by name (CPA, CPL, ROAS, …) — the commentary guide notes which is in play; read `analysis["client"]["primary_kpi_label"]` to see what to call it.
- 1–2 sentences per content slide; 1 for GA4 and Search Console; 3–5 bullets for the recap.

Write commentary for every slide id in `analysis.json["slides"]`. Save to `<workdir>/commentary.json`. The shape (monthly mode, fully populated):

```json
{
  "yoy_compare": "...",
  "kpi_trend": "...",
  "pop_table": "...",
  "campaign_perf": "...",
  "search_terms": "...",
  "geo": "...",
  "ga4_context": "...",
  "organic_context": "...",
  "yoy_trend": "...",
  "recap": ["bullet 1", "bullet 2", "bullet 3"]
}
```

`yoy_compare` and `yoy_trend` only appear in monthly decks — skip them in weekly commentary. Whatever's in `analysis["slides"]` is what you write for. Anything in `analysis["skipped_slides"]` is intentionally absent and may be worth mentioning to the user (e.g. "Multi-year trend skipped — account is in year 1; will appear in next year's recap.").

Skip the `title` slide id — it has no commentary. Skip any slide id not in `analysis["slides"]` — it isn't being rendered.

### Stage 3 — Assemble the deck

```
python scripts/build_deck.py \
  --client <short_name> \
  --workdir out \
  --output "<suggested_filename_from_stage_1>"
```

The deck builder reads `analysis.json` and `commentary.json`, applies the deck chrome (logo, section label, separator, page numbers), and produces the .pptx. It does no conditional logic — it just renders what `analysis.json` lists.

Report the final path to the user when done.

## Data input conventions

Two supported sources:

### Folder of CSVs

Drop these standard exports into a folder:
- `daily_performance.csv`, `campaign_performance.csv`, `search_terms.csv`, `geo_performance.csv`, `ga4_summary.csv`, `search_console.csv`

The loader matches on filename ending, so Google Sheets' default export names (`Acme_Reporting_Data - daily_performance.csv`) work without renaming.

**Extra CSVs are not ignored.** Any other `.csv` in the folder gets loaded under its stem (e.g. `youtube_performance.csv` → table key `youtube_performance`) and surfaces in `analysis["skipped_data"]`. No slide is built for unrecognized tables, but the user is told they exist — so a typo'd filename or a brand-new platform export doesn't silently disappear.

### Google Sheet

Pass the full sheet URL or bare sheet ID. Each tab must match the tab names in the client's `sheet_tabs` mapping. **Sharing must be "anyone with the link can view"** for the gviz CSV export to work.

### Data freshness for monthly mode

Monthly aggregation needs the full target month present in the data. If the data set ends mid-month, the script picks the most recent month that closed before the latest data date. Force a specific month with `--period-end YYYY-MM-DD`.

## Adding a new client

1. Copy `client-configs/_template.yaml` to `client-configs/<short_name>.yaml`.
2. Fill in the required fields (`client_name`, `brand_marker`, `nonbrand_marker`, `country`, `geo_granularity`).
3. Set `primary_kpi` if the client isn't a CPA default (otherwise omit and let the skill infer).
4. Set `report_period: weekly` or `monthly`.
5. Override `pop_table_columns` / `campaign_columns` if the vertical needs different metrics (ecommerce → transactions/revenue; awareness → impressions/CPM).
6. Use `force_skip: [...]` to suppress slides; the `has_*` flags are documentation only and don't gate slide inclusion (data presence does).
7. Run the three stages as usual.

The skill discovers new clients automatically — no code changes required.

## Adding support for a new data source / slide

If a client starts running a platform the skill doesn't have a slide for (e.g. YouTube), the flow is:

1. Drop the CSV into the source folder — it'll show up in `skipped_data` automatically. No crash, deck still builds.
2. When you're ready to add the slide:
   - Write a `_build_<name>` function in `scripts/lib/analyze.py` matching the existing builder shape.
   - Register a `SlideSpec` in `scripts/lib/slide_registry.py` pointing at it.
   - Add a renderer to `scripts/lib/deck.py` keyed on the slide's `type`.
3. No config or other code changes needed.

The slide registry's order determines deck order. Builders return `None` to skip themselves at runtime (e.g. nonbrand_campaign_perf skips when there are fewer than 2 non-brand campaigns).

## Edge cases you'll hit

- **Sparse-conversion weeks**: a single-conversion week makes CPA look like a spike on the trend chart. Address in `kpi_trend` commentary as volume noise, not efficiency break. Monthly mode usually smooths this out.
- **Young accounts (< 12 periods of history)**: trend chart and pop_table auto-trim to the periods that have data. A 3-month-old account renders "Spend (last 3 months)" with 3 bars — not 9 empty padding bars.
- **Year-over-year**: not in v1. Monthly mode shows MoM only. YoY support will come when accounts have 12+ months of history. Don't manufacture YoY framing in commentary.
- **In-progress month**: if the user says "build this month's deck" mid-month, the script reports the most recent FULL calendar month. Tell the user which month you reported on so there's no ambiguity.
- **Bing geo data with empty regions**: aggregator drops empty-region rows so "Unknown" doesn't headline. Mention briefly in commentary only if load-bearing.
- **Only 1 non-brand campaign**: non-brand slide auto-suppressed.
- **Google Sheet not shared**: gviz returns HTML; loader prints per-tab errors and tables load empty. Tell the user to fix sharing.
- **Missing client config**: loader raises with the expected path. Walk the user through `_template.yaml`.
- **Unrecognized data**: shows up in Stage 1's `Found unrecognized data:` line and in `analysis.json["skipped_data"]`. Pass-through for now; tells you it's time to add a slide builder.
- **Period-end in the future or no data**: script errors with a clear message. Default to omitting `--period-end`.

## File layout

```
forest-digital-reporting/
├── SKILL.md                          (this file)
├── scripts/
│   ├── generate_data.py              Stage 1 CLI
│   ├── build_deck.py                 Stage 3 CLI
│   └── lib/
│       ├── aggregate.py              period bucketing + derived metrics
│       ├── analyze.py                slide payload assembly (registry-driven)
│       ├── slide_registry.py         declarative slide list + builder map
│       ├── columns.py                column registry + per-slide defaults
│       ├── kpi.py                    KPI registry (CPA, CPL, CPM, ROAS, ROI)
│       ├── charts.py                 branded matplotlib charts
│       ├── deck.py                   python-pptx assembly
│       ├── config.py                 client config loader + validation
│       ├── brand.py                  brand tokens
│       └── sources.py                CSV folder + Google Sheet ingestion
├── client-configs/
│   ├── _template.yaml                copy this for a new client
│   └── acme.yaml                     bundled example client (synthetic data)
├── templates/                        default logo + title hero (placeholders — replace per agency)
├── references/
│   ├── commentary-guide.md           read before Stage 2 (covers both periods + KPI variants)
│   └── brand-onboarding.md           per-client logo + brand-override workflow
├── reference-materials/
│   └── example-data/                 synthetic CSVs paired with the acme example
├── tests/                            pytest integration suite — `pytest -q` to verify install
└── out/                              workdir (gitignored; analysis.json, commentary.json, charts/, *.pptx land here)
```

## One-shot examples

The bundled `acme` example client (in `client-configs/acme.yaml`) is paired with synthetic CSVs under `reference-materials/example-data/`. Use it to verify your install and as a working template when onboarding your first real client.

### Weekly deck — Acme's most recent complete week

```
python scripts/generate_data.py --client acme --source reference-materials/example-data --workdir out/acme
# Read out/acme/analysis.json, write commentary, save to out/acme/commentary.json
python scripts/build_deck.py --client acme --workdir out/acme --output "out/acme/Acme_Weekly_2026-05-04_v1.pptx"
```

### Monthly deck — Acme (April 2026 from May-dated data)

```
python scripts/generate_data.py --client acme --source reference-materials/example-data --workdir out/acme --period monthly
# Read out/acme/analysis.json (will report on April), write monthly-tone commentary
python scripts/build_deck.py --client acme --workdir out/acme --output "out/acme/Acme_Monthly_2026-04_v1.pptx"
```

The canonical workdir pattern is `out/<client_short_name>/` — each client's runtime files (analysis.json, commentary.json, charts/, snapshots/, the rendered .pptx) live in their own folder. The output `.pptx` opens in PowerPoint and Google Slides.
