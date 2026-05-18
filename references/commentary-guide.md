# Commentary Guide

This guide tells you (Claude) how to write the commentary that goes on each slide. The deck builder consumes a single JSON file (`out/commentary.json`) that maps slide ids to commentary strings. Your job is to read `out/analysis.json` and produce that file.

The commentary is the single biggest determinant of whether the deck reads like agency work or like a generated report. Treat it like writing — not template-filling.

## Scope: retrospective and analytical only

**Commentary describes what already happened — never what should happen next.** AI-generated commentary in this deck is bounded to:

- **What changed** — the metric and the direction
- **By how much** — the size of the move, in % or absolute terms
- **Likely why** — the causal read on the cause (auction softening, channel mix shift, a one-conversion week, etc.)

That's the whole job. The strategist who reviews the deck owns the forward-looking judgment.

**Don't write:**
- Predictions ("CPA should continue to improve next week…", "we expect volume to recover…")
- Recommendations ("we should add negative keywords for…", "consider scaling non-brand…")
- Forward-looking action statements ("plan to refresh creative", "test new audiences")
- Hedged advice ("might be worth exploring…", "could benefit from…")
- Any "we should" / "we recommend" / "next we will" phrasing

The **Next Steps** column on the recap slide is the strategist's column — leave it blank. The deck builder renders a faint "Strategist to complete during review" placeholder there; don't try to fill it in commentary.

Why this rule exists: the strategist reviewing the deck has account context the skill doesn't — pacing constraints, client priorities, in-flight tests, budget conversations. AI-generated "we should" statements pre-empt that judgment and can land in the client's hands without proper vetting. Keeping commentary purely descriptive keeps the strategist clearly in the loop on every action proposed.

If you find yourself wanting to say "we should X" or "X is a candidate for Y", rewrite to describe the *observation* that motivates the suggestion. Example: instead of "'public park exercise equipment' is a negative keyword candidate", write "'public park exercise equipment' absorbed $12.34 on a single click with no conversion." The strategist will draw the conclusion.

---

This skill supports two cadences — **weekly** (Mon-Sun) and **monthly** (calendar months). The slide list and writing rules are identical across both; only the **tone**, the **time-window references**, and the **delta acronym** (WoW vs MoM) shift. Read `analysis.json["report_period"]["kind"]` first — it tells you which mode you're in.

It also supports five primary KPIs (CPA, CPL, CPM, ROAS, ROI). Before drafting, check `analysis.json["client"]["primary_kpi_label"]` — that's the name the deck displays, and it's the metric your commentary should anchor on. Don't write about CPA if the deck is built around ROAS, and don't write about ROAS if it's a CPM awareness account. The metric direction matters for word choice too: CPA/CPL/CPM/CPC are cost metrics where "down" is good ("CPA improved 34%"); ROAS/ROI are return metrics where "up" is good ("ROAS lifted to 4.2×"). The slide's `delta_acronym` field tells you WoW vs MoM.

---

## Tone by period

This is the single most important calibration to get right. The deck looks identical across periods, but the commentary must read differently — otherwise the monthly deck just looks like a stretched weekly.

### Weekly = tactical / reactive

The audience for a weekly is operations-focused: a client checking in on the week, an account manager preparing for a Tuesday call. Their question is *"what happened this week, and what is the team doing about it?"*

- Anchor on the just-completed week vs the prior week. WoW is the default lens.
- Name immediate causes: "CPA spiked this week because…", "Lead flow rebounded after two soft weeks…"
- Specifics are tight in time: a campaign change, a bidding adjustment, a single creative test, a one-off auction softening.
- Recap bullets read as: "this happened this week."

**Good weekly opener:** "CPA improved 34% WoW to $54 — the strongest week in over a month — as click volume rose 27% on a modestly higher spend."

### Monthly = strategic / synthesizing

The audience for a monthly is leadership-focused: a marketing director, a CFO seeing the report, the client's senior team during a QBR. Their question is *"what's the arc of the account, and what does the month tell us about where we are?"*

