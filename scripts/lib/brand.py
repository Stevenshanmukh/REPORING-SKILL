"""Default brand tokens (palette, fonts, geometry, wordmark).

The ones shipped here are placeholder values from Blue Forest Digital — the
agency the skill was originally built for. To make this *your* agency's
default look, edit the constants below: PRIMARY/ACCENT/DARK_NAVY hex codes,
FONT_PRIMARY / FONT_STACK, and the `wordmark` default on the Brand dataclass.

Per-client overrides come from the client config's `brand_overrides` map;
anything not overridden falls back to these defaults. Keeping defaults in one
place makes the agency-default the easy path and per-client customization an
explicit choice. See references/brand-onboarding.md for the per-client
white-label workflow.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional


# Hex color strings — keep as strings so they're easy to read in JSON dumps and
# easy to convert per-tool (matplotlib wants "#1F75BA", python-pptx wants RGB ints).
PRIMARY = "#1F75BA"       # Deep blue — headers, primary chart elements
ACCENT = "#63D0F8"        # Light blue — secondary chart series, highlights
DARK_NAVY = "#0E1B2D"     # Near-black navy — title-slide wedge background
INK = "#1A1A1A"           # Near-black for body text
MUTED = "#6B7280"         # Gray for axis labels, supporting text
RULE = "#E5E7EB"          # Light gray for table dividers and chart gridlines
POSITIVE = "#16A34A"      # Green — used ONLY for positive WoW deltas
NEGATIVE = "#DC2626"      # Red — used ONLY for negative WoW deltas
WHITE = "#FFFFFF"

# Font stack. Product Sans is the brand font but rarely installed; matplotlib
# and python-pptx both fall through to the first available name.
FONT_STACK = ["Product Sans", "Google Sans", "Inter", "Roboto", "Arial"]
FONT_PRIMARY = "Product Sans"   # python-pptx writes this name; PowerPoint substitutes if absent

# Type sizes in points
SIZE_SLIDE_TITLE = 22
SIZE_SECTION_LABEL = 9          # The small "Paid Search Review" top-left label
SIZE_COMMENTARY = 11
SIZE_TABLE_HEADER = 10
SIZE_TABLE_BODY = 9.5
SIZE_FOOTER = 8

# Slide geometry (inches) — matches the reference deck (16:9 at 10in wide)
SLIDE_WIDTH_IN = 10.0
SLIDE_HEIGHT_IN = 5.625


@dataclass
class Brand:
    """Resolved brand for a particular deck. Defaults to BFD; overridable per-client."""
    primary: str = PRIMARY
    accent: str = ACCENT
    dark_navy: str = DARK_NAVY
    ink: str = INK
    muted: str = MUTED
    rule: str = RULE
    positive: str = POSITIVE
    negative: str = NEGATIVE
    white: str = WHITE
    font_primary: str = FONT_PRIMARY
    font_stack: list = field(default_factory=lambda: list(FONT_STACK))
    logo_path: Optional[str] = None   # filled in by caller; defaults to templates/logo.png
    title_hero_path: Optional[str] = None   # optional; fallback is solid dark_navy
    wordmark: str = "BLUE FOREST DIGITAL"

    @classmethod
    def from_overrides(cls, overrides: dict, default_logo_path: str,
                       default_hero_path: str | None = None) -> "Brand":
        b = cls(logo_path=default_logo_path, title_hero_path=default_hero_path)
        if not overrides:
            return b
        if "primary_color" in overrides:
            b.primary = overrides["primary_color"]
        if "accent_color" in overrides:
            b.accent = overrides["accent_color"]
        if "logo_path" in overrides:
            b.logo_path = overrides["logo_path"]
        if "title_hero_path" in overrides:
            b.title_hero_path = overrides["title_hero_path"]
        if "font_primary" in overrides:
            b.font_primary = overrides["font_primary"]
        if "wordmark" in overrides:
            b.wordmark = overrides["wordmark"]
        return b


def hex_to_rgb(hex_str: str) -> tuple[int, int, int]:
    """Convert '#RRGGBB' to a (R, G, B) tuple for python-pptx RGBColor."""
    s = hex_str.lstrip("#")
    return (int(s[0:2], 16), int(s[2:4], 16), int(s[4:6], 16))
