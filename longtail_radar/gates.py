"""Hard risk gates for Solana long-tail tokens.

These gates were learned the expensive way: tokens that look exciting in
their first hour routinely collapse 98-99% within hours even with a clean
contract. One failed hard gate = REJECT, not a footnote. A token that
passes every gate is still only "worth watching" — never a buy signal.
"""
import math

# (min, max) 24h volume as a multiple of market cap.
VOL_BAND_MIGRATED = (0.2, 1.0)       # Raydium/PumpSwap pool exists
VOL_BAND_PRE_MIGRATION = (0.2, 5.0)  # still on the pump.fun bonding curve
TOP10_MAX_PCT = 35.0
LARGEST_MAX_PCT = 10.0
MIN_AGE_MINUTES = 10
MIN_HOLDERS_PASS = 1000
MIN_LIQUIDITY_USD = 5000  # below this, even a small buy moves/exits badly
MAX_RISE_24H_PCT = 300.0  # migrated token already up >+300% in 24h = too late
MIN_TXNS_1H = 20  # below this, 1h buy/sell counts are too thin to judge


def _num(value, nonnegative=False):
    """A usable number, or None (= unverified, fails closed to NOTE).

    NaN is the dangerous case: every comparison against it is False, so a
    NaN liquidity/age/holder share silently passed its gate — and Python's
    json.loads accepts bare NaN/Infinity literals, so a malformed or
    hostile API response could produce a PASS. Strings crashed evaluate()
    outright, bools are not measurements, and negative percentages/counts
    are impossible values that also slipped through (top10_pct=-5 passed).
    Fields where a negative value already rejects (mcap, volume, liquidity,
    age) keep it, so no existing REJECT is softened to a NOTE.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if not math.isfinite(value) or (nonnegative and value < 0):
        return None
    return value


def evaluate(t):
    """t: token dict (see solana.py / sample_data.py). Returns verdict dict."""
    reasons, notes = [], []
    mcap = _num(t.get("market_cap_usd"))
    vol = _num(t.get("volume_24h_usd"))
    pre = bool(t.get("pre_migration"))
    lo, hi = VOL_BAND_PRE_MIGRATION if pre else VOL_BAND_MIGRATED

    # None = verified revoked (parsed from the mint account); a missing key
    # means never checked. Missing must fail closed to NOTE, not read as
    # revoked — otherwise an unchecked token could PASS.
    for field, label, harm in (
            ("mint_authority", "Mint authority",
             "supply can be inflated"),
            ("freeze_authority", "Freeze authority",
             "wallets can be frozen")):
        if field not in t:
            notes.append(f"{label} unverified — note tier, not a pass.")
        elif t[field] is None:
            pass  # verified revoked
        elif t[field]:
            reasons.append(f"{label} still active — {harm}.")
        else:  # "" / False / 0: present but not a verified revocation
            notes.append(f"{label} unverified — note tier, not a pass.")
    # Unverified mcap/volume fails closed to NOTE like every other gate:
    # a DexScreener outage must not read as "dead token" (false REJECT)
    # or, worse, let an unchecked token PASS. Verified zero still rejects.
    if mcap is None or vol is None:
        notes.append("Market cap / 24h volume unverified — note tier, "
                     "not a pass.")
    elif mcap <= 0:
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
    top10 = _num(t.get("top10_pct"), nonnegative=True)
    if top10 is None:
        notes.append("Top-10 holder concentration unverified.")
    elif top10 >= 50:
        reasons.append(f"Top 10 holders control {top10:.1f}% — hard reject.")
    elif top10 >= TOP10_MAX_PCT:
        reasons.append(f"Top 10 holders control {top10:.1f}% (limit <35%).")
    largest = _num(t.get("largest_holder_pct"), nonnegative=True)
    if largest is None:
        notes.append("Largest-holder share unverified.")
    elif largest > LARGEST_MAX_PCT:
        reasons.append(f"Largest holder has {largest:.1f}% (limit 10%).")
    if t.get("bundle_suspected") is None:
        notes.append("Bundle pattern unverified — note tier, not a pass.")
    elif t.get("bundle_suspected"):
        reasons.append("Bundle pattern: many top holders with near-identical "
                       "balances — likely one operator.")
    liquidity = _num(t.get("liquidity_usd"))
    if liquidity is None:
        notes.append("Pool liquidity unverified — note tier, not a pass.")
    elif liquidity < MIN_LIQUIDITY_USD:
        reasons.append(
            f"Pool liquidity is only ${liquidity:,.0f} "
            f"(minimum ${MIN_LIQUIDITY_USD:,}) — exit would move the price.")
    # Fail closed: unverified age/holder count is a NOTE, never a PASS.
    # Live DexScreener/RPC checks cannot read holder count, so a live token
    # tops out at NOTE until that data exists — by design, not by omission.
    age = _num(t.get("age_minutes"))
    if age is None:
        notes.append("Pair age unverified — note tier, not a pass.")
    elif age < 0:
        reasons.append("Pair creation time is in the future — data "
                       "unverified, not a pass.")
    elif age < MIN_AGE_MINUTES:
        reasons.append(f"Pair is only {age:.1f} min old (minimum 10 min) — "
                       "not enough data to judge.")
    # Late-entry gate (migrated only; pre-migration curve exempt by
    # calibration): price_change_24h_pct was fetched but never gated, so a
    # token already up +5,000% could PASS. That is exactly the entry that
    # collapsed on us repeatedly — early buyers sell into late ones.
    rise = _num(t.get("price_change_24h_pct"))
    if not pre:
        if rise is None:
            notes.append("24h price change unverified — note tier, not a pass.")
        elif rise > MAX_RISE_24H_PCT:
            reasons.append(
                f"Already up {rise:+.0f}% in 24h (limit +{MAX_RISE_24H_PCT:.0f}%) "
                "— late entry, early buyers are selling into this.")
    # Sell-pressure gate: clean contract + in-band volume still collapsed
    # when early holders were distributing into late buyers. If 1h sells
    # outnumber buys on a judgeable sample, that distribution is live now.
    buys = _num(t.get("buys_1h"), nonnegative=True)
    sells = _num(t.get("sells_1h"), nonnegative=True)
    if buys is None or sells is None:
        notes.append("1h buy/sell pressure unverified — note tier, not a pass.")
    elif buys + sells < MIN_TXNS_1H:
        notes.append(f"Only {buys + sells} trades in 1h (<{MIN_TXNS_1H}) — "
                     "buy/sell pressure too thin to judge, note tier.")
    elif buys < sells:
        reasons.append(
            f"Sell pressure dominates: {sells} sells vs {buys} buys in 1h "
            f"(buy/sell {buys / sells:.2f}) — holders are distributing.")
    holders = _num(t.get("holders"), nonnegative=True)
    if holders is None:
        notes.append("Holder count unverified — note tier, not a pass.")
    elif holders < MIN_HOLDERS_PASS:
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
    sol = _num(context.get("sol_price_usd"), nonnegative=True)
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
