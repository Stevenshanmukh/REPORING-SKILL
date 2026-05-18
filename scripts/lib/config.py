"""Load per-client YAML configs and resolve defaults.

A config is a flat dict; this module just hands it back with a couple of derived
fields filled in (paths, brand, etc.). No magical mutation — call sites stay
explicit about which keys they read.

KPI validation goes through `kpi.KPI_REGISTRY` so a typo in primary_kpi fails
at Stage 1 with a clear list of valid options, rather than silently producing
a deck against the default KPI.

Other config-time validations (column ids, slide ids in force_skip/include)
also run here so typos surface at config load with a "did you mean ...?"
suggestion rather than failing deep in a builder.
"""
from __future__ import annotations
import difflib
from pathlib import Path
from typing import Any
import yaml

from .brand import Brand
from .columns import COLUMN_REGISTRY
from .kpi import KPI_REGISTRY
from .slide_registry import SLIDE_REGISTRY, SLIDE_ALIASES


REPO_ROOT = Path(__file__).resolve().parents[2]
CLIENT_CONFIG_DIR = REPO_ROOT / "client-configs"
DEFAULT_LOGO_PATH = REPO_ROOT / "templates" / "logo.png"
DEFAULT_HERO_PATH = REPO_ROOT / "templates" / "title_hero.jpg"


# Bump this when the config schema changes in a way that older configs need
# to be migrated to (added required field, renamed field, removed field).
# `_migrate_to_current` handles the in-memory upgrade so existing client
# YAMLs keep working across skill releases. Today this is just establishing
# the pattern — there's nothing to migrate yet.
CURRENT_SCHEMA_VERSION = 1


# Required across all clients. Notably absent:
#   * `brand_marker` / `nonbrand_marker` — only meaningful for clients that
#     split campaigns by brand vs non-brand naming conventions (paid search
#     funnel pattern). Ecommerce / awareness / programmatic clients won't
#     have these; the slide builders gracefully skip the brand/non-brand
#     split when the markers are absent.
#   * The legacy `has_ga4` / `has_search_console` flags — those are now
#     optional documentation; slide inclusion is driven by whether the
#     underlying data table is present and non-empty. Use `force_skip:`
#     to suppress a slide when data exists but you don't want it.
REQUIRED_KEYS = (
    "client_name",
    "client_short_name",
    "country",
    "geo_granularity",
)


