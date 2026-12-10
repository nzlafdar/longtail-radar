"""The LongTail Radar agent: CoinGecko context + Solana scan + verdicts."""
from . import coingecko, gates, solana
from .sample_data import SAMPLE_TOKENS


def summarize(results):
    """Verdict tally for a scan — judges/users see the shape at a glance."""
    counts = {"PASS": 0, "NOTE": 0, "REJECT": 0}
    for r in results:
        counts[r["verdict"]["verdict"]] = counts.get(r["verdict"]["verdict"], 0) + 1
    return {"total": len(results), **counts,
            "sample_tokens": sum(1 for r in results
                                 if r["token"].get("source") == "sample")}


def scan(limit=8):
    """Scan newest Solana tokens, enrich with CoinGecko context, judge each.

    Falls back to clearly-labeled sample tokens if live sources fail.
    """
    context = coingecko.market_context()
    tokens, errors = [], []
    try:
        mints = solana.latest_solana_mints(limit=limit)
    except Exception as e:  # noqa: BLE001
        mints, errors = [], [f"DexScreener profiles failed: {e}"]
    import time
    for mint in mints:
        try:
            tokens.append(solana.check_token(mint))
            time.sleep(0.6)  # be polite to public APIs
        except Exception as e:  # noqa: BLE001 - one bad token must not kill scan
            errors.append(f"{mint[:8]}…: {e}")
    if not tokens:
        tokens = [dict(t) for t in SAMPLE_TOKENS]
        errors.append("No live tokens read — showing labeled SAMPLE tokens.")
    results = []
    for t in tokens:
        v = gates.evaluate(t)
        results.append({"token": t, "verdict": v,
                        "explanation": gates.explain(t, v, context)})
    order = {"PASS": 0, "NOTE": 1, "REJECT": 2}
    results.sort(key=lambda r: order[r["verdict"]["verdict"]])
    return {"context": context, "summary": summarize(results),
            "results": results, "errors": errors,
            "attribution": "Market data by CoinGecko · Pairs by DexScreener · "
                           "On-chain data via public Solana RPC"}


def check(mint):
    context = coingecko.market_context()
    t = solana.check_token(mint)
    v = gates.evaluate(t)
    return {"context": context, "token": t, "verdict": v,
            "explanation": gates.explain(t, v, context),
            "attribution": "Market data by CoinGecko · Pairs by DexScreener · "
                           "On-chain data via public Solana RPC"}
