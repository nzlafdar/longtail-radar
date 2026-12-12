# 📡 LongTail Radar

An AI agent that scans Solana **long-tail** meme tokens, enriches them with
**CoinGecko market context**, applies hard on-chain risk gates, and explains
every verdict in plain language.

Built for the Superteam Earn hackathon **"Long Tail: AI Agents with
Coingecko Data"** (CoinGecko). One project, one track.

> Research only. A PASS means "passes the gates, worth watching" — it is
> **never a buy signal** and never a guarantee. Most long-tail tokens die.

## Why this exists

Long-tail Solana tokens are where the 100x stories and the 99% collapses both
live. In our own tracking, tokens that looked exciting in their first hour —
clean contract, revoked authorities, zero insiders — still collapsed 98–99%
within hours. The tells were measurable: 24h volume many times the market
cap (wash trading), concentrated top holders, bundled wallets, and entries
made after the token had already run. LongTail Radar encodes those lessons
as hard gates and refuses to dress a rejection up as a "red flag" footnote:
one failed gate = **REJECT**.

## Quick start (no installs — Python 3.10+ stdlib only)

```bash
cp .env.example .env        # add your CoinGecko API key (optional but recommended)
                            # .env is auto-loaded at startup; real env vars win
python3 -m longtail_radar context          # CoinGecko market context
python3 -m longtail_radar scan             # scan newest Solana tokens
python3 -m longtail_radar check <MINT>     # check one token
python3 -m longtail_radar serve 8787       # web dashboard → http://127.0.0.1:8787
python3 -m unittest discover -s tests -v   # all offline tests (gates, RPC parsing, 429 handling)
```

Example output (`context`, live CoinGecko data):

```
CoinGecko context (source: coingecko)
  SOL $61.31 (+2.40% 24h)
  Trending: SHRUB, BTC, STRK, QTC, STRN, LIT, ENA
  Data by CoinGecko
```

Example verdict shape (`check <MINT>`): every token gets `PASS`, `NOTE`,
or `REJECT` with the failed gates spelled out, e.g. a wash-trading reject:
"24h volume is 4.2x market cap (band 0.2-1.0x) — wash-trading / bot
pattern", framed by the CoinGecko SOL/global context above.

Without a CoinGecko key the app still runs: it tries the public endpoints
and, if they fail or rate-limit, falls back to **clearly labeled sample
data** (`source: "sample"`, "SAMPLE DATA" banner). It never fabricates
live numbers. For a deterministic offline demo, add `--sample` to
`context`/`scan`/`check` (or set `LONGTAIL_SAMPLE=1`): labeled SAMPLE
data, no network calls, same output every run. Example outputs above are
a dated live snapshot; live runs print live numbers.

Optional environment overrides (same names as the companion Analytics
app, so one `.env` works for both): `SOLANA_RPC_URL` points the Solana
RPC checks at your own endpoint, tried first with the public endpoints
kept as fallback; `PORT` sets the dashboard port when `serve` is run
without a port argument (an explicit `serve <port>` argument wins).

## How CoinGecko API is used

CoinGecko is the market-context core — every scan and every token verdict is
framed by it:

| Endpoint | Used for |
|---|---|
| `GET /simple/price?ids=solana&vs_currencies=usd&include_24hr_change=true&include_market_cap=true&include_24hr_vol=true` | SOL price, 24h change, market cap, volume — the macro backdrop quoted in every explanation |
| `GET /global` | Total crypto market cap, 24h volume, BTC dominance, active cryptocurrencies |
| `GET /search/trending` | Trending coins — narrative/meta context next to the long-tail scan |
| `GET /coins/{id}` | Coin detail (price, market cap, ATH, 7d change) via `coingecko.coin_detail()` |

Authentication: `COINGECKO_API_KEY` from the environment, sent as
`x-cg-demo-api-key` (Demo) or `x-cg-pro-api-key` (Analyst/Pro) — configurable
via `COINGECKO_API_KEY_HEADER`, base URL via `COINGECKO_BASE_URL`. Header
and base URL are a pair — Demo uses `x-cg-demo-api-key` +
`https://api.coingecko.com/api/v3`, Analyst/Pro uses `x-cg-pro-api-key` +
`https://pro-api.coingecko.com/api/v3`; changing only one fails auth. The key is
**never** in the repo; see `.env.example`.