def load_client_config(client_short_name: str) -> dict[str, Any]:
    """Load a client config by its short name (e.g. 'acme')."""
    path = CLIENT_CONFIG_DIR / f"{client_short_name}.yaml"
    if not path.exists():
        raise FileNotFoundError(
            f"No config found for client {client_short_name!r}. "
            f"Expected at: {path}"
        )
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}

    # Apply any pending schema migrations BEFORE required-key validation —
    # an older config might be missing keys that a migration would fill in.
    cfg = _migrate_to_current(cfg, path.name)

    missing = [k for k in REQUIRED_KEYS if not cfg.get(k)]
    if missing:
        raise ValueError(
            f"Client config {path.name} is missing required keys: {missing}"
        )

    # KPI: optional in config now. If absent, analyze.resolve_kpi infers from
    # the loaded data (presence of conversion_value → ROAS) or defaults to CPA.
    # We still validate the key if provided so a typo fails fast.
    if cfg.get("primary_kpi"):
        kpi_key = str(cfg["primary_kpi"]).strip().upper()
        cfg["primary_kpi"] = kpi_key
        if kpi_key not in KPI_REGISTRY:
            options = ", ".join(sorted(KPI_REGISTRY))
            raise ValueError(
                f"{path.name}: primary_kpi={kpi_key!r} is not a known KPI. "
                f"Valid options: {options}."
            )

    # Reporting cadence — config default; CLI --period overrides at runtime.
    cfg.setdefault("report_period", "weekly")
    cfg["report_period"] = str(cfg["report_period"]).lower()
    if cfg["report_period"] not in ("weekly", "monthly"):
        raise ValueError(
            f"report_period must be 'weekly' or 'monthly', got {cfg['report_period']!r}"
        )

    cfg.setdefault("conversion_label", "Conversions")
    cfg.setdefault("sheet_tabs", {})
    cfg.setdefault("brand_overrides", {})
    # Timezone is informational under the current data shape: sources.py
    # coerces every `date` column to a day-granularity `datetime.date`, so
    # Mon-Sun and calendar-month bucketing are already TZ-stable. The field
    # is preserved for forward compatibility (e.g. a future sub-day data
    # source would need it) and for human reference when reading the audit
    # snapshot. Default to UTC when omitted rather than the host clock.
    cfg.setdefault("timezone", "UTC")

    # Currency: ISO 4217 code. Defaults to USD when omitted. Validated against
    # the SYMBOLS map in currency.py — unknown codes don't fail here, they
    # just render with a code-prefix fallback at display time. We uppercase
    # so case in the YAML doesn't matter.
    cfg.setdefault("currency", "USD")
    cfg["currency"] = str(cfg["currency"]).strip().upper()

    # Slide-level overrides — empty lists by default. force_skip suppresses a
    # slide even if data is present; force_include runs a builder even if its
    # required table is missing/empty (the builder decides whether to return
    # None). Both take the slide_id strings from slide_registry.py.
    # Normalize brand/nonbrand markers to a list of substrings. A client may
    # write a single string (`brand_marker: "_BS_"`) for the simple case, or
    # a list (`brand_marker: ["_BS_", "brand_"]`) when naming conventions
    # differ across platforms. Internally we always work with a list so the
    # substring-match call sites stay uniform.
    for marker_key in ("brand_marker", "nonbrand_marker"):
        raw = cfg.get(marker_key)
        if raw is None or raw == "":
            cfg[marker_key] = []
        elif isinstance(raw, str):
            cfg[marker_key] = [raw]
        elif isinstance(raw, list):
            cfg[marker_key] = [str(x) for x in raw if str(x).strip()]
        else:
            raise ValueError(
                f"{path.name}: {marker_key} must be a string or list of strings, "
                f"got {type(raw).__name__}."
            )

    cfg.setdefault("force_skip", [])
    cfg.setdefault("force_include", [])
    if not isinstance(cfg["force_skip"], list):
        raise ValueError(f"{path.name}: force_skip must be a list of slide ids.")
    if not isinstance(cfg["force_include"], list):
        raise ValueError(f"{path.name}: force_include must be a list of slide ids.")

    # Column overrides — optional. Default lists live in analyze.py. Validate
    # here at config-load time (with "did you mean" suggestions) so typos
    # surface immediately rather than after Stage 1 has aggregated data.
    for opt in ("pop_table_columns", "campaign_columns", "geo_columns",
                "yoy_compare_metrics"):
        if opt not in cfg:
            continue
        if not isinstance(cfg[opt], list):
            raise ValueError(f"{path.name}: {opt} must be a list of column ids.")
        _validate_column_ids(cfg[opt], opt, path.name)

    # Slide override lists: validate against the registry + alias map so a
    # strategist typing `force_skip: [organic_contxt]` finds out at load time.
    for opt in ("force_skip", "force_include"):
        if cfg.get(opt):
            _validate_slide_ids(cfg[opt], opt, path.name)

    return cfg


def _validate_column_ids(ids: list, key: str, filename: str) -> None:
    """Each id must be a known column or the special "kpi" token. Suggests
    the closest match on typo so the strategist can self-correct.
    """
    known = set(COLUMN_REGISTRY) | {"kpi"}
    for col_id in ids:
        if col_id in known:
            continue
        hint = difflib.get_close_matches(str(col_id), known, n=1)
        suggestion = f" Did you mean {hint[0]!r}?" if hint else ""
        raise ValueError(
            f"{filename}: {key} contains unknown column id {col_id!r}.{suggestion} "
            f"Valid options: {sorted(known)}."
        )


