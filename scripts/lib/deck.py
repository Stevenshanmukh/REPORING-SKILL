"""python-pptx deck assembly helpers.

The build flow is one big sequence: for each slide in `analysis.json`, route by
`type` to a builder that places title / commentary / body, then apply the
common chrome (section label, logo watermark, vertical separator, page number).

Layout coordinates are in inches. Slide is 10.0 x 5.625 (16:9).
"""
from __future__ import annotations
from pathlib import Path
from typing import Any

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE, MSO_CONNECTOR
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.util import Inches, Pt, Emu

from . import brand as bd


# -------- layout constants (inches) --------

SLIDE_W = 10.0
SLIDE_H = 5.625

# Chrome positions (kept close to the reference deck)
LABEL_POS = (0.20, 0.22, 1.80, 0.32)         # top-left "Paid Search Review"
LOGO_POS = (8.85, 0.18, 0.92, 0.58)          # top-right agency logo watermark
SEPARATOR_X = 9.72
SEPARATOR_Y_TOP = 0.92
SEPARATOR_Y_BOT = 5.05
PAGENUM_POS = (9.30, 5.18, 0.50, 0.30)

# Content positions
TITLE_POS = (0.40, 0.52, 8.80, 0.62)
COMMENTARY_POS = (0.40, 1.18, 8.80, 0.78)
BODY_TOP = 2.05           # everything below commentary
BODY_LEFT = 0.45
BODY_W = 9.10
BODY_BOTTOM = 5.10


DEFAULT_SECTION_LABEL = "Paid Media Review"


# -------- top-level build --------

def build_deck(analysis: dict[str, Any], commentary: dict[str, Any],
               workdir: Path, brand: bd.Brand, output: Path,
               section_label: str = DEFAULT_SECTION_LABEL) -> None:
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)
    blank_layout = prs.slide_layouts[6]   # Blank

    # Currency symbol flows out of analysis.client. Threaded into every
    # money-rendering slide builder so a config currency switch shows up
    # everywhere consistently.
    currency_symbol = analysis.get("client", {}).get("currency_symbol", "$")

    # Pre-index data-quality flags by slide id so each builder can render a
    # footnote without re-traversing the full flag list. Keeps the renderer's
    # output stable when more flag types are added.
    quality_footnotes = _build_footnote_map(analysis.get("data_quality") or {})

    total_slides = len(analysis["slides"])
    for idx, slide_def in enumerate(analysis["slides"]):
        slide = prs.slides.add_slide(blank_layout)
        stype = slide_def["type"]

        if stype == "title":
            _build_title_slide(slide, slide_def, analysis, brand, section_label)
            # Title slide has no chrome — that's the reference deck convention.
            continue

        _add_chrome(slide, brand, section_label=section_label,
                    page_num=idx + 1, total=total_slides)

        _add_title(slide, slide_def.get("title", ""), brand)
        _add_commentary(slide, commentary.get(slide_def["id"], ""), brand)

        if stype == "kpi_trend" or stype == "ga4_summary" or stype == "yoy_trend":
            _build_chart_slide(slide, slide_def, workdir, brand)
        elif stype == "pop_table":
            _build_pop_table_slide(slide, slide_def, brand, currency_symbol)
        elif stype == "yoy_compare":
            _build_yoy_compare_slide(slide, slide_def, brand, currency_symbol)
        elif stype == "campaign_table":
            _build_campaign_table_slide(slide, slide_def, brand, currency_symbol)
        elif stype == "search_terms_split":
            _build_search_terms_slide(slide, slide_def, brand, currency_symbol)
        elif stype == "search_terms_flat":
            _build_search_terms_flat_slide(slide, slide_def, brand, currency_symbol)
        elif stype == "geo_table":
            _build_geo_table_slide(slide, slide_def, brand, currency_symbol)
        elif stype == "search_console_table":
            _build_search_console_slide(slide, slide_def, brand)
        elif stype == "recap":
            _build_recap_slide(slide, slide_def, commentary, brand)
        else:
            # Unknown slide type — leave the chrome only so the deck still builds.
            pass

        # Data-quality footnote, if this slide has one. Placed at the bottom of
        # the content area so it doesn't fight the table/chart for vertical space.
        footnote = quality_footnotes.get(slide_def["id"])
        if footnote:
            _add_quality_footnote(slide, footnote, brand)

    prs.save(str(output))


