"""CLI agent mode.

  python3 -m longtail_radar scan [--json] [--limit N]
  python3 -m longtail_radar check <MINT> [--json]
  python3 -m longtail_radar context [--json]
  python3 -m longtail_radar serve [port]
"""
import json
import sys

from . import agent, coingecko


def _print_context(c):
    print(f"CoinGecko context (source: {c['source']})")
    if c.get("sol_price_usd"):
        print(f"  SOL ${c['sol_price_usd']:,.2f} "
              f"({c.get('sol_change_24h_pct') or 0:+.2f}% 24h)")
    if c.get("trending"):
        print("  Trending:", ", ".join(t["symbol"] or "?" for t in c["trending"]))
    if c.get("note"):
        print(" ", c["note"])
    print("  Data by CoinGecko")


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    argv = [a for a in argv if a != "--json"]
    cmd = argv[0] if argv else "scan"
    if cmd == "serve":
        from .server import main as serve
        sys.argv = [sys.argv[0]] + argv[1:]
        serve()
    elif cmd == "context":
        c = coingecko.market_context()
        print(json.dumps(c, indent=2, default=str) if as_json else "", end="")
        if not as_json:
            _print_context(c)
    elif cmd == "check" and len(argv) > 1:
        r = agent.check(argv[1])
        if as_json:
            print(json.dumps(r, indent=2, default=str))
        else:
            _print_context(r["context"])
            print(r["explanation"])
            print(r["attribution"])
    elif cmd == "scan":
        limit = 8
        if "--limit" in argv:
            limit = int(argv[argv.index("--limit") + 1])
        r = agent.scan(limit=limit)
        if as_json:
            print(json.dumps(r, indent=2, default=str))
        else:
            _print_context(r["context"])
            s = r["summary"]
            print(f"\nScan summary: {s['total']} tokens — "
                  f"{s['PASS']} PASS · {s['NOTE']} NOTE · {s['REJECT']} REJECT"
                  + (f" ({s['sample_tokens']} sample)" if s["sample_tokens"] else ""))
            for item in r["results"]:
                print("\n" + item["explanation"])
            for e in r["errors"]:
                print("!", e)
            print("\n" + r["attribution"])
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
