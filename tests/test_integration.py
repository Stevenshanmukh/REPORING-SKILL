"""End-to-end happy-path tests for the forest-digital-reporting skill.

Each test runs the actual CLI scripts (Stage 1 / Stage 3) against the bundled
sample data, into a per-test workdir. We assert on observable contract: slide
count, slide ids, filename suffixes, snapshot folder layout, refusal paths.
We do NOT assert on commentary text or chart pixel content — those are
strategist-judgment outputs reviewed by humans.
"""
from __future__ import annotations
import json
from pathlib import Path

import pytest

from conftest import run_stage1, run_stage3


# -------- Stage 1 happy paths --------

def test_weekly_default_run(skill_root, workdir):
    """Default weekly run against the bundled Acme example produces a
    9-slide analysis with the canonical _v1 filename suggestion and a
    complete snapshot folder.
    """
    result = run_stage1(skill_root, workdir)
    assert result.returncode == 0, f"Stage 1 failed:\n{result.stderr}"

    analysis = json.loads((workdir / "analysis.json").read_text(encoding="utf-8"))
    assert analysis["status"] == "complete"
    assert analysis["report_period"]["kind"] == "weekly"
    assert analysis["report_period"]["label"] == "May 4 - May 10, 2026"
    slide_ids = [s["id"] for s in analysis["slides"]]
    assert slide_ids == ["title", "kpi_trend", "pop_table", "campaign_perf",
                         "search_terms", "geo", "ga4_context", "organic_context", "recap"]

    # Filename suggestion carries _v1 by default
    assert "Acme_Weekly_2026-05-04_v1.pptx" in result.stdout

    # Audit snapshot exists with all 6 CSVs + analysis.json
    snap = workdir / "snapshots" / "acme_2026-05-04"
    assert snap.is_dir(), f"Snapshot folder missing under {workdir}"
    assert (snap / "analysis.json").exists()
    csvs = list((snap / "csvs").glob("*.csv"))
    assert len(csvs) == 6, f"Expected 6 CSVs in snapshot, got {len(csvs)}"


def test_weekly_pop_table_six_rows(skill_root, workdir):
    """The trailing-6-period table renders all six rows for an account with
    enough history (the Acme example covers 14 weeks). Catches a regression
    where the trim helper might over-prune.
    """
    result = run_stage1(skill_root, workdir)
    assert result.returncode == 0
    analysis = json.loads((workdir / "analysis.json").read_text(encoding="utf-8"))
    pop = next(s for s in analysis["slides"] if s["id"] == "pop_table")
    assert len(pop["rows"]) == 6


def test_monthly_resolves_april(skill_root, workdir):
    """Monthly run picks April 2026 (most recent FULL month before May,
    which the data ends mid-way through). pop_table trims to 3 rows.
    """
    result = run_stage1(skill_root, workdir, "--period", "monthly")
    assert result.returncode == 0
    analysis = json.loads((workdir / "analysis.json").read_text(encoding="utf-8"))
    assert analysis["report_period"]["kind"] == "monthly"
    assert analysis["report_period"]["label"] == "April 2026"
    pop = next(s for s in analysis["slides"] if s["id"] == "pop_table")
    assert len(pop["rows"]) == 3   # Feb, Mar, Apr


def test_monthly_skips_yoy_for_young_account(skill_root, workdir):
    """The Acme example has only 2026 data — both YoY slides must be in
    skipped_slides with informative reasons, not silently absent.
    """
    result = run_stage1(skill_root, workdir, "--period", "monthly")
    assert result.returncode == 0
    analysis = json.loads((workdir / "analysis.json").read_text(encoding="utf-8"))
    skipped_ids = {s["slide_id"] for s in analysis["skipped_slides"]}
    assert "yoy_compare" in skipped_ids
    assert "yoy_trend" in skipped_ids
    for s in analysis["skipped_slides"]:
        assert s.get("reason"), f"skipped slide {s['slide_id']} missing reason"


# -------- Filter paths --------

def test_source_filter_google_ads(skill_root, workdir):
    """--sources google_ads drops the Bing rows AND clears the ga4 + search_console
    tables (those are virtual sources not in the requested set).
    """
    result = run_stage1(skill_root, workdir, "--sources", "google_ads")
    assert result.returncode == 0
    analysis = json.loads((workdir / "analysis.json").read_text(encoding="utf-8"))
    slide_ids = {s["id"] for s in analysis["slides"]}
    assert "ga4_context" not in slide_ids
    assert "organic_context" not in slide_ids
    # Filename gets the _GoogleAds suffix BEFORE _v1
    assert "Acme_Weekly_2026-05-04_GoogleAds_v1.pptx" in result.stdout