def _build_footnote_map(data_quality: dict[str, Any]) -> dict[str, str]:
    """Reduce the flag list to a slide_id → footnote-text map.

    Only warning/error flags surface as footnotes (info flags stay in the
    JSON for diagnostic use but don't clutter the deck). A slide with
    multiple flags shows them joined; concision matters more than completeness
    for a client-facing footnote.
    """
    out: dict[str, list[str]] = {}
    for flag in (data_quality.get("flags") or []):
        if flag.get("severity") not in ("warning", "error"):
            continue
        for slide_id in (flag.get("slides") or []):
            out.setdefault(slide_id, []).append(flag.get("message") or "")
    return {sid: "  •  ".join(msgs) for sid, msgs in out.items() if msgs}


def _add_quality_footnote(slide, text: str, brand: bd.Brand) -> None:
    """Small italic note pinned just above the page-number band."""
    box = _add_textbox(slide, 0.45, 5.04, 8.60, 0.20, f"⚠ {text}",
                       font_size=8.5, color=brand.muted, italic=True,
                       font_name=brand.font_primary)
    for p in box.text_frame.paragraphs:
        p.space_after = Pt(0)


# -------- chrome --------

def _add_chrome(slide, brand: bd.Brand, *, section_label: str,
                page_num: int, total: int) -> None:
    """Section label, logo watermark, vertical separator, page number."""
    # Section label (small uppercase, gray)
    tx = _add_textbox(slide, *LABEL_POS, section_label,
                      font_size=bd.SIZE_SECTION_LABEL, color=brand.muted,
                      bold=True, font_name=brand.font_primary)
    # Tighten paragraph
    for p in tx.text_frame.paragraphs:
        p.space_after = Pt(0)

    # Logo
    if brand.logo_path and Path(brand.logo_path).exists():
        slide.shapes.add_picture(
            brand.logo_path,
            Inches(LOGO_POS[0]), Inches(LOGO_POS[1]),
            width=Inches(LOGO_POS[2]), height=Inches(LOGO_POS[3]),
        )

    # Vertical separator on the right
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT,
        Inches(SEPARATOR_X), Inches(SEPARATOR_Y_TOP),
        Inches(SEPARATOR_X), Inches(SEPARATOR_Y_BOT),
    )
    line.line.color.rgb = RGBColor(*bd.hex_to_rgb(brand.rule))
    line.line.width = Emu(6350)   # 0.5pt

    # Page number bottom-right
    pn = _add_textbox(slide, *PAGENUM_POS, f"{page_num}",
                     font_size=bd.SIZE_FOOTER, color=brand.muted,
                     font_name=brand.font_primary)
    for p in pn.text_frame.paragraphs:
        p.alignment = PP_ALIGN.RIGHT


# -------- shared builders --------

def _add_title(slide, text: str, brand: bd.Brand) -> None:
    box = _add_textbox(slide, *TITLE_POS, text,
                       font_size=bd.SIZE_SLIDE_TITLE, color=brand.ink,
                       bold=True, font_name=brand.font_primary)
    for p in box.text_frame.paragraphs:
        p.space_after = Pt(0)


def _add_commentary(slide, text: str | list | None, brand: bd.Brand) -> None:
    # Recap and any other non-string commentary entries are placed by their own
    # builder, not in this generic commentary band.
    if not text or not isinstance(text, str):
        return
    box = _add_textbox(slide, *COMMENTARY_POS, text,
                       font_size=bd.SIZE_COMMENTARY, color=brand.ink,
                       font_name=brand.font_primary)
    box.text_frame.word_wrap = True
    for p in box.text_frame.paragraphs:
        p.space_after = Pt(0)


def _add_textbox(slide, x: float, y: float, w: float, h: float, text: str,
                 *, font_size: float, color: str, bold: bool = False,
                 italic: bool = False, font_name: str = "Product Sans"):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = box.text_frame
    tf.margin_left = Inches(0)
    tf.margin_right = Inches(0)
    tf.margin_top = Inches(0)
    tf.margin_bottom = Inches(0)
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = text
    run.font.name = font_name
    run.font.size = Pt(font_size)
    run.font.bold = bold
    run.font.italic = italic
    run.font.color.rgb = RGBColor(*bd.hex_to_rgb(color))
    return box


# -------- slide builders --------

