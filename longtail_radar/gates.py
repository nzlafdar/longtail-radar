"""Hard risk gates for Solana long-tail tokens.

These gates were learned the expensive way: tokens that look exciting in
their first hour routinely collapse 98-99% within hours even with a clean
contract. One failed hard gate = REJECT, not a footnote. A token that
passes every gate is still only "worth watching" — never a buy signal.
"""

# (min, max) 24h volume as a multiple of market cap.
VOL_BAND_MIGRATED = (0.2, 1.0)       # Raydium/PumpSwap pool exists
VOL_BAND_PRE_MIGRATION = (0.2, 5.0)  # still on the pump.fun bonding curve
TOP10_MAX_PCT = 35.0
LARGEST_MAX_PCT = 10.0
MIN_AGE_MINUTES = 10
MIN_HOLDERS_PASS = 1000


def evaluate(t):
    """t: token dict (see solana.py / sample_data.py). Returns verdict dict."""
    reasons, notes = [], []
    mcap = t.get("market_cap_usd") or 0
    vol = t.get("volume_24h_usd") or 0
    pre = bool(t.get("pre_migration"))
    lo, hi = VOL_BAND_PRE_MIGRATION if pre else VOL_BAND_MIGRATED

    if t.get("mint_authority"):
        reasons.append("Mint authority still active — supply can be inflated.")
    if t.get("freeze_authority"):
        reasons.append("Freeze authority still active — wallets can be frozen.")
    if mcap <= 0:
        reasons.append("No readable market cap.")
    else:
        ratio = vol / mcap
        if ratio > hi:
            reasons.append(
                f"24h volume is {ratio:.1f}x market cap (band {lo}-{hi}x) — "
                "wash-trading / bot pattern.")
        elif ratio < lo:
            reasons.append(
                f"24h volume is only {ratio:.2f}x market cap (band {lo}-{hi}x) — "
                "effectively dead.")
    top10 = t.get("top10_pct")
    if top10 is None:
        notes.append("Top-10 holder concentration unverified.")
    elif top10 >= 50:
        reasons.append(f"Top 10 holders control {top10:.1f}% — hard reject.")
    elif top10 >= TOP10_MAX_PCT:
        reasons.append(f"Top 10 holders control {top10:.1f}% (limit <35%).")
    largest = t.get("largest_holder_pct")
    if largest is not None and largest > LARGEST_MAX_PCT:
        reasons.append(f"Largest holder has {largest:.1f}% (limit 10%).")
    if t.get("bundle_suspected"):
        reasons.append("Bundle pattern: many top holders with near-identical "
                       "balances — likely one operator.")
    age = t.get("age_minutes")
    if age is not None and age < MIN_AGE_MINUTES:
        reasons.append(f"Pair is only {age:.0f} min old (minimum 10 min) — "
                       "not enough data to judge.")
    holders = t.get("holders")
    if holders is not None and holders < MIN_HOLDERS_PASS:
        notes.append(f"Only {holders} holders (<1,000) — note tier, not a pass.")

    if reasons:
        verdict = "REJECT"
    elif notes:
        verdict = "NOTE"      # interesting, but not a clean pass
    else:
        verdict = "PASS"      # passes gates; still research, not a buy signal
    return {"verdict": verdict, "reasons": reasons, "notes": notes}


def explain(t, verdict, context):
    """Plain-language explanation, grounded in CoinGecko market context."""
    sol = context.get("sol_price_usd")
    ctx = (f"SOL is ${sol:,.2f} (CoinGecko)" if sol else
           "CoinGecko context unavailable (sample mode)")
    head = {"PASS": "Passes every hard gate — worth watching, not a buy signal.",
            "NOTE": "Does not fully pass; treat as an observation only.",
            "REJECT": "Rejected by hard gates — do not chase."}[verdict["verdict"]]
    lines = [f"{t.get('symbol', '?')} — {head}", f"Market context: {ctx}."]
    lines += [f"✗ {r}" for r in verdict["reasons"]]
    lines += [f"• {n}" for n in verdict["notes"]]
    if verdict["verdict"] != "REJECT":
        lines.append("Position rules if you act anyway: max 1% of pool "
                     "liquidity, stop-loss -25%, exit if not 2x in 4 hours, "
                     "never hold a first-hour token overnight.")
    return "\n".join(lines)
