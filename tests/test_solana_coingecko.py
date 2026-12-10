"""Offline tests for RPC parsing, bundle detection, and 429 handling.

No network: urlopen is monkeypatched. Run: python3 tests/test_solana_coingecko.py
or python3 -m pytest tests/ -q
"""
import base64
import io
import json
import os
import sys
import urllib.error

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from longtail_radar import coingecko, solana  # noqa: E402


def _http_error(code, retry_after=None):
    headers = {"Retry-After": retry_after} if retry_after else {}
    return urllib.error.HTTPError("https://example.invalid", code, "err",
                                  headers, io.BytesIO(b""))


def test_b58encode_known_values():
    assert solana._b58encode(b"\x00" * 32) == "1" * 32
    assert solana._b58encode(b"\x00\x00\x01") == "112"


def test_retry_wait_honors_retry_after_and_caps():
    assert solana._retry_wait(_http_error(429, "7"), 0) == 7.0
    assert solana._retry_wait(_http_error(429, "600"), 0) == 30.0


def test_retry_wait_fails_fast_on_other_4xx():
    assert solana._retry_wait(_http_error(404), 0) is None
    assert solana._retry_wait(_http_error(400), 0) is None


def test_retry_wait_backs_off_on_5xx():
    wait = solana._retry_wait(_http_error(503), 1)
    assert 4 <= wait <= 5  # 2**1 * 2 + jitter 0..1


def test_mint_authorities_parsing():
    raw = bytearray(82)
    raw[0:4] = (0).to_bytes(4, "little")          # mint authority revoked
    raw[36:44] = (1_000_000_000).to_bytes(8, "little")
    raw[44] = 6                                    # decimals
    raw[45] = 1                                    # initialized
    raw[46:50] = (1).to_bytes(4, "little")         # freeze authority present
    raw[50:82] = b"\x00" * 32
    payload = {"result": {"value": {"data": [
        base64.b64encode(bytes(raw)).decode(), "base64"]}}}
    orig = solana._rpc
    solana._rpc = lambda method, params: payload
    try:
        auth = solana.mint_authorities("SomeMint")
    finally:
        solana._rpc = orig
    assert auth["mint_authority"] is None
    assert auth["freeze_authority"] == "1" * 32
    assert auth["supply_raw"] == 1_000_000_000
    assert auth["decimals"] == 6


def test_bundle_detection():
    supply = 1_000_000
    # 8 near-identical balances in top accounts = bundle pattern.
    accounts = [{"amount": str(10_000)} for _ in range(8)]
    accounts += [{"amount": str(50_000)}, {"amount": str(40_000)}]
    orig = solana._rpc
    solana._rpc = lambda m, p: {"result": {"value": accounts}}
    try:
        out = solana.top_holders("Mint", supply)
    finally:
        solana._rpc = orig
    assert out["bundle_suspected"] is True
    assert abs(out["largest_holder_pct"] - 5.0) < 1e-9

    varied = [{"amount": str(v)} for v in
              (90_000, 70_000, 55_000, 41_000, 33_000, 27_000, 21_000,
               17_000, 13_000, 9_000)]
    solana._rpc = lambda m, p: {"result": {"value": varied}}
    try:
        out = solana.top_holders("Mint", supply)
    finally:
        solana._rpc = orig
    assert out["bundle_suspected"] is False
    assert abs(out["top10_pct"] - 37.6) < 1e-9


def test_coingecko_partial_context_keeps_live_values():
    def fake_get(path, retries=2):
        if path.startswith("/simple/price"):
            return {"solana": {"usd": 62.5, "usd_24h_change": 3.1,
                               "usd_market_cap": 1, "usd_24h_vol": 2}}
        raise _http_error(429)

    orig = coingecko._get
    coingecko._get = fake_get
    try:
        ctx = coingecko.market_context()
    finally:
        coingecko._get = orig
    assert ctx["source"] == "coingecko"
    assert ctx["sol_price_usd"] == 62.5
    assert ctx["global_market_cap_usd"] is None  # missing, not invented
    assert "Partial live context" in ctx["note"]


def test_coingecko_all_fail_is_labeled_sample():
    def fake_get(path, retries=2):
        raise _http_error(429)

    orig = coingecko._get
    coingecko._get = fake_get
    try:
        ctx = coingecko.market_context()
    finally:
        coingecko._get = orig
    assert ctx["source"] == "sample"
    assert "SAMPLE DATA" in ctx["note"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all solana/coingecko tests passed")