def _build_title_slide(slide, slide_def: dict[str, Any], analysis: dict[str, Any],
                       brand: bd.Brand, section_label: str) -> None:
    """Brand-manual-style cover: diagonal wedge + accent stripe + tilted banner.

    Layout (matches the brand-manual cover the skill was originally built for):
      - Hero photo fills the full slide as the background
      - A dark-navy freeform wedge covers the lower-left, cut diagonally
      - A thin cyan stripe sits on the navy side of the diagonal
      - A cyan banner with the section label (e.g. "PAID SEARCH REVIEW")
        sits over the photo on the upper-right
      - Agency logo + wordmark + client + period range stack in the lower-left
      - The period-ending date sits in the bottom-right corner

    When the hero image isn't available, the navy wedge expands to the full
    slide so the deck still builds cleanly. Drop a hero into
    `templates/title_hero.jpg` to enable the photo layer.
    """
    report_period = analysis["report_period"]
    period_kind = report_period["kind"]
    # Diagonal endpoints (top x, bottom x). The wedge below them is dark navy;
    # the area to the upper-right shows the hero photo.
    diag_top_x = 3.40
    diag_bot_x = 7.20

    # Layer 1 — hero photo (if present), full bleed.
    hero_present = bool(brand.title_hero_path and Path(brand.title_hero_path).exists())
    if hero_present:
        slide.shapes.add_picture(
            brand.title_hero_path,
            Inches(0), Inches(0),
            width=Inches(SLIDE_W), height=Inches(SLIDE_H),
        )

    # Layer 2 — dark-navy wedge. When no hero, the wedge covers the whole slide.
    if hero_present:
        navy_vertices = [
            (Inches(diag_top_x), Inches(0)),
            (Inches(diag_bot_x), Inches(SLIDE_H)),
            (Inches(0), Inches(SLIDE_H)),
            (Inches(0), Inches(0)),
        ]
    else:
        navy_vertices = [
            (Inches(SLIDE_W), Inches(0)),
            (Inches(SLIDE_W), Inches(SLIDE_H)),
            (Inches(0), Inches(SLIDE_H)),
            (Inches(0), Inches(0)),
        ]
    _add_freeform_polygon(slide, navy_vertices, fill_hex=brand.dark_navy)

    # Layer 3 — cyan accent stripe along the diagonal (skip when no hero so
    # there's no stripe floating in the middle of a solid background).
    if hero_present:
        stripe_w = 0.18
        # Slight offset on the navy side of the diagonal so the photo edge stays clean.
        stripe_vertices = [
            (Inches(diag_top_x - stripe_w), Inches(0)),
            (Inches(diag_top_x), Inches(0)),
            (Inches(diag_bot_x), Inches(SLIDE_H)),
            (Inches(diag_bot_x - stripe_w), Inches(SLIDE_H)),
        ]
        _add_freeform_polygon(slide, stripe_vertices, fill_hex=brand.accent)

    # Layer 4 — cyan banner with the section label, horizontal (no tilt).
    # Sits squarely on the photo side, well clear of the diagonal.
    banner_w = 3.60
    banner_h = 0.80
    banner_cx, banner_cy = 7.55, 2.20
    banner_x = banner_cx - banner_w / 2
    banner_y = banner_cy - banner_h / 2
    banner = slide.shapes.add_shape(
        MSO_SHAPE.RECTANGLE,
        Inches(banner_x), Inches(banner_y),
        Inches(banner_w), Inches(banner_h))
    banner.fill.solid()
    banner.fill.fore_color.rgb = RGBColor(*bd.hex_to_rgb(brand.accent))
    banner.line.fill.background()
    banner.shadow.inherit = False
    # Banner text — centered, bold, dark navy for high contrast on cyan
    btf = banner.text_frame
    btf.margin_left = Inches(0.12)
    btf.margin_right = Inches(0.12)
    btf.margin_top = Inches(0.04)
    btf.margin_bottom = Inches(0.04)
    btf.vertical_anchor = MSO_ANCHOR.MIDDLE
    bp = btf.paragraphs[0]
    bp.alignment = PP_ALIGN.CENTER
    brun = bp.add_run()
    fallback_label = "MONTHLY REPORT" if period_kind == "monthly" else "WEEKLY REPORT"
    brun.text = (section_label or fallback_label).upper()
    brun.font.name = brand.font_primary
    brun.font.size = Pt(22)
    brun.font.bold = True
    brun.font.color.rgb = RGBColor(*bd.hex_to_rgb(brand.dark_navy))

    # Lower-left lockup — logo + wordmark + client + week, all sharing a center.
    # The lockup sits centered horizontally within the wedge area, with the hero
    # agency mark as the anchor element. All four pieces share the same center_x so
    # they read as a single, deliberate composition.
    lockup_cx = 2.40
    lockup_w = 3.60        # also the width of every text row, so center alignment is exact

    # Layer 5 — Hero agency logo
    if brand.logo_path and Path(brand.logo_path).exists():
        from PIL import Image as _PILImage
        with _PILImage.open(brand.logo_path) as _li:
            logo_aspect = _li.size[0] / _li.size[1]
        logo_w = 2.80
        logo_h = logo_w / logo_aspect
        logo_x = lockup_cx - logo_w / 2
        logo_y = 1.65
        slide.shapes.add_picture(
            brand.logo_path,
            Inches(logo_x), Inches(logo_y),
            width=Inches(logo_w), height=Inches(logo_h),
        )
        lockup_text_top = logo_y + logo_h + 0.22
    else:
        lockup_text_top = 3.20

    # Layer 6 — "BLUE FOREST DIGITAL" wordmark, centered under the logo.
    wm = _add_textbox(slide, lockup_cx - lockup_w / 2, lockup_text_top,
                      lockup_w, 0.40, brand.wordmark,
                      font_size=16, color=brand.white, bold=True,
                      font_name=brand.font_primary)
    for p in wm.text_frame.paragraphs:
        p.alignment = PP_ALIGN.CENTER
        p.space_after = Pt(0)

    # Layer 7 — Client name (one row down)
    client_y = lockup_text_top + 0.50
    cli = _add_textbox(slide, lockup_cx - lockup_w / 2, client_y,
                       lockup_w, 0.40, analysis["client"]["name"],
                       font_size=13, color=brand.white, bold=True,
                       font_name=brand.font_primary)
    for p in cli.text_frame.paragraphs:
        p.alignment = PP_ALIGN.CENTER
        p.space_after = Pt(0)

    # Layer 8 — Period range (e.g. "May 4 - May 10, 2026" or "April 2026"),
    # just below the client name.
    wk_y = client_y + 0.36
    wk = _add_textbox(slide, lockup_cx - lockup_w / 2, wk_y,
                      lockup_w, 0.36, report_period["label"],
                      font_size=11, color=brand.white,
                      font_name=brand.font_primary)
    for p in wk.text_frame.paragraphs:
        p.alignment = PP_ALIGN.CENTER
        p.space_after = Pt(0)

    # Layer 9 — Period-ending date in the bottom-right corner. For weekly,
    # this is the Sunday of the report week ("May 10, 2026"). For monthly,
    # it's the last day of the month ("April 30, 2026").
    end_iso = report_period["end"]
    from datetime import date as _date
    try:
        d = _date.fromisoformat(end_iso)
        day_fmt = "%#d" if _is_windows_dt() else "%-d"
        date_str = d.strftime(f"%B {day_fmt}, %Y")
    except Exception:
        date_str = end_iso
    color = brand.white if hero_present else brand.muted
    corner = _add_textbox(slide, 7.50, 5.15, 2.30, 0.35,
                          date_str, font_size=10, color=color, bold=True,
                          font_name=brand.font_primary)
    for p in corner.text_frame.paragraphs:
        p.alignment = PP_ALIGN.RIGHT