def _validate_slide_ids(ids: list, key: str, filename: str) -> None:
    """Each id must be a known slide id (from SLIDE_REGISTRY) or alias.
    Aliases are accepted because force_skip/force_include speak the same
    vocabulary as --include-slides / --exclude-slides.
    """
    canonical = {spec.slide_id for spec in SLIDE_REGISTRY}
    accepted = canonical | set(SLIDE_ALIASES)
    for slide_id in ids:
        if slide_id in accepted:
            continue
        hint = difflib.get_close_matches(str(slide_id), accepted, n=1)
        suggestion = f" Did you mean {hint[0]!r}?" if hint else ""
        raise ValueError(
            f"{filename}: {key} contains unknown slide id {slide_id!r}.{suggestion} "
            f"Valid slide ids: {sorted(canonical)}."
        )


def resolve_brand(cfg: dict[str, Any]) -> Brand:
    """Resolve the Brand object from client config + BFD defaults.

    Brand asset paths in `brand_overrides` are resolved relative to the skill
    repo root (REPO_ROOT) so a config written on one machine works on
    another. Absolute paths are rejected with a clear message; they break
    portability the moment another strategist runs the same client config on
    a different machine.

    A configured logo path that resolves to a non-existent file is also a
    hard error here — silently rendering a deck without the client's logo
    is worse than failing loud at Stage 1.
    """
    overrides = dict(cfg.get("brand_overrides") or {})
    overrides = _resolve_brand_asset_paths(overrides)
    return Brand.from_overrides(
        overrides,
        default_logo_path=str(DEFAULT_LOGO_PATH),
        default_hero_path=str(DEFAULT_HERO_PATH),
    )


def _resolve_brand_asset_paths(overrides: dict[str, Any]) -> dict[str, Any]:
    """Normalize any path-like brand_overrides keys to repo-relative absolute
    paths, and validate the file exists. Mutates a copy of the dict; the
    caller's dict is unchanged.
    """
    for key in ("logo_path", "title_hero_path"):
        raw = overrides.get(key)
        if not raw:
            continue
        p = Path(raw)
        if p.is_absolute():
            raise ValueError(
                f"brand_overrides.{key}={raw!r} is absolute. Brand asset paths "
                "must be relative to the skill repo root so the config works "
                "across machines. See references/brand-onboarding.md for the "
                "expected layout (templates/clients/<short_name>_logo.png)."
            )
        resolved = (REPO_ROOT / p).resolve()
        if not resolved.exists():
            raise FileNotFoundError(
                f"brand_overrides.{key}={raw!r} resolved to {resolved} which "
                "does not exist. Add the asset under templates/ or fix the path."
            )
        overrides[key] = str(resolved)
    return overrides


def _migrate_to_current(cfg: dict[str, Any], filename: str) -> dict[str, Any]:
    """Upgrade an older client config in-memory to the current schema.

    Reads `schema_version` (default 1 if absent), applies each per-version
    migration in order, and returns the upgraded dict. Prints a warning when
    a migration runs so the strategist knows to update the YAML on disk for
    next time.

    Today there's nothing to migrate — this establishes the pattern so a
    future schema change can ship without breaking existing client configs.
    Each future migration is a small block here:

        if version < 2:
            cfg.setdefault("new_required_field", "sensible_default")
            print(f"[config] {filename}: migrated schema 1 -> 2 (added new_required_field)")
            version = 2
    """
    version = int(cfg.get("schema_version", 1))
    if version > CURRENT_SCHEMA_VERSION:
        print(f"[config] WARNING: {filename} declares schema_version={version} "
              f"but this skill knows up to {CURRENT_SCHEMA_VERSION}. "
              "Upgrade the skill or downgrade the config.")
        # Don't refuse — proceed and hope for the best; the strategist saw the warning.
    # Future migrations would go here, each gated on `if version < N`.
    cfg["schema_version"] = CURRENT_SCHEMA_VERSION
    return cfg
