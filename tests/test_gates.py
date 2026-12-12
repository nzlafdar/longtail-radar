"""Gate + sample-data tests. Run: python3 -m pytest tests/ -q
or without pytest: python3 tests/test_gates.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from longtail_radar import gates  # noqa: E402
from longtail_radar.sample_data import SAMPLE_TOKENS  # noqa: E402

CLEAN = {"symbol": "OK", "market_cap_usd": 100000, "volume_24h_usd": 50000,
         "pre_migration": False, "top10_pct": 20.0, "largest_holder_pct": 5.0,
         "mint_authority": None, "freeze_authority": None,
         "bundle_suspected": False, "age_minutes": 120, "holders": 2500,
         "liquidity_usd": 20000, "price_change_24h_pct": 80.0,
         "buys_1h": 120, "sells_1h": 70}


def test_clean_passes():
    assert gates.evaluate(CLEAN)["verdict"] == "PASS"


def test_wash_volume_rejected():
    t = dict(CLEAN, volume_24h_usd=900000)
    v = gates.evaluate(t)
    assert v["verdict"] == "REJECT" and any("wash" in r for r in v["reasons"])


def test_pre_migration_band_wider():
    t = dict(CLEAN, pre_migration=True, volume_24h_usd=300000)  # 3x: ok on curve
    assert gates.evaluate(t)["verdict"] == "PASS"
    t2 = dict(CLEAN, volume_24h_usd=300000)  # 3x migrated: reject
    assert gates.evaluate(t2)["verdict"] == "REJECT"


def test_mint_authority_and_bundle_and_top10_rejected():
    assert gates.evaluate(dict(CLEAN, mint_authority="X"))["verdict"] == "REJECT"
    assert gates.evaluate(dict(CLEAN, bundle_suspected=True))["verdict"] == "REJECT"
    assert gates.evaluate(dict(CLEAN, top10_pct=61.0))["verdict"] == "REJECT"


def test_young_and_few_holders():
    assert gates.evaluate(dict(CLEAN, age_minutes=3))["verdict"] == "REJECT"
    assert gates.evaluate(dict(CLEAN, holders=300))["verdict"] == "NOTE"


def test_unverified_age_or_holders_never_passes():
    # Fail closed: missing data caps the verdict at NOTE, never PASS.
    for field in ("age_minutes", "holders", "largest_holder_pct"):
        v = gates.evaluate(dict(CLEAN, **{field: None}))
        assert v["verdict"] == "NOTE", (field, v)
        assert any("unverified" in n for n in v["notes"])


def test_thin_liquidity_rejected():
    v = gates.evaluate(dict(CLEAN, liquidity_usd=900))
    assert v["verdict"] == "REJECT" and any("liquidity" in r for r in v["reasons"])


def test_unverified_liquidity_or_bundle_never_passes():
    for field in ("liquidity_usd", "bundle_suspected", "top10_pct"):
        v = gates.evaluate(dict(CLEAN, **{field: None}))
        assert v["verdict"] == "NOTE", (field, v)
        assert any("unverified" in n for n in v["notes"])


def test_late_entry_rise_rejected_migrated_only():
    v = gates.evaluate(dict(CLEAN, price_change_24h_pct=450.0))
    assert v["verdict"] == "REJECT" and any("late entry" in r for r in v["reasons"])
    # Exactly +300% is not over the limit; pre-migration curve is exempt.
    assert gates.evaluate(dict(CLEAN, price_change_24h_pct=300.0))["verdict"] == "PASS"
    assert gates.evaluate(dict(CLEAN, pre_migration=True,
                               price_change_24h_pct=900.0))["verdict"] == "PASS"


def test_unverified_rise_never_passes_migrated():
    v = gates.evaluate(dict(CLEAN, price_change_24h_pct=None))
    assert v["verdict"] == "NOTE"
    assert any("price change unverified" in n for n in v["notes"])


def test_sell_pressure_dominating_rejected():
    v = gates.evaluate(dict(CLEAN, buys_1h=30, sells_1h=55))
    assert v["verdict"] == "REJECT" and any("Sell pressure" in r for r in v["reasons"])
    # Equal buys/sells is not distribution; thin sample only caps at NOTE.
    assert gates.evaluate(dict(CLEAN, buys_1h=40, sells_1h=40))["verdict"] == "PASS"
    assert gates.evaluate(dict(CLEAN, buys_1h=3, sells_1h=9))["verdict"] == "NOTE"


def test_unverified_buy_sell_never_passes():
    for field in ("buys_1h", "sells_1h"):
        v = gates.evaluate(dict(CLEAN, **{field: None}))
        assert v["verdict"] == "NOTE", (field, v)
        assert any("buy/sell pressure unverified" in n for n in v["notes"])


def test_parse_txns_from_dexscreener_pair():
    from longtail_radar import solana
    pair = {"txns": {"h1": {"buys": 64, "sells": 40}, "h24": {"buys": 9, "sells": 9}}}
    assert solana.parse_txns(pair) == {"buys_1h": 64, "sells_1h": 40}
    assert solana.parse_txns({}) == {"buys_1h": None, "sells_1h": None}
    assert solana.parse_txns({"txns": {"h1": {"buys": "x"}}}) == {
        "buys_1h": None, "sells_1h": None}


def test_sample_tokens_labeled_and_judged():
    assert all(t["source"] == "sample" for t in SAMPLE_TOKENS)
    verdicts = [gates.evaluate(t)["verdict"] for t in SAMPLE_TOKENS]
    assert verdicts == ["NOTE", "REJECT"]


def test_scan_summary_counts_verdicts_and_samples():
    from longtail_radar import agent
    results = [{"token": t, "verdict": gates.evaluate(t)} for t in SAMPLE_TOKENS]
    results.append({"token": dict(CLEAN, source="live"),
                    "verdict": gates.evaluate(CLEAN)})
    s = agent.summarize(results)
    assert s == {"total": 3, "PASS": 1, "NOTE": 1, "REJECT": 1,
                 "sample_tokens": 2}


def test_unchecked_authority_never_passes():
    # None = verified revoked; missing key = never checked -> NOTE.
    for field in ("mint_authority", "freeze_authority"):
        t = {k: v for k, v in CLEAN.items() if k != field}
        v = gates.evaluate(t)
        assert v["verdict"] == "NOTE", (field, v)
        assert any("unverified" in n for n in v["notes"])
    assert gates.evaluate(CLEAN)["verdict"] == "PASS"  # None stays revoked


def test_unverified_mcap_or_volume_never_passes_or_false_rejects():
    # Missing DexScreener data = NOTE (fail closed), not "dead" REJECT;
    # verified zero volume is still a dead-token REJECT.
    for field in ("market_cap_usd", "volume_24h_usd"):
        v = gates.evaluate(dict(CLEAN, **{field: None}))
        assert v["verdict"] == "NOTE", (field, v)
        assert any("unverified" in n for n in v["notes"])
    assert gates.evaluate(dict(CLEAN, volume_24h_usd=0))["verdict"] == "REJECT"


def test_invalid_numeric_values_never_pass():
    # NaN comparisons are all False, so NaN used to slip through every gate
    # to a PASS (and json.loads accepts bare NaN/Infinity from an API).
    # Non-finite, non-numeric, and bool values are unverified -> NOTE.
    fields = ("market_cap_usd", "volume_24h_usd", "top10_pct",
              "largest_holder_pct", "liquidity_usd", "age_minutes",
              "price_change_24h_pct", "buys_1h", "sells_1h", "holders")
    for field in fields:
        for bad in (float("nan"), float("inf"), float("-inf"), "123", True):
            v = gates.evaluate(dict(CLEAN, **{field: bad}))
            assert v["verdict"] == "NOTE", (field, bad, v)
    assert gates.evaluate(CLEAN)["verdict"] == "PASS"  # real numbers unaffected


def test_impossible_negative_values_never_pass():
    # Negative percentages/counts are impossible data, not clean data.
    for field in ("top10_pct", "largest_holder_pct", "buys_1h",
                  "sells_1h", "holders"):
        v = gates.evaluate(dict(CLEAN, **{field: -5}))
        assert v["verdict"] == "NOTE", (field, v)
    # Negatives that already rejected still reject (no gate softened).
    assert gates.evaluate(dict(CLEAN, liquidity_usd=-1))["verdict"] == "REJECT"
    assert gates.evaluate(dict(CLEAN, age_minutes=-1))["verdict"] == "REJECT"
    assert gates.evaluate(dict(CLEAN, market_cap_usd=-1))["verdict"] == "REJECT"


def test_empty_authority_is_not_verified_revoked():
    # Only None (parsed from the mint account) means revoked; "" / False
    # used to read as revoked and PASS.
    for field in ("mint_authority", "freeze_authority"):
        for bad in ("", False, 0):
            v = gates.evaluate(dict(CLEAN, **{field: bad}))
            assert v["verdict"] == "NOTE", (field, bad, v)
            assert any("unverified" in n for n in v["notes"])


def test_explain_sol_context_validation():
    v = gates.evaluate(CLEAN)
    for bad in ("150", float("nan"), float("inf"), -5, True, None, 0):
        out = gates.explain(CLEAN, v, {"sol_price_usd": bad})
        assert "CoinGecko context unavailable" in out, bad
        assert "$nan" not in out and "$inf" not in out
    out = gates.explain(CLEAN, v, {"sol_price_usd": 150.0})
    assert "SOL is $150.00 (CoinGecko)" in out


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
    print("all gate tests passed")