def _is_windows_dt() -> bool:
    import platform
    return platform.system() == "Windows"


def _add_freeform_polygon(slide, vertices_emu: list[tuple], fill_hex: str):
    """Add a closed polygon shape from a list of (x_emu, y_emu) vertices.

    All vertices are in LOCAL coordinates — which, when we call
    `convert_to_shape(0, 0)`, are the same as slide coordinates. Earlier I
    was subtracting the start point to make them "relative," but
    python-pptx's add_line_segments treats vertices as absolute local
    coords; the subtraction was placing the polygon off-slide.
    """
    start = vertices_emu[0]
    fb = slide.shapes.build_freeform(start[0], start[1], scale=1.0)
    fb.add_line_segments(vertices_emu[1:], close=True)
    shape = fb.convert_to_shape()
    shape.fill.solid()
    shape.fill.fore_color.rgb = RGBColor(*bd.hex_to_rgb(fill_hex))
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _build_chart_slide(slide, slide_def: dict[str, Any], workdir: Path,
                       brand: bd.Brand) -> None:
    chart_rel = slide_def.get("chart")
    if not chart_rel:
        return
    chart_path = workdir / chart_rel
    if not chart_path.exists():
        return
    # Fit the image to the body region, preserving its true aspect (matplotlib's
    # bbox_inches="tight" crops away padding, so the saved aspect isn't whatever
    # we asked for in figsize).
    from PIL import Image
    with Image.open(chart_path) as im:
        aspect = im.size[0] / im.size[1]
    max_w = BODY_W
    max_h = BODY_BOTTOM - BODY_TOP
    chart_w = min(max_w, max_h * aspect)
    chart_h = chart_w / aspect
    chart_x = (SLIDE_W - chart_w) / 2
    chart_y = BODY_TOP + (max_h - chart_h) / 2
    slide.shapes.add_picture(str(chart_path),
                             Inches(chart_x), Inches(chart_y),
                             width=Inches(chart_w), height=Inches(chart_h))


