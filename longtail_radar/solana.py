"""Solana integration — read-only, no wallet, no trading, no keys.

Sources (all public):
  - DexScreener API: Solana pairs, price, liquidity, volume, pair age.
  - Public Solana RPC: mint/freeze authority (parsed from the mint account)
    and top token holders (getTokenLargestAccounts).
"""
import base64
import json
import math
import os
import random
import re
import time
import urllib.parse
import urllib.error
import urllib.request

from . import clean_text, read_json_capped, retry_after_wait

UA = {"User-Agent": "Mozilla/5.0 (LongTailRadar/1.0)"}
TIMEOUT = 15
DEX_TOKENS = "https://api.dexscreener.com/latest/dex/tokens/{}"
DEX_PROFILES = "https://api.dexscreener.com/token-profiles/latest/v1"
DEFAULT_RPC_URLS = ("https://api.mainnet-beta.solana.com",
                    "https://solana-rpc.publicnode.com")


def _rpc_urls():
    """SOLANA_RPC_URL override first, public endpoints as fallback.

    Same semantics as the Analytics repo, so one .env works for both.
    Read per call: .env is auto-loaded at package import, and tests /
    embedders may set the variable after import.
    """
    custom = os.environ.get("SOLANA_RPC_URL", "").strip()
    urls = [custom] if custom else []
    for u in DEFAULT_RPC_URLS:
        if u not in urls:
            urls.append(u)
    return urls
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
# SPL Token and Token-2022 (same 82-byte base mint layout).
TOKEN_PROGRAMS = {"TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
                  "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"}
_MINT_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")


def valid_mint(mint):
    """True only for a base58 Solana address (32-44 chars).

    Fail-closed gate before any network call: a mint containing
    ../, ?, #, /, spaces or CRLF must never reach a URL path.
    """
    return isinstance(mint, str) and bool(_MINT_RE.match(mint))


def _b58encode(data: bytes) -> str:
    n = int.from_bytes(data, "big")
    out = ""
    while n > 0:
        n, r = divmod(n, 58)
        out = B58[r] + out
    pad = len(data) - len(data.lstrip(b"\0"))
    return "1" * pad + out


def _retry_wait(error, attempt):
    """Seconds to wait before retrying, or None if retrying is pointless.

    DexScreener rate-limits hard (HTTP 429) during scans. Honor its
    Retry-After header when present (capped so a scan never stalls),
    otherwise exponential backoff with jitter. Other 4xx errors will not
    fix themselves, so they fail fast instead of burning the retry budget.
    """
    if isinstance(error, urllib.error.HTTPError):
        if error.code == 429:
            return retry_after_wait(error.headers, cap=30.0)
        elif 400 <= error.code < 500:
            return None
    return min(2 ** attempt * 2, 30) + random.uniform(0, 1)