**Attribution:** "Data by CoinGecko" is shown in the dashboard context card,
in the page footer, and in every CLI report, wherever CoinGecko data appears.

## Solana integration (read-only)

- **DexScreener API** — newest Solana token profiles (scan candidates),
  pair price / market cap / liquidity / 24h volume / 1h buy-sell counts / pair age / DEX
  (pump.fun bonding curve vs migrated pool).
- **Public Solana RPC** (`api.mainnet-beta.solana.com`, fallback
  `solana-rpc.publicnode.com`) — mint & freeze authority parsed directly
  from the SPL mint account, top-holder concentration and bundle pattern
  from `getTokenLargestAccounts`.
- No wallet, no signing, no trading, no private keys anywhere.

## Risk gates (one failure = REJECT)

- 24h volume must be **0.2–1× market cap** (migrated) or **0.2–5×**
  (pre-migration bonding curve). Above = wash/bot pattern; below = dead.
- **Top-10 holders < 35%**, largest holder ≤ 10%.
- **Mint and freeze authority revoked.**
- **Bundle reject:** 8+ of the top-20 holders with near-identical balances.
- **Pool liquidity ≥ $5,000** — thinner pools cannot be exited cleanly.
- **Not already up >+300% in 24h** (migrated tokens; pre-migration curve exempt) — late entries are where early buyers sell into you.
- **No live distribution:** 1h sells outnumbering buys (≥20 trades) = REJECT — holders exiting into late buyers.
- **Pair age ≥ 10 minutes** — younger pairs don't have judgeable data.
- Holders < 1,000 → **NOTE** tier (observation), not a pass.
- **Fail closed:** unverified mint/freeze authority (never checked ≠
  verified revoked), pair age, holder count, largest-holder
  share, bundle pattern, pool liquidity, 1h buy/sell pressure, or (migrated) 24h price change caps the verdict at NOTE — missing data never produces a PASS.
  Invalid numbers count as unverified too: NaN/Infinity (which Python's
  `json.loads` accepts from an API, and whose comparisons are all False),
  strings, bools, and impossible negatives (e.g. `top10_pct: -5`) cap at
  NOTE instead of slipping through their gate. The mint account itself is
  validated before parsing (SPL Token / Token-2022 owner, initialized,
  COption tags 0/1 only), so a token account or other wrong address can
  never read as "authority verified revoked".
  (Live DexScreener/RPC cannot read holder count, so live checks top
  out at NOTE until that data exists.)

Verdicts: `PASS` (all gates, still not a buy signal) · `NOTE` · `REJECT`,
each with plain-language reasons plus position rules (max 1% of pool
liquidity, stop-loss −25%, exit if not 2x in 4 hours, never hold a
first-hour token overnight).

## Architecture

```
longtail_radar/
  coingecko.py   CoinGecko client (key from env, labeled sample fallback)
  solana.py      DexScreener pairs + public RPC authorities/holders
  gates.py       hard risk gates + plain-language explanations
  agent.py       scan/check orchestration, CoinGecko-framed verdicts
  server.py      stdlib web dashboard + JSON API (/api/context|scan|check)
  __main__.py    CLI agent mode (context / scan / check / serve)
  sample_data.py labeled illustrative data for offline/rate-limited mode
tests/test_gates.py             gate verdicts
tests/test_solana_coingecko.py  mint parsing, bundle detection, 429 retry
tests/test_cli.py               CLI argument validation (fail-fast, offline)
```

## Honest limitations

- Holder **count** is not available from DexScreener/RPC largest-accounts,
  so live checks show it as unverified (NOTE) rather than guessing.
- Top-holder percentages include pool/curve accounts where RPC returns them;
  treat concentration as an upper bound.
- Public RPC, DexScreener, and keyless CoinGecko rate-limit (HTTP 429).
  Retries honor `Retry-After` (capped) with exponential backoff; if only
  some CoinGecko endpoints fail, the live values that did return are kept
  and the missing ones stay null with a "partial context" note. Total
  failure degrades to labeled sample data, never silent invention.
- Gates filter known failure patterns; they cannot make a long-tail token
  safe. Most will still go to zero.

## License

MIT. Market data by [CoinGecko](https://www.coingecko.com).