def _build_pop_table_slide(slide, slide_def: dict[str, Any], brand: bd.Brand,
                            currency_symbol: str = "$") -> None:
    """Period-over-period table. Same renderer for weekly (WoW) and monthly (MoM);
    column lineup, headers, alignment, and delta visibility all come from the
    analysis payload — no slide-type-specific knowledge baked in here.
    """
    columns: list[dict[str, Any]] = slide_def["columns"]
    rows = slide_def["rows"]
    primary_kpi_format = slide_def.get("primary_kpi_format", "currency")

    headers = [c["header"] for c in columns]
    aligns = [c.get("align", "right") for c in columns]
    data_rows: list[list[str]] = []
    delta_rows: list[list[tuple[float | None, str] | None]] = []
    for r in rows:
        is_latest = r.get("is_latest")
        deltas = r.get("pop_deltas") or {}
        data_row = [_format_cell(r, col, currency_symbol) for col in columns]
        data_rows.append(data_row)
        if is_latest and deltas:
            delta_rows.append([
                (deltas.get(col["id"]),
                 _direction_for_column(col, primary_kpi_format, deltas.get(col["id"])))
                if col.get("can_show_delta") else None
                for col in columns
            ])
        else:
            delta_rows.append([None] * len(columns))

    _render_table(slide, headers, data_rows, brand,
                  left=0.50, top=BODY_TOP, width=9.00,
                  col_alignments=aligns,
                  deltas=delta_rows)


def _build_yoy_compare_slide(slide, slide_def: dict[str, Any], brand: bd.Brand,
                              currency_symbol: str = "$") -> None:
    """Same-month YoY comparison table — transposed layout (one row per metric).

    Columns: Metric | [prev period label] | [this period label] | YoY %.
    The YoY % column carries the directional color rule shared with the
    pop_table (green/red text, no background fills).
    """
    columns = slide_def["columns"]
    rows = slide_def["rows"]
    headers = [c["header"] for c in columns]
    aligns = [c.get("align", "right") for c in columns]

    data_rows: list[list[str]] = []
    delta_rows: list[list[tuple[float | None, str] | None]] = []
    for r in rows:
        prev_str = _format_metric_value(r["prev_value"], r["format"], currency_symbol)
        this_str = _format_metric_value(r["this_value"], r["format"], currency_symbol)
        # The YoY column gets its value in the data row AND a delta-styled
        # treatment underneath so the color rule fires the same way as
        # pop_table's WoW deltas. We push the percent into the data row and
        # leave the delta tuple in place to drive the colored arrow line.
        yoy = r.get("yoy_delta")
        yoy_str = f"{yoy * 100:+.1f}%" if yoy is not None else "—"
        data_rows.append([r["metric_label"], prev_str, this_str, yoy_str])
        # Only the YoY column carries delta coloring; identifier + values stay neutral.
        delta_rows.append([
            None,
            None,
            None,
            (yoy, _direction(r["metric_id"], yoy)) if yoy is not None else None,
        ])

    _render_table(slide, headers, data_rows, brand,
                  left=1.20, top=BODY_TOP, width=7.60,
                  col_alignments=aligns,
                  deltas=delta_rows)


def _format_metric_value(value: float | None, fmt: str,
                          currency_symbol: str = "$") -> str:
    """Render one YoY-compare cell. Mirrors _format_cell but takes a raw value
    rather than a (row, col) pair, since the YoY table's "rows" are metric
    descriptors rather than period rows.
    """
    if value is None:
        return "—"
    if fmt == "currency":
        return f"{currency_symbol}{value:,.2f}"
    if fmt == "integer":
        try:
            return f"{int(value):,}"
        except (TypeError, ValueError):
            return str(value)
    if fmt == "ratio":
        return f"{value:.2f}x"
    if fmt == "percent":
        return f"{value * 100:.1f}%"
    return str(value)


def _build_campaign_table_slide(slide, slide_def: dict[str, Any], brand: bd.Brand,
                                 currency_symbol: str = "$") -> None:
    """Campaign-style table (main + non-brand) — same column-spec driven approach
    as the pop_table; no deltas (campaign-level WoW would mislead more than help).
    """
    columns: list[dict[str, Any]] = slide_def["columns"]
    rows = slide_def["rows"]
    headers = [c["header"] for c in columns]
    aligns = [c.get("align", "right") for c in columns]
    data_rows = [[_format_cell(r, col, currency_symbol) for col in columns] for r in rows]
    _render_table(slide, headers, data_rows, brand,
                  left=0.45, top=BODY_TOP, width=9.10,
                  col_alignments=aligns)


