# Demo video script (max 3 minutes)

Status: recorded and posted — `demo/longtail-radar-demo.mp4`, 1:53,
public link https://x.com/rdfaa22/status/2130817173312680419 (also in
SUBMISSION.md). Script below is the original shot list; its section
timings are targets summing to 2:45, while the recorded cut is 1:53,
so they are not the final video's timestamps. Re-record only if
numbers must be refreshed.

Record screen + voice. Indonesian narration, English captions (burn in or
upload captions). Keep total ≤ 2:45.

## 0:00–0:20 — Hook
- **Screen:** dashboard title, context card loading.
- **ID:** "Koin long-tail Solana bisa 100x, tapi kebanyakan runtuh 99% dalam
  hitungan jam. LongTail Radar adalah agen AI yang menyaringnya dengan data
  CoinGecko dan gate risiko on-chain."
- **EN caption:** "Solana long-tail tokens can 100x — most collapse 99% in
  hours. LongTail Radar screens them with CoinGecko data + on-chain gates."

## 0:20–0:50 — CoinGecko context core
- **Screen:** zoom context card: SOL price, global mcap, BTC dominance,
  trending. Show `.env.example` (no real key).
- **ID:** "Setiap verdict dibingkai konteks pasar CoinGecko: harga SOL,
  market cap global, dominasi BTC, dan koin trending — lewat API key dari
  environment, tidak pernah di repo."
- **EN:** "Every verdict is framed by CoinGecko context: SOL price, global
  market cap, BTC dominance, trending coins. Key lives in env, never in repo."

## 0:50–1:40 — Live scan
- **Screen:** click "Scan newest". Scroll verdicts: REJECT cards with reasons
  (wash volume, top-10, bundle), any NOTE/PASS.
- **ID:** "Agen memindai token Solana terbaru dari DexScreener, lalu cek
  mint/freeze authority dan konsentrasi holder langsung via RPC Solana.
  Satu gate gagal: REJECT, dengan alasan bahasa manusia."
- **EN:** "The agent scans newest Solana tokens, checks mint/freeze
  authority and holder concentration via Solana RPC. One failed gate = REJECT,
  explained in plain language."

## 1:40–2:15 — Single-token check + CLI
- **Screen:** paste a mint, Check. Then terminal:
  `python3 -m longtail_radar check <MINT>`.
- **ID:** "Bisa juga cek satu kontrak, dari dashboard atau CLI. PASS bukan
  sinyal beli — cuma lolos gate, tetap riset."
- **EN:** "Check any mint from the dashboard or CLI. PASS is not a buy
  signal — just gate-clean research."

## 2:15–2:45 — Honesty + close
- **Screen:** sample-data banner (run without key) + README limitations.
- **ID:** "Kalau API kena rate limit, aplikasi menampilkan data SAMPLE
  berlabel jelas — tidak mengarang angka. Data pasar oleh CoinGecko."
- **EN:** "If APIs rate-limit, it shows clearly labeled SAMPLE data — never
  invented numbers. Market data by CoinGecko."