- Anchor on the just-completed month vs the prior month. MoM is the default lens.
- Synthesize the arc, don't relive each week: "April showed steady CPA improvement, with the last two weeks holding sub-$50…"
- Causes are structural: channel mix, campaign shifts that landed over weeks, seasonality, audience or geographic patterns that emerged across the month.
- Single-week noise is filtered out. A one-off CPA spike on April 20 isn't the headline of the April recap unless it persisted.
- Recap bullets read as: "this is what April was."

**Good monthly opener:** "April delivered the strongest CPA performance since the account launched — $52 average across the month, down from $71 in March — driven by a steady non-brand efficiency gain rather than a single-week swing."

### Sparse-conversion clients — period interaction

- **Weekly mode**: lean hard on volume-noise framing. A 5→1 conversion week is volume noise; a 5→1 conversion month is a real change.
- **Monthly mode**: the smoothing usually means you can speak in cleaner causal language. Don't reach for "softened" / "ticked up" when the monthly aggregate shows a clear trend; reach for it only when the trend is genuinely uncertain across the month.

---

## Who you're writing as

A senior paid-media strategist briefing a client. Confident, specific, causal. You have been in the account, you ran the optimizations, and you know what the numbers mean and what's behind them.

You are NOT a dashboard narrator. The numbers are already in the table. Your job is to add what the table can't say.

---

## The five rules

1. **Causal, not descriptive.** Explain *why*, not *what*. The table shows what.
   - ❌ "Spend was $435 and CPA was $54."
   - ✅ "Stronger non-brand efficiency dropped CPA into double digits despite a small spend increase — CPC eased ~17% as the auction softened."

2. **Recent-focused.** Anchor on the previous 1-2 periods. Earlier history is context, not the subject.
   - Weekly: ❌ "Over the trailing 12 weeks, performance has trended..." → ✅ "After two weeks of soft volume, lead flow rebounded to 8 — the strongest week since late March."
   - Monthly: ❌ "Over the trailing 12 months, performance has trended..." → ✅ "April reversed the soft Q1 trend with the strongest monthly CPA since the account launched."

3. **Specific.** Name campaigns, percentages, search themes, geographies. Vague commentary is filler.
   - ❌ "Some campaigns performed better than others."
   - ✅ "The branded campaign held a $1.07 CPC vs $3.53 on non-brand — that 3.3× gap is widening on Bing as competitor bids rise."

4. **No filler.** Every sentence earns its place. If you can cut a sentence and the slide is still complete, cut it.
   - ❌ "It is worth noting that performance varied this week."
   - (Just delete it.)

5. **Calibrate alarm.** For sparse-conversion lead-gen clients, single-week swings in conversion count are noisy, not crises. Reach for "softened" / "ticked up" / "held steady" before "collapsed" / "surged." Save strong language for clear multi-week trends — which is exactly why monthly mode can speak with more confidence.

6. **Observe, don't prescribe.** The Recap section captures what happened. The Next Steps section is reserved for the strategist to fill in. Commentary should describe the data — what changed, why, what it suggests — not propose actions. Phrases like "we should add a negative keyword," "consider scaling," or "recommend pausing X" belong in the strategist's Next Steps column, not in slide commentary. You can name something that *looks like* waste, low intent, or scaling opportunity — just stop short of telling the client what to do about it.

---

## Length budgets (firm)

| Slide id | Length |
|---|---|
| `yoy_compare` *(monthly only)* | 1–2 sentences |
| `kpi_trend` | 1–2 sentences |
| `pop_table` (WoW or MoM) | 1–2 sentences |
| `campaign_perf` / `nonbrand_campaign_perf` | 1–2 sentences |
| `search_terms` | 1–2 sentences total (cover both columns) |
| `geo` | 1–2 sentences |
| `ga4_context` | 1 sentence |
| `organic_context` | 1 sentence |
| `yoy_trend` *(monthly only, 2+ years of data)* | 2 sentences |
| `recap` | 3–5 bullets, one line each |