def _build_search_terms_flat_slide(slide, slide_def: dict[str, Any], brand: bd.Brand,
                                    currency_symbol: str = "$") -> None:
    """Single-column 'Top Search Terms' table for clients without brand/non-brand
    naming conventions. Same row shape as the split renderer; one wider table
    centered on the slide instead of two halves.
    """
    terms = slide_def.get("terms", []) or []
    if not terms:
        return
    headers = ["Search term", "Clicks", "Avg. CPC", "Conv."]
    rows = [[t["term"], f"{t['clicks']:,}", f"{currency_symbol}{t['cpc']:,.2f}",
             f"{t['conversions']:,}"] for t in terms]
    _render_table(slide, headers, rows, brand,
                  left=1.50, top=BODY_TOP, width=7.00,
                  col_alignments=["left", "right", "right", "right"])


def _build_search_terms_slide(slide, slide_def: dict[str, Any], brand: bd.Brand,
                                currency_symbol: str = "$") -> None:
    branded = slide_def.get("branded", [])
    nonbranded = slide_def.get("nonbranded", [])

    # Two side-by-side mini tables. Skip empty side gracefully.
    half_w = 4.40
    gap = 0.20
    left_x = 0.45
    right_x = left_x + half_w + gap
    top = BODY_TOP

    def _terms_to_rows(items):
        return [[t["term"], f"{t['clicks']:,}", f"{currency_symbol}{t['cpc']:,.2f}",
                 f"{t['conversions']:,}"] for t in items]

    if branded:
        _add_subhead(slide, left_x, top - 0.32, half_w, "Branded", brand)
        _render_table(slide, ["Search term", "Clicks", "Avg. CPC", "Conv."],
                      _terms_to_rows(branded), brand,
                      left=left_x, top=top, width=half_w,
                      col_alignments=["left", "right", "right", "right"])
    if nonbranded:
        _add_subhead(slide, right_x, top - 0.32, half_w, "Non-Branded", brand)
        _render_table(slide, ["Search term", "Clicks", "Avg. CPC", "Conv."],
                      _terms_to_rows(nonbranded), brand,
                      left=right_x, top=top, width=half_w,
                      col_alignments=["left", "right", "right", "right"])


def _build_geo_table_slide(slide, slide_def: dict[str, Any], brand: bd.Brand,
                            currency_symbol: str = "$") -> None:
    columns: list[dict[str, Any]] = slide_def["columns"]
    rows = slide_def["rows"]
    headers = [c["header"] for c in columns]
    aligns = [c.get("align", "right") for c in columns]
    data_rows = [[_format_cell(r, col, currency_symbol) for col in columns] for r in rows]
    _render_table(slide, headers, data_rows, brand,
                  left=0.45, top=BODY_TOP, width=9.10,
                  col_alignments=aligns)


def _build_search_console_slide(slide, slide_def: dict[str, Any], brand: bd.Brand) -> None:
    rows = slide_def["rows"]
    headers = slide_def["columns"]
    data_rows = [[
        r["query"],
        f"{r['clicks']:,}",
        f"{r['impressions']:,}",
        f"{r['ctr'] * 100:.1f}%",
        f"{r['position']:.1f}",
    ] for r in rows]
    _render_table(slide, headers, data_rows, brand,
                  left=0.45, top=BODY_TOP, width=9.10,
                  col_alignments=["left", "right", "right", "right", "right"])


