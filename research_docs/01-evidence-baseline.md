# 01 — Evidence Baseline

## 0. Shared baseline: retail short-horizon trading loses, on average

**[Strong] — applies to both tracks.**

**Barber & Odean (2000, *Journal of Finance* 55(2))** — 66,465 US discount-brokerage households, 1991–1996. Highest-turnover quintile earned **11.4%/yr net** against **17.9%** value-weighted market. Average household: 16.4% net at ~75% annual turnover.

**Odean (1999, *American Economic Review* 89(5))** — 97,483 trades. Stocks investors bought **underperformed the stocks they sold by ~3.3%/yr before costs**. The trades were not merely cost-diluted; they were negatively informed.

**Barber & Odean (2001, *QJE* 116(1))** — men traded 45% more than women, giving up 2.65 vs 1.72 pp/yr.

### The 97% figure — and the two ways it gets misused

**Chague, De-Losso & Giovannetti (2020, SSRN/FGV working paper; not top-journal peer reviewed).**

All 19,646 Brazilians who began day trading mini-Ibovespa futures, 2013–2015:

| Outcome | Count | Share |
|---|---|---|
| Survived past 300 trading days | 1,551 | 7.9% of starters |
| Of those, lost money net of fees | ~1,504 | **97%** |
| Profitable | 47 | 3.0% |
| Beat minimum wage | 17 | 1.1% |
| Beat bank teller's starting salary | 8 | 0.5% |

Average daily net P&L **−US$48.81** (median −US$23.21). Best single trader: **US$310/day with daily σ of US$2,560** → annualised Sharpe ≈ **1.9**. Even the best of 19,646 is not a great risk-adjusted business.

**Misuse A:** "97% of people who try day trading lose." Wrong — it is conditional on surviving 300 days, and only 7.9% did.

**Misuse B:** "So it's just survivorship bias." Also wrong. The paper's actual expected-value claim is that daily net profit is **negative at every point in tenure**, with no improvement as tenure increases (trader fixed effects, 714,637 trader-day observations), and that win rate **declines monotonically** with days traded:

- 1-day traders: 29.8% win rate
- 300+ day traders: 3.0%

That is the roulette signature, not learning. The numbers are also explicitly **optimistic** — they exclude income tax, platform fees, and course costs, and count only flat round-trip days.

**Chague & Giovannetti (2025, *Revista Brasileira de Finanças* 23)** extends to Brazilian cash equities: R$9.9bn gross retail day-trading losses from COVID onset to Dec 2023, ≈R$10.2k per individual, ~100,000 active daily.

---

## TRACK 1 — Systematic / ML strategy mining

### 1.1 Skill exists, at ~1% incidence and extreme concentration

**[Strong] Barber, Lee, Liu & Odean (2014, *Journal of Financial Markets* 18)** — complete Taiwan Stock Exchange record, 3.7bn trades, 1992–2006.

- ~**450,000** individuals day traded in an average year (17% of TSE volume)
- ~20% net profitable in a *given* year
- **fewer than 1%** (≈4,000) profited *predictably*
- Top 500 by prior-year return: **+61.3 bps/day gross, +37.9 bps/day net**
- Bottom group: **−11.5 gross, −28.9 net**
- Note: top traders are aggressive order-placers anticipating moves, **not** liquidity providers

**[Strong] Barber, Lee, Liu, Odean & Zhang (2020, *Review of Asset Pricing Studies* 10(1))**
- Aggregate day-trader return **−7 bps/day gross, −23.9 bps/day net**
- Negative in 14 of 15 years
- **74%** of volume came from traders with a loss history
- **97%** predicted to lose going forward
- Survival at 1/2/3 years: **44% / 24% / 15%**

**[Strong] Seru, Shumway & Stoffman (2010, *RFS* 23(2))** — methodological key. Finnish data: +100 trades buys only **~3.6 bps over 30 days (~30 bps/yr)**, and naive estimates overstate learning **2–4×** because most apparent "learning" is low-ability investors quitting.

