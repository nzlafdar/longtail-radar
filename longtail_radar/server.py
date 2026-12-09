"""Local web dashboard (stdlib http.server only).

  python3 -m longtail_radar.server [port]     # default 8787
Endpoints: / (dashboard), /api/context, /api/scan, /api/check?mint=...
"""
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import agent, coingecko

DASHBOARD = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>LongTail Radar — Solana long-tail risk agent</title>
<style>
body{font-family:system-ui,sans-serif;background:#0b1020;color:#e8ecf8;margin:0;padding:24px}
h1{margin:0 0 4px}.sub{color:#9aa7c7;margin-bottom:20px}
.card{background:#151c33;border:1px solid #26325a;border-radius:12px;padding:16px;margin:12px 0}
.badge{font-weight:700;padding:2px 10px;border-radius:99px}
.PASS{background:#14532d}.NOTE{background:#713f12}.REJECT{background:#7f1d1d}
pre{white-space:pre-wrap;color:#c7d2f0}small{color:#9aa7c7}
input,button{padding:8px 12px;border-radius:8px;border:1px solid #26325a}
button{background:#2563eb;color:#fff;cursor:pointer}
</style></head><body>
<h1>📡 LongTail Radar</h1>
<div class="sub">AI agent for Solana long-tail tokens — CoinGecko market
context + hard on-chain risk gates. Research only, never a buy signal.</div>
<div class="card" id="context">Loading CoinGecko context…</div>
<div class="card"><input id="mint" size="48" placeholder="Solana mint address">
<button onclick="check()">Check token</button>
<button onclick="scan()">Scan newest</button></div>
<div id="out"></div>
<small>Market data by <a href="https://www.coingecko.com" style="color:#93c5fd">
CoinGecko</a> · Pairs by DexScreener · On-chain via public Solana RPC.
Sample data is labeled SAMPLE when live APIs are unavailable.</small>
<script>
const fmt=(n,d=2)=>n==null?'—':'$'+Number(n).toLocaleString(undefined,{maximumFractionDigits:d});
async function ctx(){const c=await(await fetch('/api/context')).json();
 document.getElementById('context').innerHTML=
 `<b>CoinGecko context</b> (${c.source})<br>SOL ${fmt(c.sol_price_usd)}
 (${c.sol_change_24h_pct?.toFixed(2)??'—'}% 24h) · Global mcap
 ${fmt(c.global_market_cap_usd,0)} · BTC dominance
 ${c.btc_dominance_pct?.toFixed(1)??'—'}%<br>Trending:
 ${(c.trending||[]).map(t=>t.symbol).join(', ')||'—'}
 ${c.note?'<br><b>'+c.note+'</b>':''}<br><small>Data by CoinGecko</small>`;}
function render(r){const t=r.token,v=r.verdict;
 return `<div class="card"><span class="badge ${v.verdict}">${v.verdict}</span>
 <b>${t.symbol||'?'}</b> ${t.name||''} <small>${t.mint} · source: ${t.source}</small>
 <br>mcap ${fmt(t.market_cap_usd,0)} · liq ${fmt(t.liquidity_usd,0)} ·
 vol24 ${fmt(t.volume_24h_usd,0)} · top10 ${t.top10_pct?.toFixed(1)??'—'}%
 <pre>${r.explanation}</pre></div>`;}
async function scan(){document.getElementById('out').textContent='Scanning…';
 const d=await(await fetch('/api/scan')).json();
 document.getElementById('out').innerHTML=
  d.results.map(render).join('')+
  (d.errors.length?'<div class="card">'+d.errors.join('<br>')+'</div>':'');}
async function check(){const m=document.getElementById('mint').value.trim();
 if(!m)return;document.getElementById('out').textContent='Checking…';
 const d=await(await fetch('/api/check?mint='+encodeURIComponent(m))).json();
 document.getElementById('out').innerHTML=d.error?
  '<div class="card">'+d.error+'</div>':render(d);}
ctx();scan();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj, default=str).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        u = urlparse(self.path)
        try:
            if u.path == "/":
                body = DASHBOARD.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif u.path == "/api/context":
                self._json(coingecko.market_context())
            elif u.path == "/api/scan":
                self._json(agent.scan())
            elif u.path == "/api/check":
                mint = (parse_qs(u.query).get("mint") or [""])[0]
                if not mint:
                    self._json({"error": "mint query parameter required"}, 400)
                else:
                    self._json(agent.check(mint))
            elif u.path == "/health":
                self._json({"ok": True, "service": "longtail-radar"})
            else:
                self._json({"error": "not found"}, 404)
        except Exception as e:  # noqa: BLE001
            self._json({"error": str(e)}, 500)

    def log_message(self, *args):  # keep console clean
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8787"))
    print(f"LongTail Radar dashboard: http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
