"""Clearly-labeled sample data, used ONLY when live APIs are unavailable.

Every payload built from here carries source="sample" so the UI and CLI can
label it. Sample numbers are illustrative, never presented as live.
"""
import os


def sample_mode(flag=False):
    """Deterministic sample mode: --sample flag or LONGTAIL_SAMPLE=1."""
    return bool(flag) or os.environ.get(
        "LONGTAIL_SAMPLE", "").strip().lower() in ("1", "true", "yes")


def sample_context():
    ctx = dict(SAMPLE_CONTEXT)
    ctx["trending"] = list(SAMPLE_CONTEXT["trending"])
    ctx["note"] = ("SAMPLE DATA — deterministic sample mode "
                   "(--sample / LONGTAIL_SAMPLE=1), no network calls. "
                   "Not live numbers.")
    return ctx


SAMPLE_CONTEXT = {
    "source": "sample",
    "sol_price_usd": 0.0,
    "sol_change_24h_pct": 0.0,
    "global_market_cap_usd": 0.0,
    "global_volume_24h_usd": 0.0,
    "btc_dominance_pct": 0.0,
    "trending": [],
    "note": "SAMPLE DATA — CoinGecko unreachable or no API key configured. "
            "Set COINGECKO_API_KEY in .env for live market context.",
}

SAMPLE_TOKENS = [
    {
        "mint": "Samp1eMint1111111111111111111111111111111",
        "symbol": "SAMPLE", "name": "Sample Token (illustrative)",
        "price_usd": 0.00042, "market_cap_usd": 42000.0,
        "liquidity_usd": 9000.0, "volume_24h_usd": 18000.0,
        "age_minutes": 95, "pre_migration": True,
        "top10_pct": 28.5, "largest_holder_pct": 7.2,
        "mint_authority": None, "freeze_authority": None,
        "bundle_suspected": False, "holders": 640,
        "buys_1h": 64, "sells_1h": 40,
        "source": "sample",
    },
    {
        "mint": "Samp1eMint2222222222222222222222222222222",
        "symbol": "WASHY", "name": "Washy Example (illustrative)",
        "price_usd": 0.0011, "market_cap_usd": 110000.0,
        "liquidity_usd": 12000.0, "volume_24h_usd": 900000.0,
        "age_minutes": 40, "pre_migration": False,
        "top10_pct": 61.0, "largest_holder_pct": 33.0,
        "mint_authority": "SomeAuthority111111111111111111111111111",
        "freeze_authority": None,
        "bundle_suspected": True, "holders": 210,
        "buys_1h": 30, "sells_1h": 55,
        "source": "sample",
    },
]
