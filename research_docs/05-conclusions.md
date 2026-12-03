# 05 — Conclusions

## Track verdicts

### Track 1 — Algo trading / strategy mining

**Verdict: possible, narrowly, and the binding constraint is overfitting — not prediction.**

A defensible evidence base exists for market-neutral, high-turnover, cost-modelled, capacity-limited strategies with pre-registered hypotheses and disclosed trial counts.

It does not exist for directional intraday equity prediction from public bars, or for signals found by search without trial accounting.

**The single most useful test:** with 5 years of data, ~45 configurations is enough to guarantee an apparently excellent Sharpe by chance (Bailey et al. 2014). Sharpe 2.5 over 5 years after 100 trials has a **Deflated Sharpe of 0.90** — it fails at 95%. Any intraday Sharpe above ~1.5 net should be assumed overfit until a DSR with disclosed trial count says otherwise.

### Track 2 — An AI trading live

**Verdict: no peer-reviewed evidence of positive expected intraday P&L net of costs.**

The strongest LLM result in finance (Lopez-Lira & Tang) is a **single-prompt classifier**, not an agent, is **pre-cost**, and decays **6.54 → 1.22** across its own sample.

Every agent paper that has been re-evaluated at scale has failed:
- FINSABER: edge disappears over 20 years / 100+ symbols, **all p > 0.34**
- Profit Mirage: Sharpe decays **51–62%** crossing the training cutoff
- FinAgent: evaluation bug **literally showed the model future prices**

Agent scaffolding (memory, reflection, debate) adds **degrees of freedom without adding information**.

### Why both are structurally hard

Intraday alpha is **rent on speed and inventory risk**. HFT order flow predicts over **<3–4 seconds** (Brogaard et al. 2014); median HFT Sharpe is 1.61, p90 11.14 (Baron et al. 2019). A seconds-to-minutes system is the liquidity provider of last resort to microsecond clocks. That is not a tuning problem.

---

## What a course project should actually claim

The gradeable question is not *"can AI beat the market"* but:

> **"What would it take to know?"**

Two experiments, both runnable on the datasets in `04-track-mapping.md`:

### Experiment 1 — Reproduce the overfitting tax

- Mine a small strategy space on NSE daily, 2020–2023
- Disclose the full trial count
- Evaluate 2024–2026 out-of-sample
- Report Deflated Sharpe

Expected honest result: *"the search itself manufactures the Sharpe."* Demonstrating that on your own data — with your own trial count — is a genuinely strong paper, because it is the Bailey/López de Prado result reproduced at student scale.

### Experiment 2 — Reproduce the leakage finding

- Replay an agent over cached bhavcopy with a hard no-lookahead cut
- Expect underperformance vs buy-and-hold
- Then **loosen the cut** and document exactly where and how much performance appears

That last step is the contribution: it turns "my agent lost money" into "here is the measured value of the information it should not have had," which is the FINSABER / Profit Mirage finding reproduced locally.

---

## Five numbers to carry into the write-up

| # | Number | Source |
|---|---|---|
| 1 | **11.4% vs 17.9%** — highest-turnover quintile vs market, net | Barber & Odean 2000, *JF* |
| 2 | **97% of the 1,551 who survived 300+ days lost money; 3.0% profitable; 0.5% beat a bank teller** — always quoted with the 7.9% survival condition | Chague, De-Losso & Giovannetti 2020 |
| 3 | **<1% of ~450,000 annual Taiwan day traders profited predictably; top 500 +37.9 bps/day net, bottom −28.9** | Barber, Lee, Liu & Odean 2014, *JFM* |
| 4 | **0.40% monthly OOS R², Sharpe 1.35** for the best ML cross-section vs **0.98** for the best 5-minute intraday model after costs | Gu, Kelly & Xiu 2020, *RFS*; Huddleston et al. 2023, *JFE* |
| 5 | **Sharpe 2.5 / 5 years / 100 trials → DSR 0.90**; a new factor needs **t > 3.0** | Bailey & López de Prado 2014, *JPM*; Harvey, Liu & Zhu 2016, *RFS* |

---

## Honest limitations of this dossier

- The Brazil paper is a working paper, not top-journal peer reviewed. Its numbers are widely cited but should be labelled as such.
- Several LLM-agent critiques are arXiv preprints, not journal publications. They are marked **[Strong]** because their methodology is sound and their findings are consistent across independent groups — but they are recent.
- The Lopez-Lira & Tang replication is **confounded** (deprecated model), so "not replicated" ≠ "refuted."
- Data availability changes. Everything marked ✅ was verified on **11 Nov 2026** and should be re-checked before relying on it.
- India has no free delisted-price history, so **every Indian equity backtest in this project carries survivorship bias** unless index-level data is used or a library subscription to CMIE Prowess is available.

## One-line summary

> Track 1 has a real but narrow, capacity-limited, cost- and overfitting-constrained evidence base. Track 2 has an interesting *forecasting* result that is decelerating, and no credible evidence of a profitable agent — with the field's flagship results losing 50–72% of their performance the moment the evaluation crosses the model's training cutoff.