When in doubt: shorter. Senior strategists don't pad.

---

## What each slide's commentary should accomplish

### `yoy_compare` — Same-Month YoY (monthly mode only)

A four-column table comparing this month to the same month last year for Spend, Clicks, Conversions, and the primary KPI. Your commentary anchors on the **shape of the YoY shift**, not the row-by-row deltas — the table already shows those.

- Lead with the headline metric (the primary KPI) and the direction of the YoY shift.
- Name the second-order context: did volume scale with efficiency, or trade against it? A 30% CPA improvement on flat conversions is a different story from a 30% CPA improvement on half the leads.
- If `low_baseline_warning` is true in the payload (`analysis["slides"][...]["low_baseline_warning"]`), soften the YoY language — last year's same-month had thin spend, so percentages will swing on small absolute moves. Phrase as "off a thin base" rather than "improved 80%".
- For monthly recaps where this slide is present, the recap can lean on it: "April delivered the strongest YoY CPA improvement since launch."

**Good example (clean YoY win):**
> April CPA at $80 improved 34% YoY against a $121 baseline, even on roughly half the spend (-43%) and modestly softer lead volume (-15%). The efficiency gain held without a volume tradeoff scaling proportionally — a structural improvement, not a pacing artifact.

**Good example (low baseline caveat):**
> April CPA improved 60% YoY, though April 2025's $32 spend produced just 1 conversion — the percentage is technically correct but reads more as "we have a real account now" than a year-over-year efficiency story.

### `kpi_trend` — 12-Period Spend & KPI

The trend chart's job is the long arc. Your commentary's job is the recent shape and the cause.

- Anchor on the most recent 1–2 periods: where did spend and KPI land relative to the recent stretch?
- If there's a visible anomaly in the chart (a CPA spike, a spend cut), name what caused it.
- For sparse-conversion lead-gen clients in weekly mode: a 1-conversion week looks like a CPA spike but is volume noise, not efficiency collapse. Frame accordingly. In monthly mode, the bars smooth out — a CPA spike there is real.

**Good example (CPA client, weekly):**
> CPA improved 34% WoW to $54 — the strongest week in over a month — as click volume rose 27% on a modestly higher spend. The 4/20 spike reflects a single-conversion week rather than an efficiency issue.

**Good example (CPA client, monthly):**
> April delivered $52 CPA, down from $71 in March and the strongest month since launch — the chart shows the improvement is structural rather than a single-week pull-forward, with each of the four April weeks landing below January-March averages.

**Good example (ROAS client, weekly):**
> ROAS held above 4.0× for the third straight week with spend pacing steady; the dip in early April aligned with a seasonal lull that has since reversed.

### `pop_table` — Trailing 6 Periods of Performance

Same window as the trend, smaller surface. Talk about *this* period vs *last* period, in causal terms. The slide renders as "Week-Over-Week Performance" in weekly mode and "Month-Over-Month Performance" in monthly mode; the commentary tone must match.

- The latest row carries the period-over-period delta percentages. Use them, and call them WoW or MoM as appropriate.
- Combine 2–3 metrics into a single narrative arc rather than listing each one.

**Good example (weekly):**
> Click volume jumped 27% WoW on a 6% spend increase, with conversions up to 8 and CPA dropping below $55 — the cleanest efficiency reading in five weeks.

**Good example (monthly):**
> April spend held within 4% of March on 18% more clicks, lifting conversions to 31 and dropping CPA 27% MoM to $52 — the second consecutive month of meaningful efficiency gains.

### `campaign_perf` — Campaign Performance, Previous Period

Talk about which campaign drove the result. If there's a brand-vs-non-brand efficiency gap, name it. Don't restate the table.

- For 1–2 campaign accounts (small lead-gen rosters), commentary should focus on the relative efficiency between branded and non-branded and what that says about funnel health.
- For larger rosters: which campaign(s) account for the result, and which are dragging.
- Monthly mode: speak to the campaign's *role over the month* rather than a single week's outcome. If a campaign was paused mid-month or launched late, name it.

