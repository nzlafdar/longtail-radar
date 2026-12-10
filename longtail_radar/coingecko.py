"""CoinGecko API client — the market-context core of LongTail Radar.

Auth: set COINGECKO_API_KEY in the environment (.env). Header name is
configurable via COINGECKO_API_KEY_HEADER:
  - x-cg-demo-api-key  (Demo plan, default)
  - x-cg-pro-api-key   (Analyst / Pro plans)
Base URL via COINGECKO_BASE_URL (default https://api.coingecko.com/api/v3;
Pro users: https://pro-api.coingecko.com/api/v3).

Without a key we still try the public endpoints; on any failure (rate limit,
network, auth) we return clearly-labeled sample data instead of inventing
numbers. The API key is read from the environment only — never from the repo.
"""
import json
import os
import time
import urllib.error
import urllib.request

from .sample_data import SAMPLE_CONTEXT

UA = {"User-Agent": "LongTailRadar/1.0 (+https://www.coingecko.com)"}
TIMEOUT = 15


def _headers():
    h = dict(UA)
    key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if key:
        header = os.environ.get("COINGECKO_API_KEY_HEADER",
                                "x-cg-demo-api-key").strip()
        h[header] = key
    return h


def _base():
    return os.environ.get("COINGECKO_BASE_URL",
                          "https://api.coingecko.com/api/v3").rstrip("/")


def _get(path, retries=2):
    """GET with one polite retry on HTTP 429 (honors Retry-After, capped)."""
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(_base() + path, headers=_headers())
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            last = e
            if e.code != 429 or attempt == retries - 1:
                raise
            retry_after = (e.headers or {}).get("Retry-After")
            try:
                wait = min(float(retry_after), 20.0)
            except (TypeError, ValueError):
                wait = 5.0
            time.sleep(wait)
    raise last  # pragma: no cover - loop always returns or raises


def market_context():
    """SOL price, global market, and trending coins from CoinGecko.

    Returns dict with source="coingecko" on success, source="sample"
    (with an explanatory note) on any failure.
    """
    # Fetch each piece independently: one rate-limited endpoint should not
    # throw away the live data the others returned. Only when every call
    # fails do we degrade to labeled sample data.
    price, glob, trending, errors = {}, {}, {}, []
    for name, path in (
            ("price", "/simple/price?ids=solana&vs_currencies=usd"
                      "&include_24hr_change=true&include_market_cap=true"
                      "&include_24hr_vol=true"),
            ("global", "/global"),
            ("trending", "/search/trending")):
        try:
            result = _get(path)
        except Exception as e:  # noqa: BLE001 - degrade honestly per piece
            errors.append(f"{name}: {e}")
        else:
            if name == "price":
                price = result
            elif name == "global":
                glob = result
            else:
                trending = result
    if len(errors) == 3:
        ctx = dict(SAMPLE_CONTEXT)
        ctx["note"] = ("SAMPLE DATA — CoinGecko requests failed "
                       f"({'; '.join(errors)}). "
                       "Set COINGECKO_API_KEY in .env for live context.")
        return ctx
    sol = price.get("solana", {})
    data = glob.get("data", {})
    coins = []
    for item in (trending.get("coins") or [])[:7]:
        c = item.get("item", {})
        coins.append({"name": c.get("name"), "symbol": c.get("symbol"),
                      "market_cap_rank": c.get("market_cap_rank")})
    return {
        "source": "coingecko",
        "sol_price_usd": sol.get("usd"),
        "sol_change_24h_pct": sol.get("usd_24h_change"),
        "sol_market_cap_usd": sol.get("usd_market_cap"),
        "sol_volume_24h_usd": sol.get("usd_24h_vol"),
        "global_market_cap_usd": (data.get("total_market_cap") or {}).get("usd"),
        "global_volume_24h_usd": (data.get("total_volume") or {}).get("usd"),
        "btc_dominance_pct": (data.get("market_cap_percentage") or {}).get("btc"),
        "active_cryptocurrencies": data.get("active_cryptocurrencies"),
        "trending": coins,
        "attribution": "Data by CoinGecko",
        # Present only when some endpoints failed: live values above are
        # real, missing ones are null — never filled from sample data.
        **({"note": "Partial live context — failed: " + "; ".join(errors)}
           if errors else {}),
    }


def coin_detail(coin_id="solana"):
    """CoinGecko coin page data (market data + community/developer stats)."""
    try:
        d = _get(f"/coins/{coin_id}?localization=false&tickers=false"
                 "&community_data=true&developer_data=false&sparkline=false")
    except Exception as e:  # noqa: BLE001
        return {"source": "sample", "error": str(e),
                "note": "SAMPLE/UNAVAILABLE — CoinGecko coin detail failed."}
    md = d.get("market_data") or {}
    return {
        "source": "coingecko", "id": d.get("id"), "name": d.get("name"),
        "symbol": d.get("symbol"),
        "price_usd": (md.get("current_price") or {}).get("usd"),
        "market_cap_usd": (md.get("market_cap") or {}).get("usd"),
        "ath_usd": (md.get("ath") or {}).get("usd"),
        "price_change_7d_pct": md.get("price_change_percentage_7d"),
        "attribution": "Data by CoinGecko",
    }
