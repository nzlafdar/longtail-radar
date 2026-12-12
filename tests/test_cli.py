"""CLI argument-validation tests (offline; network entry points stubbed).

Invalid arguments must fail fast with exit code 2 and usage, never a
traceback and never a live scan/check the user did not ask for.
"""
import contextlib
import io
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from longtail_radar import __main__ as cli  # noqa: E402


def _run(argv):
    calls = []
    orig_scan, orig_check = cli.agent.scan, cli.agent.check
    orig_context = cli.coingecko.market_context
    cli.agent.scan = lambda limit=8, sample=False: calls.append(("scan", limit, sample)) or {
        "context": {"source": "test"}, "summary": {
            "total": 0, "PASS": 0, "NOTE": 0, "REJECT": 0,
            "sample_tokens": 0},
        "results": [], "errors": [], "attribution": "Data by CoinGecko"}
    cli.agent.check = lambda mint, sample=False: calls.append(("check", mint, sample)) or {
        "context": {"source": "test"}, "explanation": "ok",
        "attribution": "Data by CoinGecko"}
    cli.coingecko.market_context = lambda sample=False: calls.append(("context", sample)) or {
        "source": "test"}
    try:
        with contextlib.redirect_stdout(io.StringIO()), \
                contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(argv)
    finally:
        cli.agent.scan, cli.agent.check = orig_scan, orig_check
        cli.coingecko.market_context = orig_context
    return code, calls


def test_invalid_arguments_fail_fast_without_network():
    for argv in (["scan", "--limit"], ["scan", "--limit", "abc"],
                 ["scan", "--limit", "0"], ["scan", "--limit", "51"],
                 ["scan", "--jsn"], ["check"], ["check", "A", "B"], ["check", "../etc"],
                 ["check", "abc?x=1"],
                 ["context", "extra"], ["serve", "abc"], ["serve", "0"],
                 ["serve", "8787", "extra"], ["bogus"]):
        code, calls = _run(argv)
        assert code == 2, (argv, code)
        assert calls == [], (argv, calls)


def test_valid_arguments_still_dispatch():
    assert _run(["scan"]) == (0, [("scan", 8, False)])
    assert _run(["scan", "--json", "--limit", "3"]) == (0, [("scan", 3, False)])
    assert _run(["scan", "--sample"]) == (0, [("scan", 8, True)])
    assert _run(["check", "1" * 44]) == (0, [("check", "1" * 44, False)])
    assert _run(["context"]) == (0, [("context", False)])
    assert _run(["context", "--sample"]) == (0, [("context", True)])
    assert _run(["serve", "--sample"])[0] == 2


def test_clean_text_lone_surrogate_and_non_str():
    import json as _json
    from longtail_radar import clean_text
    bad = _json.loads(r'"\ud83dMOON"')
    assert clean_text(bad) == "?MOON"
    clean_text(bad).encode("utf-8")  # must not raise
    assert clean_text("🚀MOON") == "🚀MOON"
    assert clean_text(123) is None and clean_text(None) is None


def test_check_token_sanitizes_symbol_name():
    import json as _json
    sol = cli.solana
    orig_pair, orig_auth, orig_top = sol.dex_pair, sol.mint_authorities, sol.top_holders
    bad = _json.loads(r'"\ud83dMOON"')
    sol.dex_pair = lambda mint: {"baseToken": {"symbol": bad, "name": bad}}
    sol.mint_authorities = lambda mint: {"mint_authority": None,
                                         "freeze_authority": None,
                                         "supply_raw": 1}
    sol.top_holders = lambda mint, supply: {"top10_pct": None,
                                            "largest_holder_pct": None,
                                            "bundle_suspected": None}
    try:
        tok = sol.check_token("1" * 44)
    finally:
        sol.dex_pair, sol.mint_authorities, sol.top_holders = \
            orig_pair, orig_auth, orig_top
    assert tok["symbol"] == "?MOON" and tok["name"] == "?MOON"
    tok["symbol"].encode("utf-8")


def test_utf16_dotenv_does_not_crash_loader():
    import tempfile
    import longtail_radar
    with tempfile.TemporaryDirectory() as d:
        with open(os.path.join(d, ".env"), "wb") as fh:
            fh.write("KEY=value\n".encode("utf-16"))
        cwd = os.getcwd()
        os.chdir(d)
        try:
            longtail_radar._load_dotenv()  # best-effort: must not raise
        finally:
            os.chdir(cwd)


def test_reconfigure_stdio_ascii_stream_prints_emoji():
    buf = io.BytesIO()
    stream = io.TextIOWrapper(buf, encoding="ascii")
    orig_out, orig_err = sys.stdout, sys.stderr
    sys.stdout = sys.stderr = stream
    try:
        cli._reconfigure_stdio()
        print("🧭 — ✗")
        stream.flush()
    finally:
        sys.stdout, sys.stderr = orig_out, orig_err
    assert "🧭 — ✗" in buf.getvalue().decode("utf-8")


def test_sample_mode_is_deterministic_labeled_and_offline():
    from longtail_radar import agent, coingecko
    # Any network entry point exploding proves sample mode never calls it.
    def boom(*a, **k):
        raise AssertionError("network called in sample mode")
    orig = (coingecko._get, agent.solana.latest_solana_mints,
            agent.solana.check_token)
    coingecko._get = agent.solana.latest_solana_mints = boom
    agent.solana.check_token = boom
    try:
        r1, r2 = agent.scan(sample=True), agent.scan(sample=True)
        ctx = coingecko.market_context(sample=True)
        chk = agent.check(r1["results"][0]["token"]["mint"], sample=True)
        try:
            agent.check("1" * 44, sample=True)
            raise SystemExit("non-sample mint must fail in sample mode")
        except ValueError:
            pass
        os.environ["LONGTAIL_SAMPLE"] = "1"
        try:
            assert agent.scan()["summary"] == r1["summary"]
        finally:
            del os.environ["LONGTAIL_SAMPLE"]
    finally:
        (coingecko._get, agent.solana.latest_solana_mints,
         agent.solana.check_token) = orig
    assert r1 == r2  # deterministic
    assert ctx["source"] == "sample" and "SAMPLE" in ctx["note"]
    assert r1["summary"]["sample_tokens"] == r1["summary"]["total"] > 0
    assert all(t["token"]["source"] == "sample" for t in r1["results"])
    assert "SAMPLE" in chk["context"]["note"]


def load_tests(loader, tests, pattern):
    """Make plain test_* functions discoverable by `python3 -m unittest`."""
    import unittest
    suite = unittest.TestSuite()
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            suite.addTest(unittest.FunctionTestCase(fn, description=name))
    return suite