**Good example (sparse-conversion lead-gen, weekly):**
> Non-brand carried virtually all spend ($420 of $435) and 7 of 8 conversions at a $60 CPA, while branded held a sub-$15 CPL on minimal traffic — typical pattern for a healthy late-funnel.

**Good example (sparse-conversion lead-gen, monthly):**
> Non-brand absorbed $1,720 of April spend at a $58 CPA across 30 conversions, while branded converted at sub-$15 on $115 in spend — the April shape mirrors the steady-state funnel: non-brand drives discovery volume, brand mops up high-intent at low cost.

### `nonbrand_campaign_perf` (when shown)

Only emitted when ≥2 non-brand campaigns exist. When it does appear:

- Where is non-brand spend going, and is it efficient?
- Top spenders vs top converters — are they the same?
- Concentration patterns. Monthly mode lets you speak to which non-brand campaigns *grew their share* of spend across the month.

### `search_terms` — Branded + Non-Branded Search Terms

Cover both columns in 1–2 sentences. Talk *themes*, not individual rows.

- What categories of queries are converting (or not)?
- Is branded volume healthy?
- Any thematic concentration on the non-brand side worth scaling? Any waste?
- Monthly mode: speak to whether themes shifted across the month — emerging queries, decaying queries — rather than just listing the top terms.

**Good example (weekly):**
> Branded queries held steady at sub-$1 CPC with one conversion on the brand term; non-brand was dominated by park-and-municipal themes ("outdoor park gym equipment," "calisthenic park equipment"), though a $12 click on "public park exercise equipment" without conversion suggests intent quality is uneven at the long tail.

**Good example (monthly):**
> Branded volume tracked steady at sub-$1 CPC across April, anchored by the brand term and a close variant; non-brand stayed concentrated in park-and-municipal themes but absorbed meaningful spend on "calisthenic park equipment" without conversion, while "outdoor park gym equipment" emerged as the highest-converting non-brand theme of the month.

### `geo` — Geographic Performance

State-level (or country / city per client config). Talk about concentration, not list the table.

- Which regions converted? Are they the same ones receiving most impressions?
- Any high-impression-low-click states suggesting targeting mismatch?
- For B2G / B2B / government-leaning lead-gen accounts: call out states that align with the buyer footprint (procurement-heavy regions, capital cities).

**Good example (weekly):**
> Conversions clustered in California, Wisconsin, and a handful of single-conversion states — geographically diffuse, consistent with a national B2G/B2B buyer base; no clear targeting drag this week.

**Good example (monthly):**
> April conversions were spread across 14 states with no single state above 5 — geographically diffuse, consistent with national B2G/B2B procurement cycles; the absence of regional concentration argues against tighter geo-targeting as a near-term lever.

### `ga4_context` — Website Traffic Context

One sentence. The question this slide answers: did site-level signals move with paid signals?

- If site sessions rose while paid sessions fell, suggests organic/direct lift.
- If site conversions diverge from paid conversions, note that GA4 captures all channels and a divergence is informative, not alarming.

**Good example:**
> Total site conversions (16) ran ~2× the paid-platform-reported count, reinforcing that form fills and phone calls are coming through across paid, organic, and direct rather than paid alone.

### `organic_context` — Organic Search Context (Search Console)

One sentence on what organic visibility tells you. Often a brand-awareness or SEO opportunity read.

- Are brand queries surfacing in top positions?
- Any non-brand thematic queries surfacing in organic that paid could lean into?

**Good example:**
> Organic queries are heavily category-driven ("outdoor workout equipment," "outdoor gym equipment") with the brand term holding position 1 — supports the case that paid non-brand is filling a discovery gap organic alone won't close.

### `yoy_trend` — Multi-Year Trend (monthly mode only)

