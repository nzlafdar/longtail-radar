"""Local web dashboard (stdlib http.server only).

  python3 -m longtail_radar.server [port]     # default 8787
Endpoints: / (dashboard), /api/context, /api/scan, /api/check?mint=...
"""
import json
import os
import sys
import threading
import traceback
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from . import agent, coingecko, solana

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
button:focus-visible,input:focus-visible{outline:2px solid #93c5fd;outline-offset:2px}
.card h2{display:inline;font-size:1em;margin:0}
</style></head><body><main>
<h1><span aria-hidden="true">📡</span> LongTail Radar</h1>
<div class="sub">AI agent for Solana long-tail tokens — CoinGecko market
context + hard on-chain risk gates. Research only, never a buy signal.</div>
<div class="card" id="context" aria-live="polite">Loading CoinGecko context…</div>
<div class="card"><label for="mint">Solana mint address</label>
<input id="mint" size="48" placeholder="Solana mint address">
<button type="button" onclick="check()">Check token</button>
<button type="button" onclick="scan()">Scan newest</button></div>
<div id="out" aria-live="polite"></div>
</main><footer><small>Market data by <a href="https://www.coingecko.com" style="color:#93c5fd">
CoinGecko</a> · Pairs by DexScreener · On-chain via public Solana RPC.
Sample data is labeled SAMPLE when live APIs are unavailable.</small></footer>
<script>
const fmt=(n,d=2)=>n==null?'—':'$'+Number(n).toLocaleString(undefined,{maximumFractionDigits:d});
const esc=s=>String(s??'').replace(/[&<>"']/g,
 c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function ctx(){const c=await(await fetch('/api/context')).json();
 document.getElementById('context').innerHTML=
 `<b>CoinGecko context</b> (${esc(c.source)})<br>SOL ${fmt(c.sol_price_usd)}
 (${c.sol_change_24h_pct?.toFixed(2)??'—'}% 24h) · Global mcap
 ${fmt(c.global_market_cap_usd,0)} · BTC dominance
 ${c.btc_dominance_pct?.toFixed(1)??'—'}%<br>Trending:
 ${(c.trending||[]).map(t=>esc(t.symbol)).join(', ')||'—'}
 ${c.note?'<br><b>'+esc(c.note)+'</b>':''}<br><small>Data by CoinGecko</small>`;}
function render(r){const t=r.token,v=r.verdict;
 return `<div class="card"><span class="badge ${v.verdict}">${v.verdict}</span>
 <h2>${esc(t.symbol||'?')}</h2> ${esc(t.name||'')} <small>${esc(t.mint)} · source: ${esc(t.source)}</small>
 <br>mcap ${fmt(t.market_cap_usd,0)} · liq ${fmt(t.liquidity_usd,0)} ·
 vol24 ${fmt(t.volume_24h_usd,0)} · top10 ${t.top10_pct?.toFixed(1)??'—'}%
 <pre>${esc(r.explanation)}</pre></div>`;}
async function scan(){document.getElementById('out').textContent='Scanning…';
 const d=await(await fetch('/api/scan')).json();
 document.getElementById('out').innerHTML=
  d.results.map(render).join('')+
  (d.errors.length?'<div class="card">'+d.errors.map(esc).join('<br>')+'</div>':'');}
async function check(){const m=document.getElementById('mint').value.trim();
 if(!m)return;document.getElementById('out').textContent='Checking…';
 const d=await(await fetch('/api/check?mint='+encodeURIComponent(m))).json();
 document.getElementById('out').innerHTML=d.error?
  '<div class="card">'+esc(d.error)+'</div>':render(d);}
ctx();scan();
</script></body></html>"""


_CACHE = {}
_CACHE_LOCKS = {}
_CACHE_LOCKS_GUARD = threading.Lock()
CACHE_TTL = 60


def _cached(key, fn):
    """60s single-flight cache per key: refresh/tab spam cannot amplify
    into repeated full scans, and a slow scan no longer blocks context."""
    with _CACHE_LOCKS_GUARD:
        lock = _CACHE_LOCKS.setdefault(key, threading.Lock())
    with lock:
        hit = _CACHE.get(key)
        if hit and time.monotonic() - hit[0] < CACHE_TTL:
            return hit[1]
        value = fn()
        _CACHE[key] = (time.monotonic(), value)
        return value


class Handler(BaseHTTPRequestHandler):
    timeout = 30  # slowloris connections cannot hang a thread forever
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
                self._json(_cached("context", coingecko.market_context))
            elif u.path == "/api/scan":
                self._json(_cached("scan", agent.scan))
            elif u.path == "/api/check":
                mint = (parse_qs(u.query).get("mint") or [""])[0]
                if not mint:
                    self._json({"error": "mint query parameter required"}, 400)
                elif not solana.valid_mint(mint):
                    self._json({"error": "invalid mint: want a base58 "
                                          "Solana address (32-44 chars)"}, 400)
                else:
                    self._json(agent.check(mint))
            elif u.path == "/health":
                self._json({"ok": True, "service": "longtail-radar"})
            else:
                self._json({"error": "not found"}, 404)
        except Exception:  # noqa: BLE001
            traceback.print_exc()  # server-side detail, generic client msg
            self._json({"error": "internal error"}, 500)

    def log_message(self, *args):  # keep console clean
        pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else int(os.environ.get("PORT", "8787"))
    print(f"LongTail Radar dashboard: http://127.0.0.1:{port}")
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