def _build_recap_slide(slide, slide_def: dict[str, Any], commentary: dict[str, Any],
                       brand: bd.Brand) -> None:
    """Two columns: Recap bullets (from commentary) + blank Next Steps."""
    recap_bullets = commentary.get("recap", []) or []

    col_w = 4.30
    left_x = 0.50
    right_x = left_x + col_w + 0.30
    subhead_y = 1.55       # comfortably below the title baseline
    content_y = 1.95       # subhead -> content has a clear gap
    h = 3.20

    # Left subhead
    _add_subhead(slide, left_x, subhead_y, col_w, "Recap", brand, font_size=14)
    # Bullets
    box = slide.shapes.add_textbox(Inches(left_x), Inches(content_y),
                                   Inches(col_w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0)
    tf.margin_right = Inches(0)
    tf.margin_top = Inches(0)
    tf.margin_bottom = Inches(0)
    for i, bullet in enumerate(recap_bullets):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.space_after = Pt(6)
        run = p.add_run()
        run.text = f"•  {bullet}"
        run.font.name = brand.font_primary
        run.font.size = Pt(bd.SIZE_TABLE_BODY + 1)
        run.font.color.rgb = RGBColor(*bd.hex_to_rgb(brand.ink))

    # Right subhead
    _add_subhead(slide, right_x, subhead_y, col_w, "Next Steps", brand, font_size=14)
    # Ghost prompt — clearly marks this column as a strategist fill-in,
    # without crowding the slide with placeholder content.
    box = slide.shapes.add_textbox(Inches(right_x), Inches(content_y),
                                   Inches(col_w), Inches(h))
    tf = box.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    run = p.add_run()
    run.text = "Strategist to complete during review"
    run.font.name = brand.font_primary
    run.font.size = Pt(bd.SIZE_TABLE_BODY + 1)
    run.font.italic = True
    run.font.color.rgb = RGBColor(*bd.hex_to_rgb(brand.muted))


def _add_subhead(slide, x: float, y: float, w: float, text: str,
                 brand: bd.Brand, font_size: float = 11) -> None:
    box = _add_textbox(slide, x, y, w, 0.30, text.upper(),
                       font_size=font_size, color=brand.primary,
                       bold=True, font_name=brand.font_primary)
    for p in box.text_frame.paragraphs:
        p.space_after = Pt(0)


# -------- table renderer --------

def _render_table(slide, headers: list[str], rows: list[list[str]],
                  brand: bd.Brand, *, left: float, top: float, width: float,
                  col_alignments: list[str] | None = None,
                  deltas: list[list[tuple[float | None, str] | None]] | None = None) -> None:
    """Render a clean, on-brand table.

    Design: deep-blue header row with white text, white body with subtle row
    tint on alternates, light gray dividers, no heavy borders. Optional
    `deltas` parallel-shape array shows a small +X% line below each cell that
    has a delta; color reflects whether the move was 'good', 'bad', or 'neutral'.
    """
    n_cols = len(headers)
    n_rows = 1 + len(rows)
    col_alignments = col_alignments or ["left"] * n_cols

    # Row height — give extra room to the latest row if deltas are present.
    # Tighter than default to keep 10-row tables comfortably inside the body region.
    header_h = 0.32
    body_h = 0.27
    delta_extra = 0.16 if deltas else 0.0
    height_total = header_h + body_h * len(rows) + delta_extra

    tbl_shape = slide.shapes.add_table(
        n_rows, n_cols,
        Inches(left), Inches(top),
        Inches(width), Inches(height_total))
    tbl = tbl_shape.table

    # Set column widths (first col is widest for labels)
    first_w = width * 0.36 if n_cols >= 5 else width * 0.50
    rest_w = (width - first_w) / (n_cols - 1)
    tbl.columns[0].width = Inches(first_w)
    for ci in range(1, n_cols):
        tbl.columns[ci].width = Inches(rest_w)

    # Header row
    tbl.rows[0].height = Inches(header_h)
    for ci, htext in enumerate(headers):
        cell = tbl.cell(0, ci)
        _format_header_cell(cell, htext, brand, col_alignments[ci])

    # Body rows
    for ri, row in enumerate(rows, start=1):
        is_last = (ri == n_rows - 1) and deltas is not None
        tbl.rows[ri].height = Inches(body_h + (delta_extra if is_last else 0))
        zebra = (ri % 2 == 0)
        for ci, val in enumerate(row):
            cell = tbl.cell(ri, ci)
            delta_info = None
            if deltas:
                delta_info = deltas[ri - 1][ci] if ri - 1 < len(deltas) else None
            _format_body_cell(cell, val, brand, col_alignments[ci], zebra,
                              delta=delta_info)


def _format_header_cell(cell, text: str, brand: bd.Brand, align: str) -> None:
    cell.fill.solid()
    cell.fill.fore_color.rgb = RGBColor(*bd.hex_to_rgb(brand.primary))
    cell.margin_left = Inches(0.08)
    cell.margin_right = Inches(0.08)
    cell.margin_top = Inches(0.04)
    cell.margin_bottom = Inches(0.04)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = _align_enum(align)
    p.space_after = Pt(0)
    if p.runs:
        run = p.runs[0]
        run.text = text
    else:
        run = p.add_run()
        run.text = text
    run.font.name = brand.font_primary
    run.font.size = Pt(bd.SIZE_TABLE_HEADER)
    run.font.bold = True
    run.font.color.rgb = RGBColor(*bd.hex_to_rgb(brand.white))


def _format_body_cell(cell, text: str, brand: bd.Brand, align: str, zebra: bool,
                      delta: tuple[float | None, str] | None = None) -> None:
    cell.fill.solid()
    if zebra:
        # Very faint blue tint for alternating rows
        cell.fill.fore_color.rgb = RGBColor(0xF5, 0xF9, 0xFC)
    else:
        cell.fill.fore_color.rgb = RGBColor(*bd.hex_to_rgb(brand.white))
    cell.margin_left = Inches(0.08)
    cell.margin_right = Inches(0.08)
    cell.margin_top = Inches(0.04)
    cell.margin_bottom = Inches(0.04)
    cell.vertical_anchor = MSO_ANCHOR.MIDDLE

    tf = cell.text_frame
    tf.word_wrap = True
    p = tf.paragraphs[0]
    p.alignment = _align_enum(align)
    p.space_after = Pt(0)
    if p.runs:
        run = p.runs[0]
        run.text = text
    else:
        run = p.add_run()
        run.text = text
    run.font.name = brand.font_primary
    run.font.size = Pt(bd.SIZE_TABLE_BODY)
    run.font.color.rgb = RGBColor(*bd.hex_to_rgb(brand.ink))

    # Optional small delta line below the main value
    if delta is not None and delta[0] is not None:
        d_val, judgment = delta
        arrow = "▲" if d_val > 0 else ("▼" if d_val < 0 else "—")
        pct = f"{d_val * 100:+.1f}%"
        color = {
            "good": brand.positive,
            "bad": brand.negative,
            "neutral": brand.muted,
        }.get(judgment, brand.muted)
        p2 = tf.add_paragraph()
        p2.alignment = _align_enum(align)
        p2.space_before = Pt(1)
        run2 = p2.add_run()
        run2.text = f"{arrow} {pct}"
        run2.font.name = brand.font_primary
        run2.font.size = Pt(bd.SIZE_TABLE_BODY - 1.5)
        run2.font.bold = True
        run2.font.color.rgb = RGBColor(*bd.hex_to_rgb(color))


def _align_enum(name: str):
    return {
        "left": PP_ALIGN.LEFT,
        "right": PP_ALIGN.RIGHT,
        "center": PP_ALIGN.CENTER,
    }.get(name, PP_ALIGN.LEFT)


def _direction(metric: str, delta: float | None) -> str:
    """Decide whether a period-over-period move is good, bad, or neutral
    for a given metric. Works the same for WoW and MoM.
    """
    if delta is None or delta == 0:
        return "neutral"
    rising_is_good = {"clicks": True, "conversions": True, "roas": True, "roi": True,
                       "ctr": True, "impressions": True, "leads": True,
                       "transactions": True, "revenue": True}
    falling_is_good = {"cpa": True, "cpl": True, "cpc": True, "cpm": True}
    if metric in rising_is_good:
        return "good" if delta > 0 else "bad"
    if metric in falling_is_good:
        return "good" if delta < 0 else "bad"
    return "neutral"


def _direction_for_column(col: dict[str, Any], kpi_format: str,
                          delta: float | None) -> str:
    """Color a delta based on the column's identity. The "kpi" field-column
    inherits direction from its actual KPI (CPA falls = good, ROAS rises = good).
    """
    col_id = col["id"]
    # The KPI column resolves at analyze-time to the actual KPI id (cpa/cpl/cpm/roas/roi),
    # so just dispatching on col_id works for it too.
    return _direction(col_id, delta)


def _format_cell(row: dict[str, Any], col: dict[str, Any],
                  currency_symbol: str = "$") -> str:
    """Render one cell's value per the column spec's format token.

    The slide payload's column dicts come from analyze.py — each carries a
    `field` (row dict key) and `format` token. Keeping the format strings in
    one place here means new column types only need to add a new branch.

    `currency_symbol` defaults to "$" so callers that haven't been threaded
    the client currency yet still produce a deck. The real symbol flows in
    from analysis["client"]["currency_symbol"].
    """
    raw = row.get(col["field"])
    if raw is None:
        return "—"
    fmt = col.get("format", "text")
    if fmt == "currency":
        return f"{currency_symbol}{raw:,.2f}"
    if fmt == "integer":
        try:
            return f"{int(raw):,}"
        except (TypeError, ValueError):
            return str(raw)
    if fmt == "ratio":
        return f"{raw:.2f}x"
    if fmt == "percent":
        # ROI and ROAS are stored as fractions/multipliers; the column's format
        # tells us which display style to use. percent expects a fraction (0.27 → 27%).
        return f"{raw * 100:.1f}%"
    # "text" or any unrecognized token — render as-is, stringified.
    return str(raw)