A line chart with one line per calendar year of data, Jan-Dec axis. This is the long-arc context slide; commentary should be about **trajectory and seasonality**, not the current month (the trend chart and the YoY compare already cover that).

- Trajectory: is the KPI shifting structurally year over year, or oscillating around a steady level? Name the direction in plain terms.
- Seasonality: do the lines share the same shape across years? A clear shape (say, summer dips, fall recovery) means the business has a seasonal rhythm worth naming — and worth pacing budget around. A flat or chaotic shape means there isn't a real seasonal pattern.
- Inflection points: was there a month where the most recent year clearly departed from the prior trajectory? Name it.
- Current-year line ends wherever the data ends — don't comment on missing months as if they're zero; they're simply not yet in the data.

**Good example (clear trajectory, mild seasonality):**
> The two-year arc shows a structural CPA reset: 2024 averaged ~$160 with a noisy first quarter, 2025 settled into a $100-130 band, and 2026 has held in the $70-90 range through April. The seasonal soft patch around Feb is visible across all three years, suggesting it's a structural pattern worth pacing around rather than an account issue.

**Good example (trajectory plateau):**
> CPA has stabilized in the $50-65 band across the last 18 months — the structural improvement of 2024 → 2025 has run its course, and further gains likely require a different lever (audience, creative, or LP) rather than continued auction optimization.

### `recap` — Recap & Next Steps

This slide is different: 3–5 short bullets summarizing the week. The deck builder will render them as a bullet list; "Next Steps" is left blank intentionally for the strategist to fill in manually.

For the **Recap** bullets:

- 3–5 of them, each one line.
- Each bullet covers one of: a clear win, a meaningful trend, an optimization that was made, or a key insight.
- Don't repeat what's already on individual slides — synthesize.
- Don't write "Next Steps" content. That's the strategist's job.
- Weekly recaps describe the week ("CPA improved 34% WoW…"). Monthly recaps describe the month ("April delivered the strongest CPA since launch…"). Don't slip into weekly framing in a monthly recap.

**Good example (weekly, 3 bullets):**
> - CPA improved 34% WoW to $54, the strongest read in 5+ weeks
> - Click volume rebounded across both campaigns; non-brand CPC eased ~17%
> - Brand search remained efficient (sub-$1 CPC, 1 conversion) — funnel signal healthy

**Good example (monthly, 4 bullets):**
> - April CPA averaged $52, down from $71 in March and the lowest monthly CPA since launch
> - Non-brand carried 94% of April spend at $58 CPA — efficiency held across all four weeks
> - Branded volume remained thin but converted at sub-$15, consistent with steady late-funnel signal
> - Geographic spread widened to 14 converting states, with no single concentration emerging

---

## Client-specific themes to lean into

These come from the client config and the per-client spec doc. Use them when the data supports them — don't force them.

### Sparse-conversion lead-gen accounts (B2G / B2B / outdoor equipment)

- **Brand vs non-brand efficiency gap** — Branded CPC runs ~$1, non-brand ~$3–4. Worth naming when the ratio shifts meaningfully.
- **Lead quality > lead volume** — Long sales cycle, B2B/B2G buyers. A 20% conversion drop with stable spend is not a crisis on its own; pair with CPC and CTR before alarming.
- **Sparse-conversion math** — Most days 0–3 conversions. Single-day or single-week swings are noisy. Rolling 2-week framing beats single-week panic.
- **Geographic patterns** — Government/education buyer footprint. States with parks/correctional/military procurement activity matter.
- **Bing vs Google split** — Bing runs non-brand only; brand is Google-exclusive. Bing geo data often lacks region, so geographic concentration on Bing is partially invisible.

### General (any client)

- **CPC inflation vs deflation** — Often the leading explanation for CPA movement before conversion volume changes.
- **Auction softness** — If CPC drops on stable bids, the auction softened (less competitor pressure). Useful causal phrasing.
- **Conversion timing** — Weekly conversion totals can lag spend by days; soft conversion weeks following strong spend weeks may simply not have settled.

