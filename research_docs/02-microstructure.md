# 02 — Why Market Microstructure Works Against Both Tracks

This section explains *why* the evidence above is not a temporary state that better models will fix. It is structural.

## The theoretical frame

**[Strong] Grossman & Stiglitz (1980, *AER* 70(3)).** If prices were perfectly informative, nobody would be paid for gathering information. So an equilibrium degree of inefficiency must exist — and it is **compensation for costly information**. The corollary: as information-gathering gets cheaper and faster, the residual inefficiency shrinks toward the cost of the *fastest* participant.

## The empirical frame

**[Strong] Hendershott, Jones & Menkveld (2011, *JF* 66(1)).** Algorithmic trading causally narrows spreads and reduces adverse selection (NYSE autoquote as instrument).

**[Strong] Brogaard, Hendershott & Riordan (2014, *RFS* 27(8)).** HFT order flow predicts price changes over **less than 3–4 seconds**. That is the horizon where intraday information currently lives.

**[Strong] Baron, Brogaard, Hagströmer & Kirilenko (2019, *JFQA* 54(3)).** HFT firm performance:

| Statistic | Annualised Sharpe |
|---|---|
| Median | **1.61** |
| Mean | 4.16 |
| p90 | **11.14** |
| p10 | −1.47 |

Latency-rank improvements causally raise performance. Menkveld (2013) reports 9.35 for one equity HFT.

## The implication for a slow system

Intraday alpha at these horizons is **rent on speed and inventory risk**. A system whose decision loop runs in seconds to minutes is structurally the **liquidity provider of last resort** to firms with microsecond clocks. It gets filled precisely when informed flow is on the other side — adverse selection is not a modelling error, it is the business model of the counterparty.

This is measurable in the Indian context. Chague et al. document HFT share of trades rising from **11.6% (2012) to 42% (2016)** on the mini-Ibovespa, with individual trader losses rising alongside.

## What this rules out, and what it does not

**Rules out:**
- Competing on speed in any liquid instrument
- Directional intraday prediction from public bars as a durable edge
- An LLM agent "watching the market" and reacting in real time

**Does not rule out:**
- Lower-frequency, cross-sectional edges (days to months) where speed matters less
- Market-neutral statistical arbitrage with genuine cost modelling
- Research *about* the above — which is exactly the course project
- Using speed-dependent literature as the explanation for a negative result

## The honest framing for a write-up

The interesting claim is not "AI is too slow." It is:

> The residual intraday inefficiency is priced as compensation for latency. A participant who cannot supply latency is not competing in that market — they are donating to it. Therefore the correct test of a slow system is not whether it can predict, but whether the *predictable component* survives costs at its own horizon.

That reframing makes a negative result a **finding** rather than a failure, and it is directly testable with the datasets in `03-india-data-feasibility.md`.
