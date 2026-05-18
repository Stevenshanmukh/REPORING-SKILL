# Tests

Integration tests for the skill, designed to catch regressions before a deck reaches a client.

## Running

From the skill root:

```
pytest -q
```

Or run a single file:

```
pytest -q tests/test_integration.py
```

## What's tested

Each test runs the actual CLI scripts end-to-end against the bundled `reference-materials/data-samples/` data, into a per-test temp workdir. The assertions live at the **observable contract** layer (slide count, slide ids, filename suffixes, snapshot folder layout, exit codes) — not on commentary text or chart pixel content, which are reviewed by humans.

The current suite covers:

- Weekly default run produces 9 slides with the expected ids.
- Trailing-6-period table renders 6 rows for an account with enough history.
- Monthly run resolves to April 2026 (most recent FULL month) and trims pop_table to 3 rows.
- Monthly run skips YoY slides with informative reasons when the account is in year 1.
- `--sources google_ads` drops ga4 + organic and produces the `_GoogleAds_v1` filename suffix.
- `--include-slides trend,campaigns` produces exactly 4 slides with the `_Custom_v1` suffix.
- Unknown source name fails cleanly with exit code 2 and an "available sources" hint.
- Stage 3 refuses to build from an analysis where `status != "complete"`.
- Stage 3 auto-versions `_v2` when `_v1` exists; doesn't overwrite.
- Config validation: a typo in `pop_table_columns` fails at config load with a "did you mean" suggestion.

## Adding tests

Tests live in `tests/test_*.py`. The `conftest.py` module exposes:

- `skill_root` — Path to the skill directory.
- `sample_data` — Path to the canonical sample CSVs.
- `workdir` — fresh tmp_path-scoped workdir per test.
- `run_stage1(skill_root, workdir, *args)` — invoke `generate_data.py` as a subprocess.
- `run_stage3(skill_root, workdir, output, *args)` — invoke `build_deck.py`.

Keep new tests at the contract layer (what `analysis.json` should look like, what files should exist) rather than implementation detail.

## Pre-commit suggestion

Add to `.git/hooks/pre-commit`:

```bash
#!/usr/bin/env bash
set -e
cd "$(dirname "$0")/../.."
pytest -q tests/
```

This blocks commits that regress any happy path.
