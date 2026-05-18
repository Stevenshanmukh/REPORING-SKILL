# Example data schema

This folder contains synthetic example data for a fictional "Acme Outdoor"
client. Same schema as a real client's exports — the file naming follows
the loader's conventions in `scripts/lib/sources.py`.

## Files

| File | Description |
|---|---|
| `daily_performance.csv` | Per-day, per-campaign, per-platform rollup of clicks/spend/impressions/conversions. The primary table — drives the trend chart and PoP table. |
| `campaign_performance.csv` | Same rows as daily, plus an `avg_cpc` column. Used for the campaign and non-brand campaign slides. |
| `search_terms.csv` | 30-day rolling window of search terms by campaign. |
| `geo_performance.csv` | 30-day rolling window of geo data by state. |
| `ga4_summary.csv` | Daily site-level traffic + conversions from GA4. |
| `search_console.csv` | 90-day rolling window of organic query performance. |

## Numbers are synthetic

Nothing here reflects a real client. The generator (`_private/tools/generate_acme_data.py`
in the maintainer's working tree) seeds RNG so the data is reproducible.

## Using this data

```
python scripts/generate_data.py --client acme --source reference-materials/example-data --workdir out/acme
```

See SKILL.md for the full three-stage workflow.
