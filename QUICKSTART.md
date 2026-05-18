# Quick Start

From zero to your first deck in about 10 minutes.

## What you'll need

1. **Claude Desktop** installed — [claude.ai/download](https://claude.ai/download)
2. **Python 3.11 or newer** on your machine — [python.org/downloads](https://www.python.org/downloads/) (during install, check the box that says "Add Python to PATH")
3. **The `.skill` file** — see Step 1 below

> The skill's scripts currently run on your local Python. Cloud execution (no local Python required) is on the roadmap as v1.1.

---

## Step 1 — Get the `.skill` file

Go to the [latest release](https://github.com/Stevenshanmukh/REPORING-SKILL/releases/latest) and click `forest-digital-reporting.skill` to download it. It saves to your usual Downloads folder.

---

## Step 2 — Install the skill in Claude Desktop

1. Open Claude Desktop.
2. Click your profile / settings icon (typically the gear icon or your initials, top-right or bottom-left depending on the version).
3. Find the **Capabilities** or **Skills** section in the settings panel.
4. Click **Add Skill** (or **Upload Skill** / **Install custom skill** — wording varies by app version).
5. In the file picker that opens, select the `forest-digital-reporting.skill` file you just downloaded.
6. The skill validates and appears in your installed-skills list. Make sure it's **enabled** (toggle on).
7. Close the settings panel.

> **Don't see a Skills section?** Make sure Claude Desktop is updated to the latest version. Skills support shipped in late 2025; older versions don't have it.

---

## Step 3 — Install the Python dependencies

The skill uses a handful of standard Python libraries. Open **PowerShell** (Windows) or **Terminal** (Mac/Linux) and run:

```
pip install pandas matplotlib python-pptx PyYAML Pillow
```

You only need to do this once per machine. It takes about 30 seconds.

> **`pip` not recognized?** That usually means Python wasn't added to your PATH during install. Easiest fix: reinstall Python from python.org and check the "Add Python to PATH" box on the first install screen.

---

## Step 4 — Verify the install with the bundled Acme example

The skill ships with a synthetic example client named **Acme** so you can test the full pipeline before onboarding your real clients.

Open a new chat in Claude Desktop and say:

> **"Build this week's deck for Acme using the bundled example data."**

Claude should:

1. Recognize that the `forest-digital-reporting` skill applies.
2. Run Stage 1 (aggregate the synthetic data, render charts, build `analysis.json`).
3. Write Stage 2 commentary inline in the conversation.
4. Run Stage 3 (assemble the `.pptx`).
5. Tell you where the deck was saved on your machine — typically something like `out/acme/Acme_Weekly_2026-05-04_v1.pptx`.

Open the `.pptx` in PowerPoint or Google Slides. **You'll see 9 slides:** title, KPI trend, week-over-week table, campaign performance, top search terms, geographic performance, GA4 site context, Search Console organic context, and a recap. The numbers are synthetic but the structure is exactly what a real client deck looks like.

> **Heads up:** The first run for any client (including Acme) creates a working directory at `out/acme/` and an audit snapshot at `out/acme/snapshots/acme_2026-05-04/`. These persist between runs so you can reconstruct any deck's numbers later.

---

## Step 5 — Onboard your first real client

When the Acme test deck looks right, you're ready to add a real client.

### 5a — Get your data into the expected shape

The skill needs six CSV exports (or one Google Sheet with six tabs). All six are optional — the skill skips any slide whose data isn't present. The expected tab/file names are:

| Tab / file name | What's in it |
|---|---|
| `daily_performance.csv` | One row per platform per day — date, source, spend, impressions, clicks, conversions, etc. |
| `campaign_performance.csv` | One row per platform per campaign per day — same metrics as daily, plus a `campaign_name` column |
| `search_terms.csv` | One row per platform per search-term per day (for paid-search clients) |
| `geo_performance.csv` | One row per platform per region per day — for the geographic-performance slide |
| `ga4_summary.csv` | Daily GA4 site-context metrics — sessions, users, engagement rate, conversions |
| `search_console.csv` | Daily Search Console organic metrics — impressions, clicks, CTR, position |

The exact column expectations are documented in [`reference-materials/example-data/data-schema.md`](reference-materials/example-data/data-schema.md). The Acme example is a working reference — copy its column structure.

> **Don't have all six?** That's fine. Three or four CSVs is enough for a meaningful deck. The skill drops slides whose data is missing rather than failing.

### 5b — Tell Claude about your client

Open a new chat and say something like:

> **"I want to add a new client to the reporting skill. The client is 'Triactive USA', they're a B2G outdoor fitness equipment company in the US, they run Google Ads and Bing, primary KPI is cost-per-lead, currency is USD, weekly reports."**

Claude will ask a few follow-up questions (campaign-naming convention if any, geo granularity, etc.) and create a config file at `client-configs/<client_short_name>.yaml`.

### 5c — Build a real deck

Once the config exists:

> **"Build this week's deck for Triactive."** (or whichever client name you used)

Same flow as the Acme test. The deck lands in `out/<client_short_name>/` and the snapshot in `out/<client_short_name>/snapshots/`.

---

## Common things you'll want to do

### Use a Google Sheet instead of CSV files

Share the sheet "Anyone with the link → Viewer", then say:

> **"Build this month's deck for Triactive using this sheet: https://docs.google.com/spreadsheets/d/.../edit"**

The skill expects the same six tab names as the CSV file names.

### Build a monthly report instead of weekly

> **"Build the monthly deck for Triactive for April."**

If you don't specify the month, it picks the most recent complete calendar month.

### Filter to just one platform

> **"Build the weekly deck for Triactive, Google Ads only."**

The deck filename gets `_GoogleAds` appended (e.g. `Triactive_Weekly_2026-05-04_GoogleAds_v1.pptx`).

### Rebuild a deck with updated data

Just run it again. The skill auto-suffixes `_v2`, `_v3`, etc. — the prior version is never overwritten.

### See what data the skill is reading

> **"Show me the data quality report for Triactive's latest run."**

Stage 1 emits a freshness check (how recent is the most recent data point?) and a sanity report (negative values, KPI outliers, impossible rows) before building anything.

---

## Customizing the branding

The skill ships with placeholder **Blue Forest Digital** brand defaults (deep blue palette, BFD wordmark). To make it your agency's:

1. Replace `templates/logo.png` with your agency's logo (transparent PNG, ~300px wide works well).
2. Replace `templates/title_hero.jpg` with your title-slide hero image (1920x1080 or similar).
3. Edit `scripts/lib/brand.py` — change `PRIMARY`, `ACCENT`, `DARK_NAVY` hex codes and the `wordmark` default on the `Brand` dataclass.

For per-client white-labeling (different logo/colors per client), see [`references/brand-onboarding.md`](references/brand-onboarding.md).

---

## Troubleshooting

### "I don't see the skill in Claude Desktop's settings"

- Make sure Claude Desktop is updated to the latest version
- Try uploading the `.skill` file again — sometimes the first attempt doesn't take if the app was busy
- Restart Claude Desktop

### "Claude doesn't trigger the skill when I ask for a deck"

- Make sure the skill is **enabled** (toggle on) in settings
- Be explicit in your first request: "Use the forest-digital-reporting skill to build a weekly deck for Acme"
- After Claude triggers the skill once, subsequent requests work with shorter phrasing

### "`ModuleNotFoundError: No module named 'pandas'`"

The Python dependencies aren't installed. Run:
```
pip install pandas matplotlib python-pptx PyYAML Pillow
```

### "Permission denied" writing to the `out/` folder

The skill writes to whatever directory it's installed in. Make sure that directory isn't read-only.

### "My deck looks broken / shows '$' for currency when the client is European"

This is a regression we fixed in the v1.0.0 release. If you're seeing it, you might be on a pre-release version — re-download the `.skill` from the [latest release](https://github.com/Stevenshanmukh/REPORING-SKILL/releases/latest).

### "Claude says it can't find my client's CSV files"

The skill expects either:
- A folder containing the six expected CSV files (named exactly as in the table above), **OR**
- A Google Sheet URL with six tabs of those names

If your filenames or tab names differ, you can override them in the client's `.yaml` config under `sheet_tabs:`.

### Something else

[Open an issue](https://github.com/Stevenshanmukh/REPORING-SKILL/issues/new) on the GitHub repo. Include:
- The full text of your request to Claude
- Any error message Claude relayed back
- The `analysis.json` from the most recent run if available (it's in `out/<client>/analysis.json`)

---

## What's coming next

- **v1.1** — Cloud execution. Skill runs entirely in Claude's Python sandbox; no local Python install needed. Just install the `.skill` and paste a Google Sheets URL.
- **v1.2** — Multi-currency FX rollup, ecom/SaaS-specific KPIs (AOV, MQL→SQL funnel), locale-aware number formatting.

---

## Quick reference — the things you'll type most often

```
"Build this week's deck for <client>."
"Build the monthly deck for <client> for April."
"Build the weekly for <client>, Google Ads only."
"Rebuild last week's deck for <client> with fresh data."
"Add a new client called <name> — they're <vertical>, primary KPI <metric>, currency <ISO code>."
```

That's it. Have fun.
