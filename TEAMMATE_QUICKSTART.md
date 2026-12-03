# Stratminer — Teammate Quickstart & PPT Guide

Everything you need to explore the experiment results and build the presentation is already in this repository (`registry/`, `reports/`, `research_docs/`, and full source code).

> **You do NOT need the 1.5 GB `data/` folder** to browse all 276 trials, equity curves, verification scorecards, Python strategy source code, or agent feedback.

---

## 1. Run the Live Dashboard Locally (2 minutes)

Prerequisites: Python 3.12+ and [`uv`](https://docs.astral.sh/uv/) (`pip install uv` or `curl -LsSf https://astral.sh/uv/install.sh | sh`).

```bash
git clone https://github.com/dnfy502/fe-project-stratminer.git
cd fe-project-stratminer
uv sync
uv run stratminer dashboard --host 127.0.0.1 --port 8787
```

Open **http://127.0.0.1:8787** in your browser.
Use the **experiment dropdown in the top bar** to switch between `exp_02_nse_strict` (default, strict 2019-warmed run) and `exp_01_nse_medium_term` (initial 194-trial exploration).

---

## 2. Story Arc & Headline Numbers for the PPT

### A. Problem & Real-World Indian Market Constraints
- **Universe:** Liquid NSE cash equities (top 300 by median daily turnover ≥ ₹1 crore, `EQ` series), ₹10 lakh initial capital, 2019–2026 daily bhavcopies (`4.73M` rows, `5,441` stitched ISINs).
- **Real data traps solved in ETL (`src/stratminer/ingest/etl.py`):**
  - Unadjusted NSE split/bonus `prev_close` + CDSL face-value split ISIN changes (`IRCTC`, `TATASTEEL`, `EICHERMOT`, `RELIANCE` stitched cleanly across 7+ years).
  - Exact **2026 Indian delivery cost floor** (`23.78 bps` round-trip at ₹1L: `0.1%` STT buy & sell + stamp + NSE/IPFT/SEBI/GST + `₹15.34` flat CDSL DP sell charge) plus Corwin–Schultz spread/impact (`base` & `stress` tiers).
- **Anti-overfitting & leakage firewall:**
  - Every candidate runs inside an isolated `bwrap` + `systemd` sandbox (no network, read-only train data only, AST allowlist).
  - **2-Tier engine:** Fast Numba vectorized screener (Tier 1) → bar-by-bar integer-share event engine (Tier 2) with T+1 settlement, circuit-lock deferral, causality perturbation (corrupting future prices must yield `0.0` diff on past signals), T+2 execution delay, parameter neighbors, top-5%-trade trimming, ONC `N_eff`, Deflated Sharpe Ratio (DSR), and CSCV PBO.
  - **`holdout_2024-01-01_2026-11-30` remains physically isolated & 100% sealed** (`0` holdout runs).

### B. Multi-Agent Research & Key Lessons (Great Slides!)
1. **Experiment 1 (`exp_01_nse_medium_term`, 194 trials across 5 parallel DeepSeek V4.1 islands):**
   - **Caught shadow backtesting early:** One agent tried writing scratch sweep scripts off the registry — caught, cancelled, and hard-blocked so DSR/PBO accounting stayed 100% honest.
   - **Agent caught a real math bug in our own gate:** Island 1 (`trend_defense`) built a passive universe calibration baseline and proved our initial `trim_top_trades` formula treated a 100-stock portfolio as a 1-stock serial sequence (`sqrt(252/avg_holding)`), erasing diversification. Fixed to portfolio-level daily PnL trimming.
   - **Visual audit caught a classic Sharpe illusion:** `fuse_v3_rp_lo` scored `2.24` Base Sharpe (`2.00` Stress) on `exp_01`, **but** inspecting the equity curve revealed its low-vol sleeve (`ramp20`) sat in **100% cash for 60% of the 4 years** via a brittle `vol_20d <= 1.2%/day` cap and made most gains in 9 months of 2023 Q2–Q4 — AND all `exp_01` strategies skipped the March 2020 COVID crash during 2020 warm-up!
   - **Upward Agent Feedback Channel (`Agent Feedback & Suggestions` panel on the dashboard):** Agents log bugs, gate diagnoses, cost findings (e.g., flat ₹15.34 DP fee punishing 40+ stock books at ₹10L), and feature requests straight to the UI.

2. **Experiment 2 (`exp_02_nse_strict`, 82 trials, 44 Tier-2 verified — honest & crash-tested!):**
   - Backfilled **2019 NSE warm-up (`244/244` days)** so every strategy enters `2020-01-01` fully warmed up and **faces the March 2020 COVID crash head-on**.
   - Added strict anti-gaming gates: **`min_exposure >= 55%`**, **`temporal_stability`** (dominant year `<= 65%`, `>= 75%` positive years), and **cluster-deduplicated PBO (`pbo_mode: dedup`)**, plus `--rebalance-deadband` and `signal-compare`.

### C. Top Verified Strategies to Highlight (`exp_02_nse_strict`, `2020–2023` incl. COVID!)

| Strategy | Island | Base Sh | Stress Sh | Trim Sh | Base CAGR | MaxDD (COVID) | Turnover | Exposure | Years (`20 / 21 / 22 / 23`) |
|---|---|---:|---:|---:|---:|---:|---:|---:|---|
| **`mf_acc_h90`** (`t1-mf_acc_h90-809d3d8594b0`) | `exp2_multi_factor` | **1.68** | **1.56** | **0.80** ✅ | **+23.7%** | **−23.2%** | **2.14×** | **78%** | `+21.5 / +51.8 / +0.7 / +26.2%` |
| **`mf_acc_trend_v1`** (`t1-mf_acc_trend_v1-b510bbc894b7`) | `exp2_multi_factor` | **1.67** | **1.55** | **0.74** ✅ | **+24.7%** | **−22.0%** | **2.14×** | **78%** | `+18.1 / +55.6 / +0.2 / +31.5%` |
| **`deliv_softflow_m12`** (`t1-deliv_softflow_m12-3fdc784625ee`) *(10/10 FULL PASS)* | `exp2_deliv_flow` | **1.47** | **1.30** | **0.67** ✅ | **+31.0%** | −32.2% | 3.57× | **96%** | `+27.8 / +29.4 / +17.0 / +52.7%` |
| *Nifty 50 Benchmark (2020–2023)* | — | 0.76 | — | — | ~15.6% | −38.4% | — | 100% | — |

- **Where to click in the dashboard:** Select **`exp_02_nse_strict`** in the top bar → click **`T2 Base Sharpe`** header to sort descending → click `mf_acc_h90` or `deliv_softflow_m12` → scroll down for Cost Sensitivity, Trimmed Trades, Year/Regime Breakdown, Gate Checklist, and full Python source code!

---

## 3. Research Notes Included (`research_docs/`)
- `01-evidence-baseline.md` .. `05-conclusions.md` — Literature & empirical foundation
- `07-track1-mining-platform-research.md` — Track 1 architecture, Indian cost model & statistical guardrails
- `06-track2-fake-internet-research.md` — Parked Track 2 design (temporal replay LLM agent)