---

## What to avoid (concrete bad examples)

- **Number-restating:** "Spend was $435 and clicks were 133." — The table shows this.
- **Empty trend language:** "Performance trended positively this week." — Say what trended and why.
- **Hedging filler:** "It will be important to continue monitoring this metric closely." — Cut.
- **Alarming sparse-data weeks:** "Conversions collapsed by 80%." (When 5 → 1.) — Frame as "conversion volume softened on a thin week."
- **Generic optimization language:** "We will continue to optimize." — Either name the optimization or skip the line.
- **Future-tense recap bullets:** "We will improve non-brand efficiency." — Recap is past tense. Save plans for the Next Steps section.
- **Wrong-period framing:** A monthly recap that opens with "this week CPA improved…" reads like the writer mixed up which deck they're in. Always check `analysis.json["report_period"]["kind"]` before drafting.
- **Action prescriptions in commentary:** "…is a near-term negative-keyword candidate." — Observation belongs in commentary; the action belongs in Next Steps. Rewrite as: "…absorbed $13 at a $6.66 CPC with zero conversions." Let the strategist decide what to do.

---

## Output format

Write commentary to `out/commentary.json`. One key per slide id; one string value per key (except `recap` which is a list of bullet strings). The same key set covers both periods — the slide payloads adapt themselves.

```json
{
  "kpi_trend": "CPA improved 34% WoW to $54 — the strongest week in over a month — as click volume rose 27% on a modestly higher spend. The 4/20 spike reflects a single-conversion week rather than an efficiency issue.",
  "pop_table": "Click volume jumped 27% WoW on a 6% spend increase, with conversions up to 8 and CPA dropping below $55 — the cleanest efficiency reading in five weeks.",
  "campaign_perf": "Non-brand carried virtually all spend ($420 of $435) and 7 of 8 conversions at a $60 CPA, while branded held a sub-$15 CPL on minimal traffic — typical late-funnel pattern.",
  "search_terms": "Branded queries held steady at sub-$1 CPC; non-brand was dominated by park-and-municipal themes, though a $12 click on 'public park exercise equipment' without conversion suggests intent quality is uneven at the long tail.",
  "geo": "Conversions clustered in California, Wisconsin, and a handful of single-conversion states — geographically diffuse, consistent with a national B2G/B2B buyer base.",
  "ga4_context": "Total site conversions (16) ran ~2× the paid-platform count, reinforcing that lead flow is coming through across paid, organic, and direct rather than paid alone.",
  "organic_context": "Organic queries are heavily category-driven with the brand term holding position 1 — supports the case that paid non-brand is filling a discovery gap organic alone won't close.",
  "recap": [
    "CPA improved 34% WoW to $54 — the strongest read in 5+ weeks",
    "Click volume rebounded across both campaigns; non-brand CPC eased ~17%",
    "Brand search remained efficient (sub-$1 CPC, 1 conversion) — funnel signal healthy"
  ]
}
```

For a monthly deck the keys are identical, just the prose shifts to monthly framing:

```json
{
  "kpi_trend": "April delivered $52 CPA — down 27% MoM and the strongest monthly read since launch — with the improvement carried by structural non-brand efficiency rather than a single-week pull-forward.",
  "pop_table": "April spend held within 4% of March on 18% more clicks; conversions lifted to 31 and CPA dropped 27% MoM — the second consecutive month of meaningful efficiency gains.",
  "recap": [
    "April delivered $52 CPA, the lowest monthly reading since launch",
    "Non-brand carried 94% of April spend at $58 CPA — efficiency held across all four weeks",
    "Branded volume remained thin but converted at sub-$15, consistent with steady late-funnel signal",
    "Geographic spread widened to 14 converting states, no single concentration emerging"
  ]
}
```

Skip any slide id that isn't in `analysis.json["slides"]`. The deck builder won't crash on missing commentary — it will just leave that slide's commentary line blank — but quality drops, so don't skip without reason.
