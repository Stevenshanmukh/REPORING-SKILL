"""Currency handling for the deck — symbol resolution + mixed-currency guard.

Every monetary value the deck displays runs through this module so a client
configured for, say, GBP shows £ in every place a $ would appear today. The
ISO code (USD/EUR/GBP/...) is what the config carries; the symbol is derived
here so we don't push symbol-vs-code thinking onto config authors.

For the first iteration we trust the client config's currency declaration. If
a future client's ad-platform export carries per-row currency tags, the
loader sets `_currencies_in_data` on each frame, and `check_mixed_currency`
refuses the run rather than silently summing across currencies.
"""
from __future__ import annotations

import pandas as pd


# ISO 4217 code → display symbol. Add entries here when a new client lands;
# unknown codes fall back to "<CODE> " prefix ("BRL 1,200.00") which reads
# correctly and avoids inventing symbols.
SYMBOLS: dict[str, str] = {
    "USD": "$",
    "CAD": "C$",
    "AUD": "A$",
    "NZD": "NZ$",
    "EUR": "€",
    "GBP": "£",
    "JPY": "¥",
    "CHF": "CHF ",   # no widely-recognized symbol
    "INR": "₹",
    "SGD": "S$",
    "HKD": "HK$",
    "MXN": "MX$",
    "ZAR": "R",
}


def symbol_for(code: str | None) -> str:
    """Resolve an ISO code to its display symbol. Unknown codes get a safe
    fallback ("BRL ") rather than blowing up — the deck still renders, it just
    shows the code instead of a glyph until SYMBOLS is updated.
    """
    if not code:
        return SYMBOLS["USD"]
    code_u = str(code).strip().upper()
    return SYMBOLS.get(code_u, f"{code_u} ")


class MixedCurrencyError(ValueError):
    """Raised when source data contains rows from multiple currencies. Rolling
    those up into a single number would produce a meaningless total, so we
    surface the conflict and refuse the run.
    """


def check_mixed_currency(tables: dict[str, pd.DataFrame], cfg_currency: str) -> None:
    """If any loaded table has a `currency` column, validate that every value
    matches `cfg_currency`. Tables without a currency column are trusted to
    match the config (the typical single-region case — ad-platform exports
    don't tag currency on every row).

    Raises MixedCurrencyError with the offending table(s) listed.
    """
    cfg_code = str(cfg_currency or "USD").strip().upper()
    offenders: list[str] = []
    for name, df in tables.items():
        if df is None or df.empty or "currency" not in df.columns:
            continue
        codes = {str(c).strip().upper() for c in df["currency"].dropna().unique()}
        codes.discard("")
        if not codes:
            continue
        if codes - {cfg_code}:
            offenders.append(f"{name}: found {sorted(codes)}, config says {cfg_code}")
    if offenders:
        raise MixedCurrencyError(
            "Data contains mixed currencies — refusing to roll up:\n  " +
            "\n  ".join(offenders) +
            "\nFix by (a) filtering source data to a single currency, "
            "(b) converting to the config currency before export, or "
            "(c) splitting the client into per-currency configs."
        )
