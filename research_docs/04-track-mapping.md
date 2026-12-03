# 04 — Track-to-Data Mapping

What each track actually needs, what is achievable free, and where the traps are.

---

## Ranked dataset options (zero budget)

| Rank | Dataset | Why | Tradeoff |
|---|---|---|---|
| **1** | **Nifty 50 / Bank Nifty index, 5-min bars, last 60 days (yfinance) + daily 2007+** | Zero survivorship, zero corporate actions, zero symbol mapping; ~4,500 five-min bars per index; deep daily history for regime context | Only 60 days intraday; index not directly tradable; index volume is meaningless |
| **2** | **NSE cash universe, daily 2020–2026, bhavcopy + FII/DII + delivery %** | 1,600+ names, delivery data, T2T filter, cross-sectional strategies, genuinely Indian | Survivorship for delisted names; unadjusted prices need CA handling; no intraday |
| **3** | **BTCUSDT / ETHUSDT 1-min, multi-year (Binance public)** | Years of clean 24/7 intraday, no corporate actions, no licensing ambiguity, free pagination | Not Indian; 24/7 breaks session intuition; exchange-risk narrative |

If the course demands **intraday Indian equities**, the defensible answer is **#1 with #2 as the daily context layer**, stating the 60-day intraday window as a limitation rather than pretending otherwise.

---

## Track 1 — Algo / strategy mining (backtest only)

**Needs:** bars at one granularity, survivorship-aware universe, corporate-action-adjusted prices, ≥2 regime cycles for train/test.

**Minimum viable:** rank **#2** — bhavcopy daily 2020 → 2026, ~6.8 years / ~1,650 trading days.

- Survivorship partially handled by a bhavcopy-union universe
- Corporate actions handled via the CA API, applied on `exDate`, joined on ISIN
- T2T filtered by `SERIES == EQ`
- **Train 2020–2023 / test 2024–2026** is defensible

**Intraday variant:** yfinance 5m × 60 days is ~4,400 bars per name — enough for **one strategy on one instrument**, not enough for cross-sectional intraday mining or walk-forward validation. Rank #1 is honest about this constraint.

**Crypto (rank #3)** is the only free source satisfying Track 1 *and* intraday depth simultaneously. Worth flagging to a supervisor as the strongest methodological choice, at the cost of not being Indian.

---

## Track 2 — LLM / AI agent (paper or event-driven replay)

**Needs:** timestamped, point-in-time snapshots replayable without lookahead; contemporaneous context (news, filings) with publication times; a simulated account.

### Timestamp safety — the critical distinction

| Source | Safe? | Why |
|---|---|---|
| Daily bhavcopy file | ✅ Safe | Dated artefact published that evening; replay as-of its date |
| NSE corporate-actions API | ⚠️ Conditional | `exDate` known in advance, but rows are **revised/backfilled**; querying "today" sees future announcements. Cache snapshots daily |
| yfinance `Adj Close` / `auto_adjust=True` | ❌ **Leaks** | Adjustments **rewrite history**: a 2025 split changes the 2015 series downloaded in 2026. Use `auto_adjust=False` and unadjusted prices for replay |
| yfinance intraday | ⚠️ | Bars revised near session end; the 7/60-day window means old replays cannot be rebuilt |
| Binance klines | ✅ Mostly | Closed candles immutable; the last candle is live and must be excluded |
| FII/DII API | ✅ | Provisional, published same evening; T+1 replay is safe |
| Index membership (Nifty 50) | ❌ **Leaks** | Today's constituents applied to 2022 is classic lookahead; point-in-time membership is a paid/archival problem |
| News / filings | ⚠️ | NSE announcements carry `an_dt`/broadcast timestamps, but attachments get re-uploaded; anything with only "last modified" is unsafe |

### The design that actually works free

**Store the raw bhavcopy + corporate-actions + FII/DII responses once per day, append-only, never re-fetch for history.**

That produces an immutable, replayable corpus. yfinance **cannot** provide this retroactively — the strongest argument for a bhavcopy-first Track 2.

### Paper trading reality check

| Venue | Verdict |
|---|---|
| Alpaca paper | ✅ Free, genuine simulated account — but **US only** |
| Zerodha Kite Connect | ❌ **No paper/simulated mode**; `Personal` tier is free but places real orders ⚠️ |
| FYERS / Dhan / Angel One sandboxes | ⚠️ Unverified |

For an **Indian-market** agent, the practical answer is a **self-built event-driven replay** over cached bhavcopy plus an explicit fill model — not a broker sandbox. This is also methodologically better, since you control slippage and cost assumptions and can state them.

---

## Cross-cutting: what makes either track credible

1. **Pre-register** the hypothesis and the metric before mining
2. **Disclose the trial count** — every configuration tried, not just the winners
3. **Walk-forward**, not a single split; ≥2 regime cycles
4. **Costs**: brokerage, STT, exchange fees, GST, stamp duty, slippage — India's frictions are materially higher than US
5. **Deflated Sharpe** at the end, with the trial count plugged in
6. **Full universe**, including delistings, or an explicit statement of the bias
7. For Track 2: **decision timestamp strictly before the bar**, and a hard cutoff at the model's training date

Skipping any one of these is the standard way these projects produce a false positive.