### 1.2 What ML actually delivers: monthly cross-section, not intraday

**[Strong] Gu, Kelly & Xiu (2020, *RFS* 33(5))** — the reference point, routinely overstated.

| Metric | Value |
|---|---|
| Best model (NN3) OOS monthly stock-level R² | **0.40%** |
| Value-weighted decile long-short Sharpe | **1.35** |
| Equal-weighted | 2.45 |
| S&P 500 timing Sharpe | 0.77 vs 0.51 buy-and-hold |

Caveats that matter:
1. These are **monthly** rebalancing returns from ~900 characteristics.
2. The edge is concentrated in **small/illiquid** names — Avramov, Cheng & Metzker (2023, *JFQA*) show ML predictability largely **collapses ex-microcaps**.
3. Nothing here is an intraday signal.

### 1.3 Intraday predictability: real, small, capacity-constrained, decaying

**[Strong, modest] Huddleston, Liu & Stentoft (2023, *Journal of Financial Econometrics* 21(2))** — largest 5-minute study. Ensemble-model **Sharpe 0.98 after transaction costs**. Predictability **fell after decimalisation** and concentrates mid-day, in high-volatility/illiquid periods, and in crises. That pattern is the signature of **slow-moving capital** — a capacity-limited, arbitraged-away effect, not a durable law.

**[Strong, honestly reported] Avellaneda & Lee (2010, *Quantitative Finance* 10(7))** — PCA-based market-neutral stat arb: **Sharpe 1.44 (1997–2007)** but only **0.90 (2003–2007)**. ETF-based 1.1 → 1.51 with volume information. Two lessons: the decay is inside the paper, and these are market-neutral, high-turnover, short-and-borrow-dependent strategies — not directional day trading.

**[Contested]** A 2019 *Journal of Forecasting* review of short-horizon directional forecasting found very few qualifying studies, almost none with genuine high-frequency data, and concluded apparent accuracy "does not translate into profitability once realistic transaction costs and data snooping are accounted for."

### 1.4 The overfitting tax — the binding constraint

**[Strong] Bailey, Borwein, López de Prado & Zhu (2014, *Notices of the AMS* 61(5))** — with **5 years of data, ~45 configurations is enough to guarantee an apparently excellent Sharpe** by chance. Derives the Minimum Backtest Length.

**[Strong] Bailey & López de Prado (2014, *JPM* 40(5))** — Deflated Sharpe Ratio. Worked example: **Sharpe 2.5 over 5 years after 100 trials → DSR 0.90**, failing a 95% threshold. Expected max Sharpe with zero skill: ~2.53σ at 100 trials, ~3.26σ at 1,000.

**[Strong] Harvey, Liu & Zhu (2016, *RFS* 29(1))** — 316 published factors; a new factor needs **t > 3.0** (3.9 for 5% FWER); 80–158 of 296 "significant" factors likely false.

### 1.5 Track 1 verdict

A defensible evidence base exists for a **narrow** class: market-neutral, high-turnover, cost-modelled, capacity-limited strategies, with pre-registered hypotheses and disclosed trial counts.

It does **not** exist for:
- directional intraday equity prediction from public bars
- signals found by search without trial accounting
- anything whose headline Sharpe comes from a period the authors also chose

> **Rule of thumb:** every claimed intraday Sharpe above ~1.5 net should be assumed overfit until a DSR with a disclosed trial count says otherwise.

---

## TRACK 2 — An LLM agent trading live

### 2.1 The paper wave, and how thin its evaluations are

| Paper | Evaluation window | Universe |
|---|---|---|
| FinMem (Yu et al. 2023) | 6 months | 5 stocks |
| FinAgent (Zhang et al. 2024) | 6 months | 6 stocks |
| TradingAgents | 3 months | 3 stocks |
| FinCon | 8 months | 8 stocks |
| MarketSenseAI | 1y 3m | 100 stocks |
| TradingGPT (Li et al. 2023) | **none published** | — |
| FinRobot (Yang et al. 2024) | **none published** | — |