def test_include_slides_filter(skill_root, workdir):
    """--include-slides trend,campaigns produces exactly title + kpi_trend +
    campaign_perf + recap.
    """
    result = run_stage1(skill_root, workdir, "--include-slides", "trend,campaigns")
    assert result.returncode == 0
    analysis = json.loads((workdir / "analysis.json").read_text(encoding="utf-8"))
    slide_ids = [s["id"] for s in analysis["slides"]]
    assert slide_ids == ["title", "kpi_trend", "campaign_perf", "recap"]
    # _Custom suffix when slide filter is active
    assert "_Custom_v1.pptx" in result.stdout


def test_unknown_source_refused(skill_root, workdir):
    """Asking for a source the client doesn't run fails cleanly with the
    available-sources list, not a stack trace.
    """
    result = run_stage1(skill_root, workdir, "--sources", "meta")
    assert result.returncode == 2
    assert "Available sources for this client" in result.stdout
    assert "meta" in result.stdout


# -------- Stage 3 atomic-write defense --------

def test_stage3_refuses_incomplete_analysis(skill_root, workdir):
    """If analysis.json was partially written (status != complete), Stage 3
    must refuse rather than build a broken deck.
    """
    # First produce a valid analysis...
    r1 = run_stage1(skill_root, workdir)
    assert r1.returncode == 0
    # ...then corrupt the status field to simulate a partial write.
    analysis_path = workdir / "analysis.json"
    a = json.loads(analysis_path.read_text(encoding="utf-8"))
    a["status"] = "in_progress"
    analysis_path.write_text(json.dumps(a), encoding="utf-8")

    out = workdir / "test.pptx"
    r2 = run_stage3(skill_root, workdir, out)
    assert r2.returncode == 2
    assert "not marked complete" in r2.stdout


# -------- Stage 3 versioning --------

def test_stage3_versions_existing_deck(skill_root, workdir):
    """Stage 3 auto-suffixes _v2 when _v1 already exists, leaving the prior
    file untouched.
    """
    r1 = run_stage1(skill_root, workdir)
    assert r1.returncode == 0
    target = workdir / "Acme_Weekly_2026-05-04_v1.pptx"

    # Write commentary stub so build doesn't warn
    (workdir / "commentary.json").write_text(json.dumps({"recap": ["a"]}), encoding="utf-8")

    r2 = run_stage3(skill_root, workdir, target)
    assert r2.returncode == 0
    assert target.exists()

    # Second run should NOT overwrite, should produce _v2.
    r3 = run_stage3(skill_root, workdir, target)
    assert r3.returncode == 0
    assert target.exists(), "v1 deck was overwritten"
    v2 = workdir / "Acme_Weekly_2026-05-04_v2.pptx"
    assert v2.exists(), f"Expected {v2.name} to be auto-versioned"


# -------- Config validation --------

def test_config_validation_bad_column_id(skill_root, tmp_path):
    """Typo in pop_table_columns should fail at config load with a 'did you
    mean' hint, not deep inside a builder.
    """
    # Write a broken client config into a sibling client-configs entry.
    bad_cfg = (skill_root / "client-configs" / "_test_bad_column.yaml")
    bad_cfg.write_text(
        "schema_version: 1\n"
        "client_name: 'Test Client'\n"
        "client_short_name: '_test_bad_column'\n"
        "country: 'United States'\n"
        "geo_granularity: 'region'\n"
        "pop_table_columns: ['period', 'spedn', 'kpi']\n",   # 'spedn' is the typo
        encoding="utf-8",
    )
    try:
        import os
        import subprocess
        import sys

        workdir = tmp_path / "wd"
        workdir.mkdir()
        env = {**os.environ, "MPLBACKEND": "Agg"}
        r = subprocess.run(
            [sys.executable, str(skill_root / "scripts" / "generate_data.py"),
             "--client", "_test_bad_column",
             "--source", str(skill_root / "reference-materials" / "data-samples"),
             "--workdir", str(workdir)],
            capture_output=True, text=True, cwd=str(skill_root), env=env,
        )
        assert r.returncode == 2
        # The typo should be named in the error and the closest match suggested.
        combined = r.stdout + r.stderr
        assert "spedn" in combined
        assert "spend" in combined
    finally:
        bad_cfg.unlink(missing_ok=True)
