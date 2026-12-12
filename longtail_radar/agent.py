"""The LongTail Radar agent: CoinGecko context + Solana scan + verdicts."""
import math
import time

from . import coingecko, gates, solana
from .sample_data import SAMPLE_TOKENS, sample_context, sample_mode


_VERDICT_ORDER = {"PASS": 0, "NOTE": 1, "REJECT": 2}


def _result_sort_key(r):
    """Verdict first, then liquidity desc, then mint — deterministic.

    Within a verdict the order is explicit (not feed position), so the
    top PASS is the most liquid one, reproducibly.
    """
    liq = r["token"].get("liquidity_usd")
    liq = liq if isinstance(liq, (int, float)) and not isinstance(liq, bool) \
        and math.isfinite(liq) else 0
    return (_VERDICT_ORDER[r["verdict"]["verdict"]], -liq,
            str(r["token"].get("mint") or ""))


def summarize(results):
    """Verdict tally for a scan — judges/users see the shape at a glance."""
    counts = {"PASS": 0, "NOTE": 0, "REJECT": 0}
    for r in results:
        counts[r["verdict"]["verdict"]] = counts.get(r["verdict"]["verdict"], 0) + 1
    return {"total": len(results), **counts,
            "sample_tokens": sum(1 for r in results
                                 if r["token"].get("source") == "sample")}


def scan(limit=8, deadline_seconds=120, sample=False):
    """Scan newest Solana tokens, enrich with CoinGecko context, judge each.

    Falls back to clearly-labeled sample tokens if live sources fail.
    """
    if sample_mode(sample):
        context, errors = sample_context(), [
            "Sample mode: deterministic SAMPLE tokens, no network calls."]
        tokens = [dict(t) for t in SAMPLE_TOKENS[:limit]]
        results = []
        for t in tokens:
            v = gates.evaluate(t)
            results.append({"token": t, "verdict": v,
                            "explanation": gates.explain(t, v, context)})
        results.sort(key=_result_sort_key)
        return {"context": context, "summary": summarize(results),
                "results": results, "errors": errors,
                "attribution": "Market data by CoinGecko · Pairs by DexScreener · "
                               "On-chain data via public Solana RPC"}
    context = coingecko.market_context()
    tokens, errors = [], []
    try:
        mints = solana.latest_solana_mints(limit=limit)
    except Exception as e:  # noqa: BLE001
        mints, errors = [], [f"DexScreener profiles failed: {e}"]
    # Total deadline: per-request timeouts alone let a sick-API scan
    # run for many minutes. Remaining tokens are reported honestly.
    deadline = time.monotonic() + max(0, deadline_seconds)
    for i, mint in enumerate(mints):
        if time.monotonic() >= deadline:
            errors.append(
                f"scan deadline {deadline_seconds}s reached — "
                f"{len(mints) - i} token(s) not checked")
            break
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
    results.sort(key=_result_sort_key)
    return {"context": context, "summary": summarize(results),
            "results": results, "errors": errors,
            "attribution": "Market data by CoinGecko · Pairs by DexScreener · "
                           "On-chain data via public Solana RPC"}


def check(mint, sample=False):
    if not solana.valid_mint(mint):
        raise ValueError("invalid mint: want a base58 Solana address "
                         "(32-44 chars)")
    if sample_mode(sample):
        match = [dict(t) for t in SAMPLE_TOKENS if t["mint"] == mint]
        if not match:
            raise ValueError("sample mode: mint is not a SAMPLE token; "
                             "run without --sample for a live check")
        context, t = sample_context(), match[0]
    else:
        context = coingecko.market_context()
        t = solana.check_token(mint)
    v = gates.evaluate(t)
    return {"context": context, "token": t, "verdict": v,
            "explanation": gates.explain(t, v, context),
            "attribution": "Market data by CoinGecko · Pairs by DexScreener · "
                           "On-chain data via public Solana RPC"}
