# Superteam Earn submission draft — Long Tail: AI Agents with Coingecko Data

**Title:** LongTail Radar — Solana long-tail risk agent with CoinGecko context

**One-liner:** An AI agent that scans Solana long-tail meme tokens, frames
every verdict with CoinGecko market context (SOL price, global market,
trending), applies hard on-chain risk gates via public Solana RPC, and
explains PASS / NOTE / REJECT in plain language.

**Description:**
Long-tail Solana tokens produce both the 100x stories and the 99% collapses.
From tracking these tokens daily, the failure tells are measurable before
the collapse: 24h volume many times market cap (wash trading), top-10
holder concentration, bundled wallets with near-identical balances, active
mint/freeze authority, and pairs too young to judge. LongTail Radar encodes
those lessons as hard gates — one failure is a REJECT with a human-readable
reason, not a footnote.

CoinGecko data is the core context layer: every scan and verdict is framed
by SOL price/24h change, global market cap and volume, BTC dominance, and
trending coins from the CoinGecko API (key via environment, Demo or
Analyst/Pro header). Solana integration is read-only: DexScreener pairs plus
public RPC mint/freeze authority and top-holder analysis. No wallet, no
trading, no keys in the repo. If APIs rate-limit, the app degrades to
clearly labeled sample data instead of inventing numbers.

**Tech stack:** Python 3 stdlib only (zero installs), CoinGecko API,
DexScreener API, public Solana JSON-RPC, stdlib HTTP dashboard + CLI agent.

**Links:**
- Live demo: repo (run `python3 -m longtail_radar serve 8787`)
- GitHub repo (public): https://github.com/nzlafdar/longtail-radar
- Demo video (1:53): https://x.com/rdfaa22/status/2130817173312680419

**How Coingecko API is used:** see README section "How Coingecko API is
used" — `/simple/price`, `/global`, `/search/trending`, `/coins/{id}`;
attribution "Data by CoinGecko" shown wherever the data appears.

**Honest note:** PASS means gate-clean and worth watching, never a buy
signal. Most long-tail tokens still go to zero; the agent's job is to say
no clearly and early.