def _fetch(url, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return read_json_capped(resp)
        except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
            # Only transient network/HTTP failures retry. Parse/cap
            # ValueErrors propagate at once: retrying corrupt bodies
            # just burns the scan budget.
            last = e
            if attempt == retries - 1:
                break
            wait = _retry_wait(e, attempt)
            if wait is None:
                break
            time.sleep(wait)
    raise last


def _rpc(method, params):
    body = json.dumps({"jsonrpc": "2.0", "id": 1,
                       "method": method, "params": params}).encode()
    last = None
    for url in _rpc_urls():
        try:
            req = urllib.request.Request(
                url, data=body,
                headers={"Content-Type": "application/json", **UA})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return read_json_capped(resp)
        except Exception as e:  # noqa: BLE001 - try next endpoint
            last = e
    raise last or RuntimeError("all RPC endpoints failed")


def _authority(raw, tag_at, key_at):
    """COption<Pubkey>: tag 0 = revoked (None), 1 = present. Anything else
    is corrupt/non-mint data — raise, never read it as 'verified revoked'."""
    tag = int.from_bytes(raw[tag_at:tag_at + 4], "little")
    if tag == 0:
        return None
    if tag == 1:
        return _b58encode(raw[key_at:key_at + 32])
    raise ValueError(f"invalid authority tag {tag} — not a mint account?")


def mint_authorities(mint):
    """Parse SPL mint account layout: mint/freeze authority + supply.

    Fail closed on anything that is not provably an initialized mint:
    previously any >=82-byte account parsed as a mint and every COption
    tag != 1 read as 'authority revoked', so passing a token account or
    other wrong address could produce verified-revoked authorities and
    let a token PASS the authority gates on garbage bytes.
    """
    res = _rpc("getAccountInfo", [mint, {"encoding": "base64"}])
    value = (res.get("result") or {}).get("value")
    if not value:
        raise ValueError("mint account not found on RPC")
    if value.get("owner") not in TOKEN_PROGRAMS:
        raise ValueError(f"account owner {value.get('owner')!r} is not the "
                         "SPL Token / Token-2022 program — not a mint")
    data = value.get("data") or []
    if len(data) != 2 or data[1] != "base64":
        raise ValueError("mint account data is not base64")
    if not isinstance(data[0], str) or len(data[0]) > 10_000:
        raise ValueError("mint account data implausibly large")
    raw = base64.b64decode(data[0], validate=True)
    if len(raw) < 82:
        raise ValueError("mint account data too short")
    # SPL Mint layout (82 bytes): mint_authority COption<Pubkey> [0:36],
    # supply u64 [36:44], decimals u8 [44], is_initialized [45],
    # freeze_authority COption<Pubkey> [46:82].
    if raw[45] != 1:
        raise ValueError("mint account is not initialized")
    return {
        "mint_authority": _authority(raw, 0, 4),
        "freeze_authority": _authority(raw, 46, 50),
        "supply_raw": int.from_bytes(raw[36:44], "little"),
        "decimals": raw[44],
    }


def top_holders(mint, supply_raw):
    """Top-10 concentration + bundle pattern from largest token accounts."""
    res = _rpc("getTokenLargestAccounts", [mint])
    accounts = (res.get("result") or {}).get("value") or []
    amounts = [int(a["amount"]) for a in accounts[:20]
               if isinstance(a.get("amount"), (str, int))
               and len(str(a["amount"])) <= 20]
    if not amounts or not supply_raw:
        return {"top10_pct": None, "largest_holder_pct": None,
                "bundle_suspected": None}  # None = unverified, not clean
    # Sort descending ourselves: never trust RPC response order. An
    # unsorted reply would understate top-10 concentration and could
    # let the top-10 <35% gate pass a token it should reject.
    pcts = sorted((a / supply_raw * 100 for a in amounts), reverse=True)
    # Bundle: 8+ of top-20 with near-identical balances (within 2%).
    bundle = False
    top20 = pcts[:20]
    for i in range(len(top20)):
        similar = [p for p in top20 if p > 0 and abs(p - top20[i]) / top20[i] < 0.02]
        if len(similar) >= 8:
            bundle = True
            break
    return {"top10_pct": sum(pcts[:10]),
            "largest_holder_pct": max(pcts),
            "bundle_suspected": bundle}


def dex_pair(mint):
    """Best Solana pair for a mint from DexScreener (highest liquidity)."""
    if not valid_mint(mint):
        return None  # rejected before any outbound request
    data = _fetch(DEX_TOKENS.format(urllib.parse.quote(mint, safe="")))
    pairs = [p for p in (data.get("pairs") or [])[:100]
             if p.get("chainId") == "solana"]
    if not pairs:
        return None
    def _num(v):
        return v if isinstance(v, (int, float)) and not isinstance(v, bool) \
            and math.isfinite(v) else 0
    # Deterministic tie-break: equal-liquidity pairs (common for new
    # tokens) must not flip with DexScreener response order, or the
    # verdict could change between runs with identical data.
    pairs.sort(key=lambda p: (
        -_num((p.get("liquidity") or {}).get("usd")),
        -_num((p.get("volume") or {}).get("h24")),
        str(p.get("pairAddress") or "")))
    return pairs[0]


def _price(value):
    """DexScreener priceUsd -> finite positive float, else None.

    Malformed ("abc") used to crash check_token() outside the guarded
    dex_pair() call, and "NaN"/"Infinity" passed through to --json as
    invalid JSON literals. Unverified price is None, never a crash.
    """
    if isinstance(value, bool):
        return None
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    return price if math.isfinite(price) and price > 0 else None


def parse_txns(pair):
    """1h buy/sell counts from a DexScreener pair (None = unverified)."""
    h1 = (pair.get("txns") or {}).get("h1") or {}
    buys, sells = h1.get("buys"), h1.get("sells")
    ok = lambda v: isinstance(v, int) and not isinstance(v, bool) and v >= 0
    return {"buys_1h": buys if ok(buys) else None,
            "sells_1h": sells if ok(sells) else None}


def pair_age_minutes(created, now_ms=None):
    """Age from DexScreener pairCreatedAt (ms); None = unverified.

    Non-numeric/bool, future, or implausibly old (>10y, e.g. seconds
    mistaken for ms) timestamps are unverified, never a crash or a
    misleading negative age.
    """
    if isinstance(created, bool) or not isinstance(created, (int, float)):
        return None
    now_ms = time.time() * 1000 if now_ms is None else now_ms
    age = (now_ms - created) / 60000
    return age if 0 <= age <= 10 * 365 * 24 * 60 else None


def check_token(mint):
    """Full read-only check: DexScreener pair + RPC authorities/holders."""
    t = {"mint": mint, "source": "dexscreener+solana-rpc"}
    try:
        pair = dex_pair(mint)
    except Exception:  # noqa: BLE001 - DexScreener degraded; RPC still runs
        pair = None
        t["source"] = "solana-rpc (DexScreener unavailable)"
    if pair:
        base = pair.get("baseToken") or {}
        created = pair.get("pairCreatedAt")
        t.update({
            "symbol": clean_text(base.get("symbol")),
            "name": clean_text(base.get("name")),
            "price_usd": _price(pair.get("priceUsd")),
            "market_cap_usd": pair.get("marketCap") or pair.get("fdv"),
            "liquidity_usd": (pair.get("liquidity") or {}).get("usd"),
            "volume_24h_usd": (pair.get("volume") or {}).get("h24"),
            "price_change_24h_pct": (pair.get("priceChange") or {}).get("h24"),
            "age_minutes": pair_age_minutes(created),
            "pre_migration": pair.get("dexId") == "pumpfun",
            "dex": pair.get("dexId"),
            "pair_url": pair.get("url"),
            **parse_txns(pair),
        })
    auth = mint_authorities(mint)
    t.update({k: auth[k] for k in ("mint_authority", "freeze_authority")})
    try:
        t.update(top_holders(mint, auth["supply_raw"]))
    except Exception:  # noqa: BLE001 - unverified, gates will note it
        t.update({"top10_pct": None, "largest_holder_pct": None,
                  "bundle_suspected": None})
    t.setdefault("holders", None)  # not available from these endpoints
    return t


def latest_solana_mints(limit=8):
    """Newest Solana token profiles from DexScreener (scan candidates)."""
    data = _fetch(DEX_PROFILES)
    mints, seen = [], set()
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        mint = item.get("tokenAddress")
        # Dedup (first occurrence wins) before applying limit, so a
        # repeated profile cannot eat two scan slots / show twice.
        if item.get("chainId") == "solana" and mint and mint not in seen:
            seen.add(mint)
            mints.append(mint)
        if len(mints) >= limit:
            break
    return mints
