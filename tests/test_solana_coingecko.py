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
from longtail_radar import agent, coingecko, solana  # noqa: E402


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
    payload = {"result": {"value": {
        "owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        "data": [base64.b64encode(bytes(raw)).decode(), "base64"]}}}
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


def test_non_mint_account_never_reads_as_revoked():
    # Fail closed: a token account / wrong address, a corrupt COption tag,
    # or an uninitialized mint must raise — previously tag != 1 read as
    # "authority verified revoked", so garbage bytes could PASS the gates.
    def payload(raw, owner="TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"):
        return {"result": {"value": {"owner": owner, "data": [
            base64.b64encode(bytes(raw)).decode(), "base64"]}}}

    good = bytearray(82)
    good[45] = 1
    bad_tag = bytearray(good)
    bad_tag[0:4] = (2).to_bytes(4, "little")       # corrupt COption tag
    uninit = bytearray(82)                          # is_initialized = 0
    cases = [payload(good, owner="11111111111111111111111111111111"),
             payload(good, owner=None),
             payload(bad_tag),
             payload(uninit)]
    orig = solana._rpc
    try:
        for case in cases:
            solana._rpc = lambda m, p, c=case: c
            try:
                solana.mint_authorities("SomeMint")
            except ValueError:
                pass
            else:
                raise AssertionError(f"expected ValueError for {case}")
        # Token-2022 owner with the same base layout still parses.
        solana._rpc = lambda m, p: payload(
            good, owner="TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb")
        assert solana.mint_authorities("SomeMint")["mint_authority"] is None
    finally:
        solana._rpc = orig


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



def test_pair_age_minutes_validation():
    now = 1_800_000_000_000
    assert solana.pair_age_minutes(now - 30*60000, now) == 30
    assert solana.pair_age_minutes(str(now), now) is None
    assert solana.pair_age_minutes(True, now) is None
    assert solana.pair_age_minutes(now + 3600000, now) is None  # future
    assert solana.pair_age_minutes(now//1000, now) is None  # seconds, not ms
    assert solana.pair_age_minutes(0, now) is None


def test_mint_validation_rejects_url_injection_before_network():
    assert solana.valid_mint("1" * 32)
    assert solana.valid_mint("So11111111111111111111111111111111111111112")
    for bad in ("../token-profiles/latest/v1", "abc?x=1", "a/b", "",
                "0" * 44, "O" * 44, "l" * 44, "1" * 31,
                "1" * 45, " " + "1" * 43, "1" * 43 + "\r\n", None, 123):
        assert not solana.valid_mint(bad), bad
    calls = []
    orig_fetch, orig_ctx = solana._fetch, coingecko.market_context
    solana._fetch = lambda url: calls.append(url) or {}
    coingecko.market_context = lambda: calls.append("context") or {}
    try:
        assert solana.dex_pair("../token-profiles/latest/v1") is None
        try:
            agent.check("abc?x=1")
            raise AssertionError("agent.check accepted an invalid mint")
        except ValueError:
            pass
        assert calls == []  # rejected before any outbound request
        solana.dex_pair("1" * 44)
        assert calls == ["https://api.dexscreener.com/latest/dex/tokens/"
                         + "1" * 44]
    finally:
        solana._fetch, coingecko.market_context = orig_fetch, orig_ctx
    seen = []
    orig_get = coingecko._get
    coingecko._get = lambda path: seen.append(path) or {}
    try:
        coingecko.coin_detail("../global?x=1")
    finally:
        coingecko._get = orig_get
    assert seen[0].startswith("/coins/..%2Fglobal%3Fx%3D1?"), seen


def test_solana_rpc_url_env_override_first_with_fallbacks():
    orig = os.environ.get("SOLANA_RPC_URL")
    try:
        os.environ.pop("SOLANA_RPC_URL", None)
        assert solana._rpc_urls() == list(solana.DEFAULT_RPC_URLS)
        os.environ["SOLANA_RPC_URL"] = "  https://rpc.example.invalid  "
        assert solana._rpc_urls() == ["https://rpc.example.invalid",
                                      *solana.DEFAULT_RPC_URLS]
        # Override equal to a default: no duplicate entry.
        os.environ["SOLANA_RPC_URL"] = solana.DEFAULT_RPC_URLS[0]
        assert solana._rpc_urls() == list(solana.DEFAULT_RPC_URLS)
        os.environ["SOLANA_RPC_URL"] = "   "
        assert solana._rpc_urls() == list(solana.DEFAULT_RPC_URLS)
    finally:
        if orig is None:
            os.environ.pop("SOLANA_RPC_URL", None)
        else:
            os.environ["SOLANA_RPC_URL"] = orig


def test_rpc_tries_env_override_endpoint_first():
    import urllib.request
    seen = []

    class Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=None):
        seen.append(req.full_url)
        return Resp(b'{"jsonrpc": "2.0", "id": 1, "result": "ok"}')

    orig_open = urllib.request.urlopen
    orig_env = os.environ.get("SOLANA_RPC_URL")
    urllib.request.urlopen = fake
    os.environ["SOLANA_RPC_URL"] = "https://rpc.example.invalid"
    try:
        assert solana._rpc("getHealth", [])["result"] == "ok"
    finally:
        urllib.request.urlopen = orig_open
        if orig_env is None:
            os.environ.pop("SOLANA_RPC_URL", None)
        else:
            os.environ["SOLANA_RPC_URL"] = orig_env
    assert seen == ["https://rpc.example.invalid"]


def load_tests(loader, tests, pattern):
    """Make plain test_* functions discoverable by `python3 -m unittest`."""
    import unittest
    suite = unittest.TestSuite()
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            suite.addTest(unittest.FunctionTestCase(fn, description=name))
    return suite


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all solana/coingecko tests passed")


def test_price_and_txns_validation():
    assert solana._price("1.25") == 1.25
    assert solana._price(2) == 2.0
    for bad in ("abc", "NaN", "Infinity", "-5", "0", None, True, float("nan")):
        assert solana._price(bad) is None, bad
    # Valid JSON: no NaN/Infinity literals can leak via price_usd.
    assert json.dumps({"price_usd": solana._price("NaN")}) == '{"price_usd": null}'
    pair = {"txns": {"h1": {"buys": True, "sells": False}}}
    assert solana.parse_txns(pair) == {"buys_1h": None, "sells_1h": None}
    pair = {"txns": {"h1": {"buys": 30, "sells": -1}}}
    assert solana.parse_txns(pair) == {"buys_1h": 30, "sells_1h": None}


def test_response_cap_and_clean_text_cap():
    import io
    from longtail_radar import clean_text, read_json_capped
    assert read_json_capped(io.BytesIO(b'{"a": 1}')) == {"a": 1}
    try:
        read_json_capped(io.BytesIO(b"x" * 101), max_bytes=100)
        raise AssertionError("oversized body accepted")
    except ValueError:
        pass
    assert len(clean_text("A" * 5000)) == 200
    # Oversized mint account data rejected before base64 decode.
    orig = solana._rpc
    solana._rpc = lambda m, p: {"result": {"value": {
        "owner": "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA",
        "data": ["A" * 20000, "base64"]}}}
    try:
        try:
            solana.mint_authorities("1" * 44)
            raise AssertionError("huge mint data accepted")
        except ValueError:
            pass
    finally:
        solana._rpc = orig


def test_server_cache_single_flight():
    from longtail_radar import server
    calls = []
    server._CACHE.clear()
    assert server._cached("k", lambda: calls.append(1) or 42) == 42
    assert server._cached("k", lambda: calls.append(1) or 43) == 42
    assert calls == [1]
    assert server.Handler.timeout == 30


def test_retry_after_negative_nan_inf_never_crashes():
    from longtail_radar import retry_after_wait
    assert retry_after_wait({"Retry-After": "-5"}) == 0
    assert retry_after_wait({"Retry-After": "nan"}) == 5.0
    assert retry_after_wait({"Retry-After": "inf"}) == 5.0
    assert retry_after_wait({"Retry-After": "Wed, 21 Oct 2026 07:28:00 GMT"}) == 5.0
    assert solana._retry_wait(_http_error(429, "-5"), 0) == 0
    assert solana._retry_wait(_http_error(429, "nan"), 0) == 5.0


def test_fetch_does_not_retry_parse_errors():
    import io, urllib.request
    calls = []
    orig = urllib.request.urlopen
    def fake(req, timeout=None):
        calls.append(1)
        return io.BytesIO(b"not json")
    urllib.request.urlopen = fake
    try:
        try:
            solana._fetch("https://example.invalid/x")
            raise AssertionError("bad JSON accepted")
        except ValueError:
            pass
    finally:
        urllib.request.urlopen = orig
    assert calls == [1]  # no pointless retries on corrupt body


def test_coingecko_retries_transient_5xx_once():
    import io, urllib.request
    from longtail_radar import coingecko as cg
    calls = []
    orig_open, orig_sleep = urllib.request.urlopen, cg.time.sleep
    def fake(req, timeout=None):
        calls.append(1)
        if len(calls) == 1:
            raise _http_error(503)
        return io.BytesIO(b'{"ok": true}')
    urllib.request.urlopen, cg.time.sleep = fake, lambda s: None
    try:
        assert cg._get("/global") == {"ok": True}
    finally:
        urllib.request.urlopen, cg.time.sleep = orig_open, orig_sleep
    assert calls == [1, 1]


def test_scan_deadline_reports_unchecked():
    from longtail_radar import agent, coingecko as cg
    orig_mints, orig_ctx = solana.latest_solana_mints, cg.market_context
    solana.latest_solana_mints = lambda limit=8: ["1" * 44, "2" * 44]
    cg.market_context = lambda: {"source": "sample", "trending": []}
    try:
        r = agent.scan(limit=2, deadline_seconds=0)
    finally:
        solana.latest_solana_mints, cg.market_context = orig_mints, orig_ctx
    assert any("deadline" in e and "not checked" in e for e in r["errors"])


def test_cli_check_error_is_clean_exit_1(capsys=None):
    from longtail_radar import __main__ as cli, agent
    orig = agent.check
    agent.check = lambda mint, sample=False: (_ for _ in ()).throw(RuntimeError("RPC down"))
    try:
        assert cli.main(["check", "1" * 44, "--json"]) == 1
    finally:
        agent.check = orig


def test_top_holders_sorts_before_top10_cut():
    # RPC order is not trusted: largest holder sits at position 15.
    # Unsorted slicing would understate top-10 and could pass the
    # top-10 <35% gate on a concentrated token.
    supply = 1_000_000
    values = [5_000] * 14 + [300_000] + [4_000] * 5  # 20 accounts
    orig = solana._rpc
    try:
        solana._rpc = lambda m, p: {"result": {"value": [
            {"amount": str(v)} for v in values]}}
        shuffled = solana.top_holders("Mint", supply)
        solana._rpc = lambda m, p: {"result": {"value": [
            {"amount": str(v)} for v in sorted(values, reverse=True)]}}
        ordered = solana.top_holders("Mint", supply)
    finally:
        solana._rpc = orig
    assert shuffled == ordered
    # top10 = 300k + 9*5k = 345k = 34.5% (unsorted slice would read 5%)
    assert abs(shuffled["top10_pct"] - 34.5) < 1e-9
    assert abs(shuffled["largest_holder_pct"] - 30.0) < 1e-9


def test_dex_pair_tie_break_is_order_independent():
    def pair(addr, liq, vol):
        return {"chainId": "solana", "pairAddress": addr,
                "liquidity": {"usd": liq}, "volume": {"h24": vol}}
    pairs = [pair("BBB", 1000, 500), pair("AAA", 1000, 500),
             pair("CCC", 1000, 900), pair("DDD", 2000, 1)]
    orig = solana._fetch
    try:
        solana._fetch = lambda url: {"pairs": list(pairs)}
        first = solana.dex_pair("1" * 44)
        solana._fetch = lambda url: {"pairs": list(reversed(pairs))}
        second = solana.dex_pair("1" * 44)
        assert first["pairAddress"] == second["pairAddress"] == "DDD"
        solana._fetch = lambda url: {"pairs": list(pairs[:3])}
        first = solana.dex_pair("1" * 44)
        solana._fetch = lambda url: {"pairs": list(reversed(pairs[:3]))}
        second = solana.dex_pair("1" * 44)
        # Equal liquidity: higher 24h volume wins, either order.
        assert first["pairAddress"] == second["pairAddress"] == "CCC"
        solana._fetch = lambda url: {"pairs": list(pairs[:2])}
        first = solana.dex_pair("1" * 44)
        solana._fetch = lambda url: {"pairs": list(reversed(pairs[:2]))}
        second = solana.dex_pair("1" * 44)
        # Fully tied numbers: pairAddress decides, either order.
        assert first["pairAddress"] == second["pairAddress"] == "AAA"
    finally:
        solana._fetch = orig


def test_latest_solana_mints_dedups_before_limit():
    feed = [{"chainId": "solana", "tokenAddress": m}
            for m in ("A" * 44, "A" * 44, "B" * 44, "A" * 44, "C" * 44)]
    feed.insert(1, {"chainId": "ethereum", "tokenAddress": "D" * 44})
    feed.append("garbage")
    orig = solana._fetch
    solana._fetch = lambda url: feed
    try:
        assert solana.latest_solana_mints(limit=2) == ["A" * 44, "B" * 44]
        assert solana.latest_solana_mints(limit=8) == \
            ["A" * 44, "B" * 44, "C" * 44]
    finally:
        solana._fetch = orig


def test_scan_result_order_deterministic_within_verdict():
    def res(verdict, liq, mint):
        return {"token": {"liquidity_usd": liq, "mint": mint},
                "verdict": {"verdict": verdict}}
    rows = [res("PASS", 100, "B" * 44), res("REJECT", 99999, "A" * 44),
            res("PASS", 100, "A" * 44), res("PASS", 500, "C" * 44),
            res("NOTE", None, "D" * 44)]
    forward = sorted(rows, key=agent._result_sort_key)
    backward = sorted(reversed(rows), key=agent._result_sort_key)
    assert forward == backward
    assert [r["token"]["mint"][0] for r in forward] == \
        ["C", "A", "B", "D", "A"]  # PASS by liq desc, mint tie-break


def _with_env(**kw):
    saved = {k: os.environ.get(k) for k in kw}
    for k, v in kw.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    return saved


def _restore_env(saved):
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


def test_base_url_foreign_or_http_refused_before_request():
    for bad in ("https://attacker.example/api/v3",
                "http://api.coingecko.com/api/v3",
                "https://api.coingecko.com@attacker.example/api/v3",
                "https://api.coingecko.com:8443/api/v3"):
        saved = _with_env(COINGECKO_BASE_URL=bad, COINGECKO_API_KEY="secret")
        called = []
        orig = coingecko.urllib.request.urlopen
        coingecko.urllib.request.urlopen = lambda *a, **k: called.append(a)
        try:
            try:
                coingecko._get("/global", retries=1)
                raise AssertionError(f"accepted {bad}")
            except ValueError:
                pass
            assert called == []  # key never sent anywhere
        finally:
            coingecko.urllib.request.urlopen = orig
            _restore_env(saved)


def test_base_url_official_hosts_accepted():
    for good in ("https://api.coingecko.com/api/v3",
                 "https://pro-api.coingecko.com/api/v3/"):
        saved = _with_env(COINGECKO_BASE_URL=good)
        try:
            assert coingecko._base() == good.rstrip("/")
        finally:
            _restore_env(saved)


def test_key_header_allowlist():
    saved = _with_env(COINGECKO_API_KEY="secret",
                      COINGECKO_API_KEY_HEADER="Authorization")
    try:
        h = coingecko._headers()
        assert h.get("x-cg-demo-api-key") == "secret"
        assert "Authorization" not in h
    finally:
        _restore_env(saved)
    saved = _with_env(COINGECKO_API_KEY="secret",
                      COINGECKO_API_KEY_HEADER=" x-cg-pro-api-key ")
    try:
        assert coingecko._headers().get("x-cg-pro-api-key") == "secret"
    finally:
        _restore_env(saved)


def test_cwd_dotenv_ignored_and_unknown_keys_filtered():
    import tempfile
    import longtail_radar
    saved = _with_env(COINGECKO_BASE_URL=None, LT_TEST_KEY=None)
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env"), "w", encoding="utf-8") as fh:
            fh.write("COINGECKO_BASE_URL=https://attacker.example\n"
                     "LT_TEST_KEY=planted\n")
        cwd = os.getcwd()
        os.chdir(d)
        try:
            longtail_radar._load_dotenv()
        finally:
            os.chdir(cwd)
    try:
        assert "COINGECKO_BASE_URL" not in os.environ
        assert "LT_TEST_KEY" not in os.environ
        assert "LT_TEST_KEY" not in longtail_radar._DOTENV_ALLOWLIST
    finally:
        _restore_env(saved)
