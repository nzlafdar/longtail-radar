"""CLI agent mode.

  python3 -m longtail_radar scan [--json] [--limit N] [--sample]
  python3 -m longtail_radar check <MINT> [--json] [--sample]
  python3 -m longtail_radar context [--json] [--sample]
  --sample (or LONGTAIL_SAMPLE=1): deterministic SAMPLE data, no network
  python3 -m longtail_radar serve [port]                (port: 1-65535)
"""
import json
import math
import sys

from . import agent, coingecko, solana


def _print_context(c):
    print(f"CoinGecko context (source: {c['source']})")
    sol = c.get("sol_price_usd")
    if isinstance(sol, (int, float)) and not isinstance(sol, bool) \
            and math.isfinite(sol) and sol > 0:
        change = c.get("sol_change_24h_pct")
        if not (isinstance(change, (int, float))
                and not isinstance(change, bool) and math.isfinite(change)):
            change = 0
        print(f"  SOL ${sol:,.2f} ({change:+.2f}% 24h)")
    if c.get("trending"):
        print("  Trending:", ", ".join(t["symbol"] or "?" for t in c["trending"]))
    if c.get("note"):
        print(" ", c["note"])
    print("  Data by CoinGecko")


def _usage_error(message):
    # Fail fast with usage, before any network call: a typo'd flag or a
    # missing --limit value used to crash with a traceback (or, worse,
    # silently run a live scan the user did not ask for).
    print(f"error: {message}\n{__doc__}", file=sys.stderr)
    return 2


def _parse_int(value, lo, hi):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if lo <= number <= hi else None


def _reconfigure_stdio():
    # Own output has emoji/em-dashes; a non-UTF8 terminal/redirect
    # (cp1252/ascii) must not crash print at the end of a run.
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv=None):
    _reconfigure_stdio()
    argv = list(sys.argv[1:] if argv is None else argv)
    as_json = "--json" in argv
    sample = "--sample" in argv
    argv = [a for a in argv if a not in ("--json", "--sample")]
    cmd = argv[0] if argv else "scan"
    args = argv[1:]
    if cmd == "serve":
        if as_json or sample or len(args) > 1:
            return _usage_error("serve takes at most one port argument")
        if args and _parse_int(args[0], 1, 65535) is None:
            return _usage_error(f"invalid port: {args[0]!r} (want 1-65535)")
        from .server import main as serve
        sys.argv = [sys.argv[0]] + args
        serve()
    elif cmd == "context":
        if args:
            return _usage_error("context takes no arguments")
        c = coingecko.market_context(sample=sample)
        print(json.dumps(c, indent=2, default=str) if as_json else "", end="")
        if not as_json:
            _print_context(c)
    elif cmd == "check":
        if len(args) != 1 or args[0].startswith("-"):
            return _usage_error("check needs exactly one <MINT> argument")
        if not solana.valid_mint(args[0]):
            return _usage_error("invalid mint: want a base58 Solana "
                                "address (32-44 chars)")
        try:
            r = agent.check(args[0], sample=sample)
        except Exception as e:  # noqa: BLE001 - clean CLI error, no traceback
            if as_json:
                print(json.dumps({"error": str(e)}))
            print(f"error: {e}", file=sys.stderr)
            return 1
        if as_json:
            print(json.dumps(r, indent=2, default=str))
        else:
            _print_context(r["context"])
            print(r["explanation"])
            print(r["attribution"])
    elif cmd == "scan":
        limit = 8
        if args:
            if len(args) != 2 or args[0] != "--limit":
                return _usage_error("scan only accepts [--limit N]")
            limit = _parse_int(args[1], 1, 50)
            if limit is None:
                return _usage_error(
                    f"invalid --limit: {args[1]!r} (want an integer 1-50)")
        try:
            r = agent.scan(limit=limit, sample=sample)
        except Exception as e:  # noqa: BLE001
            if as_json:
                print(json.dumps({"error": str(e)}))
            print(f"error: {e}", file=sys.stderr)
            return 1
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
        return _usage_error(f"unknown command: {cmd!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
