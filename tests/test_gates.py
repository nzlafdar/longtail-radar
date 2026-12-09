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
         "bundle_suspected": False, "age_minutes": 120, "holders": 2500}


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


def test_sample_tokens_labeled_and_judged():
    assert all(t["source"] == "sample" for t in SAMPLE_TOKENS)
    verdicts = [gates.evaluate(t)["verdict"] for t in SAMPLE_TOKENS]
    assert verdicts == ["NOTE", "REJECT"]


if __name__ == "__main__":
    for name, fn in sorted(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
    print("all gate tests passed")
