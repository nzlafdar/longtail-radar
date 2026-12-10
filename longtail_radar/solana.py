"""Solana integration — read-only, no wallet, no trading, no keys.

Sources (all public):
  - DexScreener API: Solana pairs, price, liquidity, volume, pair age.
  - Public Solana RPC: mint/freeze authority (parsed from the mint account)
    and top token holders (getTokenLargestAccounts).
"""
import base64
import json
import random
import time
import urllib.error
import urllib.request

UA = {"User-Agent": "Mozilla/5.0 (LongTailRadar/1.0)"}
TIMEOUT = 15
DEX_TOKENS = "https://api.dexscreener.com/latest/dex/tokens/{}"
DEX_PROFILES = "https://api.dexscreener.com/token-profiles/latest/v1"
RPC_URLS = ["https://api.mainnet-beta.solana.com",
            "https://solana-rpc.publicnode.com"]
B58 = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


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
            retry_after = (error.headers or {}).get("Retry-After")
            try:
                return min(float(retry_after), 30.0)
            except (TypeError, ValueError):
                pass  # fall through to backoff
        elif 400 <= error.code < 500:
            return None
    return min(2 ** attempt * 2, 30) + random.uniform(0, 1)


def _fetch(url, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001 - 429s are common; back off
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
    for url in RPC_URLS:
        try:
            req = urllib.request.Request(
                url, data=body,
                headers={"Content-Type": "application/json", **UA})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except Exception as e:  # noqa: BLE001 - try next endpoint
            last = e
    raise last or RuntimeError("all RPC endpoints failed")


def mint_authorities(mint):
    """Parse SPL mint account layout: mint/freeze authority + supply."""
    res = _rpc("getAccountInfo", [mint, {"encoding": "base64"}])
    value = (res.get("result") or {}).get("value")
    if not value:
        raise ValueError("mint account not found on RPC")
    raw = base64.b64decode(value["data"][0])
    if len(raw) < 82:
        raise ValueError("mint account data too short")
    # SPL Mint layout (82 bytes): mint_authority COption<Pubkey> [0:36],
    # supply u64 [36:44], decimals u8 [44], is_initialized [45],
    # freeze_authority COption<Pubkey> [46:82].
    return {
        "mint_authority": _b58encode(raw[4:36])
        if int.from_bytes(raw[0:4], "little") == 1 else None,
        "freeze_authority": _b58encode(raw[50:82])
        if int.from_bytes(raw[46:50], "little") == 1 else None,
        "supply_raw": int.from_bytes(raw[36:44], "little"),
        "decimals": raw[44],
    }


def top_holders(mint, supply_raw):
    """Top-10 concentration + bundle pattern from largest token accounts."""
    res = _rpc("getTokenLargestAccounts", [mint])
    accounts = (res.get("result") or {}).get("value") or []
    amounts = [int(a["amount"]) for a in accounts if a.get("amount")]
    if not amounts or not supply_raw:
        return {"top10_pct": None, "largest_holder_pct": None,
                "bundle_suspected": None}  # None = unverified, not clean
    pcts = [a / supply_raw * 100 for a in amounts]
    # Bundle: 8+ of top-20 with near-identical balances (within 2%).
    bundle = False
    top20 = sorted(pcts[:20], reverse=True)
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
    data = _fetch(DEX_TOKENS.format(mint))
    pairs = [p for p in (data.get("pairs") or [])
             if p.get("chainId") == "solana"]
    if not pairs:
        return None
    pairs.sort(key=lambda p: (p.get("liquidity") or {}).get("usd") or 0,
               reverse=True)
    return pairs[0]


def parse_txns(pair):
    """1h buy/sell counts from a DexScreener pair (None = unverified)."""
    h1 = (pair.get("txns") or {}).get("h1") or {}
    buys, sells = h1.get("buys"), h1.get("sells")
    return {"buys_1h": buys if isinstance(buys, int) else None,
            "sells_1h": sells if isinstance(sells, int) else None}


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
            "symbol": base.get("symbol"), "name": base.get("name"),
            "price_usd": float(pair["priceUsd"]) if pair.get("priceUsd") else None,
            "market_cap_usd": pair.get("marketCap") or pair.get("fdv"),
            "liquidity_usd": (pair.get("liquidity") or {}).get("usd"),
            "volume_24h_usd": (pair.get("volume") or {}).get("h24"),
            "price_change_24h_pct": (pair.get("priceChange") or {}).get("h24"),
            "age_minutes": (time.time() * 1000 - created) / 60000
            if created else None,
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
    mints = []
    for item in data if isinstance(data, list) else []:
        if item.get("chainId") == "solana" and item.get("tokenAddress"):
            mints.append(item["tokenAddress"])
        if len(mints) >= limit:
            break
    return mints