**[Marketing]** Any profitability claim from a 3–6 month, 3–6 ticker backtest is a demonstration, not evidence.

### 2.2 The critiques are specific and, in places, damning

**[Strong] FINSABER — Li et al. (2025, arXiv 2505.07078).** Re-tested FinMem and FinAgent over **two decades and 100+ symbols**, using random, momentum- and volatility-based universes. Results:
- LLM advantage **disappears**
- Buy-and-hold and ARIMA often win
- Neither agent produces statistically significant alpha (**all p > 0.34**)

Attributed to survivorship in ticker selection, short windows, and data-snooping.

**[Strong] "Profit Mirage" (arXiv 2510.07920).** Crossing the backbone's pretraining cutoff:
- Sharpe decays **51.5% (QuantAgent) to 62.2% (FinCON)**
- Total return decays **50.2% (TradingAgents) to 71.9% (FinMem)**
- FinMem's predictions changed on **82%** of counterfactual perturbations — reciting, not forecasting

**[Strong] "The Alpha Illusion" (arXiv 2605.16895)** formalises this as *temporal contamination*: leakage need not come from bad timestamps; it lives in the weights.

**[Strong, concrete] FinAgent validation bug.** K-line plots were not disabled during evaluation, so the model was **shown future prices**. Documented in GitHub issue DVantage/FinAgent #1. This is the single most useful cautionary anecdote in the literature.

**[Strong, fairest benchmark] Lopez-Lira & Tang (2023, rev. 2026; SSRN 4412788).** GPT-4 (`gpt-4-0314`, cutoff Sept 2021) scoring headlines from **Oct 2021 – May 2024**, strictly after cutoff:

| Metric | Value |
|---|---|
| Hit rate, non-tradable initial reaction | **90–93%** |
| Hit rate, subsequent drift | **58% / 55%** |
| Drift Sharpe, overnight | 2.97 (pre-cost) |
| Drift Sharpe, intraday | 2.63 (pre-cost) |
| Decay across sample | **6.54 → 3.68 → 2.33 → 1.22** |

The authors report the decay themselves.

**[Contested] The replication.** An independent replication got long-short drift Sharpe **0.91 vs 2.97** — but had to substitute `gpt-3.5-turbo` because `gpt-4-0314` was deprecated, producing ~67% UNKNOWN labels vs 34.7%. **Confounded, not a clean refutation.** The honest statement: *not cleanly replicated, and the model needed to replicate it no longer exists* — itself a reproducibility scandal.

### 2.3 Forecaster vs orchestrator — the distinction that decides everything

Lopez-Lira & Tang is **LLM-as-classifier**: one prompt, one label, one signal. No memory, no tools, no agent loop. It is the strongest LLM result in finance and it is **not an agent paper**.

The agent papers add scaffolding:
- FinMem — layered memory
- FinAgent — reflection
- TradingAgents — bull/bear debate
- FinCon — conceptual consolidation

No paper demonstrates that this scaffolding beats the backbone model's single-shot signal. Several show it performs worse and trades more (FinMem's commission ratio 5–9× FinAgent's). The scaffolding adds **degrees of freedom without adding information**.

**StockAgent** is honest about being a behavioural simulation on anonymised/synthetic data with simplified market mechanics — its own authors state it has "no empirical validation for real-world use." It is routinely cited as if it were a profitability result. It is not.

### 2.4 Track 2 verdict

**[Strong] There is no peer-reviewed evidence that an LLM agent has positive expected intraday P&L net of costs.**

Minimum credible bar for any test:

1. Pre-registered
2. Strictly post-cutoff
3. Full universe including delistings
4. Bar-by-bar replay, decision timestamped **before** the bar
5. Realistic costs and latency
6. **Deflated** Sharpe with the trial count disclosed
