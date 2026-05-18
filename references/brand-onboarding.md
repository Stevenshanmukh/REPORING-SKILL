# Brand asset onboarding

When a client needs custom branding (logo, title-hero photo, custom colors, custom wordmark), set the relevant fields in `brand_overrides` of the client's YAML config and check the asset files into the repo.

## Where to put client assets

```
forest-digital-reporting/
└── templates/
    ├── logo.png                          # BFD default logo
    ├── title_hero.jpg                    # BFD default hero photo
    └── clients/
        ├── acme_logo.png                 # Acme's custom logo
        ├── acme_hero.jpg                 # Acme's title hero (optional)
        └── ...
```

The skill resolves all asset paths in `brand_overrides` **relative to the skill repo root** (the `forest-digital-reporting/` directory). Absolute paths are rejected at config load with a clear error — they break the moment another strategist runs the same client on a different machine.

## Config

In `client-configs/<short_name>.yaml`:

```yaml
brand_overrides:
  primary_color: "#003366"
  accent_color: "#FF9900"
  logo_path: "templates/clients/acme_logo.png"
  title_hero_path: "templates/clients/acme_hero.jpg"
  font_primary: "Acme Sans"
  wordmark: "ACME INDUSTRIES"
```

Every field is optional. Anything you don't override falls back to the BFD default.

## Asset requirements

| Asset | Format | Size | Notes |
|---|---|---|---|
| `logo_path` | PNG (transparent background recommended) | 600–1200px wide | Rendered at ~0.92" wide top-right on content slides and ~2.8" wide on the title slide. Aspect ratio preserved. |
| `title_hero_path` | JPG (high quality) | 1920×1080 or larger | Full-bleed background of the title slide. The dark-navy wedge overlays the left third; the right portion should be the photo's focal point. |

## Failure modes

- **Absolute path** in config → Stage 1 refuses with an error pointing here.
- **Path resolves to a missing file** → Stage 1 refuses with the resolved absolute path so the strategist can fix the typo.
- **Asset present but malformed** (corrupt PNG, wrong format) → matplotlib / python-pptx errors at deck-build time. Verify the file opens in a normal image viewer before checking it in.

## Verifying a new client's branding

After dropping the assets and editing the config:

```
python scripts/generate_data.py --client <short_name> --source <data> --workdir out/<short_name>
python scripts/build_deck.py --client <short_name> --workdir out/<short_name> \
    --output out/<short_name>/<Client>_Weekly_<date>_v1.pptx
```

Open the deck and confirm:

1. The top-right watermark on every content slide is the client logo.
2. The title slide's lower-left lockup shows the client logo + custom wordmark.
3. The title slide's photo background (if `title_hero_path` was set) is the client's hero.
4. Bar/line chart colors match `primary_color` / `accent_color`.

If anything looks wrong, the issue is almost always the asset itself (resolution, aspect ratio, transparency) rather than the config — open the file from the resolved path and inspect.
