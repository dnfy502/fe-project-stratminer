# 07 — Track 1: Strategy Mining Platform Research

Compiled **1 Dec 2026** for Track 1 (systematic / ML / LLM-assisted strategy mining) under the project constraints: **zero budget, India-based (NSE cash equities primary; Nifty index & crypto optional secondary), backtests only, no real capital.**

Directly supports **Experiment 1** in `05-conclusions.md`: reproducing the overfitting tax on NSE daily equities (2020–2023 train, 2024–2026 out-of-sample) with full trial accounting, realistic Indian transaction costs, and Deflated Sharpe Ratio / PBO reporting.

**Verification & evidence conventions (matching `README.md`):**
- `✅` — verified against primary documentation / official fee schedules / web sources on **1 Dec 2026** (or empirically tested in `03-india-data-feasibility.md` on 11 Nov 2026, cited explicitly)
- `⚠️` — secondary source, inference, or local host detail not executed in this read-only research pass
- **[Strong]** / **[Contested]** / **[Marketing]** — evidence tiers for academic and benchmark claims

---

## 1. Data Layer & Local Storage Architecture (India Zero-Budget)

### 1.1 Dataset scale reality check

Before picking storage, size the actual problem:

| Dataset | Dimensions | Raw CSV / API Size | Parquet (Zstd) Size | Fits in RAM? |
|---|---|---|---|---|
| **NSE Daily Cash Panel (2020–2026)** | ~2,750 symbols × ~1,700 trading days ≈ **4.5M rows** (~18 cols) | ~400–600 MB | **~50–90 MB** | Easily (< 500 MB Arrow) |
| **NSE F&O Daily Panel (2024–2026 UDiFF)** | ~40k–80k contracts/day × ~700 days ≈ **35–50M rows** | ~5–8 GB | **~400–800 MB** | Easily via lazy scan |
| **Nifty 50 / Bank Nifty 5m (60 days)** | 2 indices × ~4,500 bars ≈ **9k rows** | < 1 MB | **< 200 KB** | Trivial |
| **Binance BTCUSDT/ETHUSDT 1m (2017–2026)** | 2 symbols × ~4.9M bars ≈ **9.8M rows** | ~800 MB | **~120–180 MB** | Easily |

A single Linux workstation with 8–16 GB RAM holds the entire 7-year NSE daily equity universe in memory with zero distributed infrastructure. Storage choice should optimize for **zero-copy analytical speed, append-only reproducibility, and low engineering overhead** — not big-data scale.

### 1.2 Storage & query stack comparison

| Stack | Storage Layout | Best Workload | Tradeoffs for NSE Panel & Strategy Mining | Verdict |
|---|---|---|---|---|
| **Parquet + DuckDB** | Columnar files on disk + vectorized SQL OLAP engine | Cross-sectional SQL joins, universe filtering, point-in-time `ASOF JOIN`, out-of-core scans directly over Hive-partitioned Parquet | Zero daemon, single Python wheel (`duckdb`), reads Parquet with predicate/projection pushdown, spills cleanly to disk if intraday/F&O grows beyond RAM ✅. Parquet files are immutable — daily updates append new date partitions rather than mutating rows. | **Primary analytical query & ingestion layer** |
| **Parquet + Polars** | Columnar files on disk + multithreaded Apache Arrow DataFrame engine | Rolling time-series features (`rolling_*`, `ewm`, `shift().over("isin")`), cross-sectional ranks, fast wide-matrix pivoting for vectorized backtests | Fastest CPU-bound feature engineering in Python ✅; clean lazy expression graph (`LazyFrame`) avoids lookahead typos better than pandas chained indexing. Zero-copy Arrow interchange with DuckDB (`conn.sql(...).pl()`). | **Primary feature engineering & matrix layer** |
| **SQLite** | Row-oriented B-Tree monolithic `.db` file | Transactional metadata, append-only logs, single-row lookups | Poor for multi-million-row panel scans (row layout reads unused columns, 4–10× larger on disk than Parquet, slow rolling windows) ✅. **Ideal** for the append-only **Trial Registry** and ingestion audit log (ACID transactions, WAL mode, zero setup). | **Use strictly for Trial Registry & metadata — NOT market bars** |
| **ArcticDB** | Columnar segment/version store (LMDB local / S3) | Institutional symbol-segmented time-series versioning and high-frequency incremental appends | Purpose-built for quant desks (Man Group) with native point-in-time versioning ✅, but adds an opaque binary storage format, extra operational complexity, and weaker ad-hoc cross-sectional SQL than DuckDB+Parquet. Overkill for a ~70 MB Parquet daily panel. | **Skip for coursework** (revisit only if scaling to multi-year tick/L2 data) |

**Recommended hybrid:**
- **Market Data Lake:** Hive-partitioned **Apache Parquet** (Zstd compressed), queried via **DuckDB** (SQL, `ASOF JOIN`, audit checks) and transformed into feature/return tensors via **Polars** (Arrow zero-copy).
- **Operational Metadata & Trial Registry:** **SQLite** (WAL mode, append-only tables with foreign keys and integrity constraints).

### 1.3 Open-source Python libraries for NSE data (2026 status)

NSE's cutover to the **UDiFF (Unified Distilled File Format)** standard on **8 July 2024** broke every scraper hard-coded to legacy `cmDDMONYYYYbhav.csv.zip` URLs ✅. In addition, NSE's Akamai WAF enforces browser-like headers, cookie warm-up on `https://www.nseindia.com`, and rejects `HEAD` requests on legacy archives (verified 503 in `03-india-data-feasibility.md` ✅).

| Library / Approach | 2026 Maintenance & UDiFF Status | Strengths | Failure Modes / Risks | Recommendation |
|---|---|---|---|---|
| **Direct NSE Archive Downloader (`httpx`/`requests`)** | **Fully working** ✅ (`nsearchives.nseindia.com` URLs verified 11 Nov 2026 in `03-india-data-feasibility.md` and confirmed 1 Dec 2026) | Zero third-party breakage; full control over rate limiting (~1 req/s), retries, raw archival, and date validation; works for both `sec_bhavdata_full` (2020+) and UDiFF `BhavCopy_NSE_CM` (2024+). | Must handle leading whitespace in headers, `-` null placeholders, holiday 404s (or occasional prior-day fallback), and session cookies for `/api/*` JSON endpoints. | **Primary choice** — ~150 lines of clean Python, zero upstream breakage |
| **`nselib`** | **Actively maintained** ✅ (updated for UDiFF `bhav_copy_equities`, `bhav_copy_with_delivery`, `bhav_copy_sme`) | Convenient wrappers for common NSE reports and indices. | Thin wrapper over NSE URLs; breaks whenever NSE tweaks paths until maintainers release a patch; does not archive raw payloads cleanly for point-in-time replay. | Acceptable as convenience helper, not as sole ingestion foundation |
| **`nse` (`BennyThadikaran/NseIndiaApi`) & `bse` (`BseIndiaApi`)** | **Actively maintained** ✅ (UDiFF-aware, automatic cookie/session rotation & backoff) | Cleanest community clients for NSE JSON endpoints (`actions()` for corporate actions) and BSE cross-verification. | Unofficial wrapper; subject to NSE Akamai TLS/cookie changes. | **Best optional helper** specifically for Corporate Actions API & BSE cross-checks |
| **`jugaad-data`** | **Patched for UDiFF (`v0.32+`)** ✅ after July 2024 breakage (GitHub Issue #81), slower release cadence ⚠️ | Familiar CLI & historical helpers. | Legacy versions break hard; older tutorials point to defunct URLs; less active than `NseIndiaApi`/`nselib`. | Avoid for new builds |
| **`nsepython`** | **Erratic / frequent upstream breakage** ⚠️ | Large community forum (Unofficed), broad endpoint coverage. | Repeated downtime when NSE shifts backend JSON schemas or cookie rules; mixes scraping heuristics with pandas globals. | Avoid for reproducible research pipelines |
| **`yfinance`** | **Working (`1.2.0` verified 11 Nov 2026)** ✅ | Only free multi-decade index daily (`^NSEI`, `^INDIAVIX`) and 60-day 5m index bars. | **Fatal for equity panels:** deletes delisted tickers (`MINDTREE.NS`, `HDFC.NS`), breaks on renames (`MCDOWELL-N.NS` → 404), silently throttles valid tickers with fake "delisted" errors, and retroactively rewrites `Adj Close`. | **Restrict strictly to Nifty/VIX daily & 60d 5m index series** (`auto_adjust=False`) |

### 1.4 India-specific data engineering pipeline

Four exchange-specific traps silently corrupt naive NSE equity backtests. The ingestion layer must resolve all four deterministically before any strategy touches the data:

#### A. Reconciling schemas & building an ISIN-keyed Security Master
A critical schema gap exists between NSE's two daily cash files ✅:
- **`sec_bhavdata_full_DDMMYYYY.csv`** (2020–today): contains **15 columns** (`SYMBOL`, `SERIES`, `DATE1`, `PREV_CLOSE`, `OPEN_PRICE`, `HIGH_PRICE`, `LOW_PRICE`, `LAST_PRICE`, `CLOSE_PRICE`, `AVG_PRICE`, `TTL_TRD_QNTY`, `TURNOVER_LACS`, `NO_OF_TRADES`, `DELIV_QTY`, `DELIV_PER`) — carries delivery stats, **but lacks `ISIN`** ✅.
- **UDiFF CM Bhavcopy** (`BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip`, 2024–today): carries ~34 columns including **`ISIN`**, `TckrSymb`, `SctySrs`, `TradDt`, `OpnPric`, `HghPric`, `LwPric`, `ClsPric`, `LastPric`, `PrvsClsgPric`, `TtlTradgVol`, `TtlTrfVal` — **carries `ISIN`, lacks delivery %** ✅.
- **Legacy CM Bhavcopy** (`cmDDMONYYYYbhav.csv.zip`, pre-Jul 2024): **also carried `ISIN`** (`ISIN` column), enabling historical `(DATE, SYMBOL, SERIES) → ISIN` mapping back to 2020 ⚠️ (verify exact archive availability for 2020–2023 during Phase 1 ingestion; 2019 GET 200 was verified in `03-india-data-feasibility.md` ✅).

**Canonical ingestion rules:**
1. Strip whitespace from every CSV header and string field (`col.strip()`), convert `"-"` in `DELIV_QTY`/`DELIV_PER` to `NULL`, and assert `row_date == requested_date` (defends against NSE holiday prior-day fallback ✅).
2. Join `sec_bhavdata_full` with the matching day's ISIN-bearing bhavcopy (`cmDDMONYYYYbhav` pre-2024; UDiFF `BhavCopy_NSE_CM` 2024+) on `(trade_date, symbol, series)` to produce one canonical daily table keyed by **`(trade_date, isin)`**.
3. Maintain a **`security_master.parquet`** table indexed by `isin` tracking `symbol_history` (effective date ranges — cleanly stitching renames like `MCDOWELL-N` → `UNITDSPR`), `first_seen_date`, `last_seen_date` (captures delistings within the 2020–2026 window), and `series_history`.
4. **Survivorship honesty rule:** The union of all ISINs appearing in daily bhavcopies from 2020–2026 captures names that delisted *during* 2020–2026 up to their final trading print (e.g., `HDFC`, `MINDTREE` pre-merger, distressed delistings), eliminating forward-looking constituent selection bias for that window — **provided** you never filter by today's Nifty 50/500 constituent list. State any residual merger/delisting terminal-value assumption explicitly (e.g., cash-out at last traded close vs -100% haircut stress test for distressed BZ delistings).

#### B. Dual-verified Corporate Action (CA) adjustment pipeline
Never overwrite raw OHLCV prices. Keep raw unadjusted columns (`open`, `high`, `low`, `close`, `prev_close`, `volume`) intact for execution sizing, tick-size rules, and liquidity checks, and store two multiplicative adjustment columns: `price_adj_factor` (capital events: splits, bonuses, rights, demergers) and `tr_adj_factor` (total-return: capital events + cash dividends).

**Two-source cross-verification trick (NSE-specific ✅):**
1. **Exchange-implied factor from `prev_close`:** On any normal trading day $t$, `prev_close[t] == close[t-1]`. On an ex-date for a stock split, bonus issue, rights issue, demerger, or extraordinary dividend (≥ 2% of close per NSE rules), NSE itself sets `prev_close[t]` to the exchange-adjusted base price ✅. Therefore:
   $$r^{\text{implied}}_t = \frac{\text{prev\_close}_t}{\text{close}_{t-1}}$$
   For example, on a 2:1 bonus (2 bonus shares per 1 held, total 3) or ₹10 → ₹2 face-value split (5:1), `prev_close[t]` drops to `close[t-1] / 3` or `close[t-1] / 5`, yielding $r^{\text{implied}}_t = 1/3$ or $0.20$.
2. **Explicit factor from NSE Corporate Actions API** (`/api/corporates-corporateActions?index=equities&from=...&to=...`, joined on `isin` and `exDate`):
   - **Split** (`FV_old` → `FV_new`): $r_t = \text{FV}_{\text{new}} / \text{FV}_{\text{old}}$ (prices before `exDate` multiplied by $r_t < 1$; volumes divided by $r_t$).
   - **Bonus** (`A:B`, meaning $A$ bonus shares per $B$ held): $r_t = B / (A + B)$.
   - **Ordinary cash dividend** ($D$ per share, not reflected in `prev_close`): total-return multiplier $r^{\text{div}}_t = (\text{close}_{t-1} - D) / \text{close}_{t-1}$ applied only to `tr_adj_factor`.
3. **Automated reconciliation audit:** Flag every `(isin, date)` where $|r^{\text{implied}}_t - 1| > 0.005$ has no matching CA API row (catches demergers, face-value consolidations, and missed regex parses), or where $|r^{\text{implied}}_t - r^{\text{CA}}_t| > 0.01$. Prefer $r^{\text{implied}}_t$ for complex demergers where free-text `subject` has no clean numeric ratio, and log all discrepancies to an audit table.
4. **Cumulative backward product:** Multiply historical prices prior to `exDate` by the cumulative product of future event factors up to the *evaluation horizon* — **crucial point-in-time safeguard:** during walk-forward or replay, compute returns from `close[t] / prev_close[t] - 1` (or dynamically rebase adjustment factors only using events with `exDate <= t_eval`) so future post-`t_eval` splits never alter historical price levels seen by an agent or price-threshold filter!

#### C. Tradability, T2T, and circuit-breaker filters
All filters must be computed **point-in-time using only information available on or before day $t$** (to decide eligibility for day $t+1$):
- **Series filter:** Require `SERIES == 'EQ'` on day $t$ (excludes `BE` trade-to-trade delivery-only surveillance scrips, `BZ` defaulting/illiquid scrips, `SM`/`ST` SME board with large lot sizes, and debt/ETF series).
- **Liquidity filter:** Require 20-day rolling median daily turnover (`turnover_lacs`) $\ge \text{₹}1\text{ crore}$ (or top-$K$ liquid universe, e.g., NSE Top 200 / Top 500 by trailing 60-day median turnover, rebalanced monthly — **never** static today's Nifty 500!).
- **Circuit-breaker / price-band proxy:** Because NSE bhavcopy omits daily price bands (2%/5%/10%/20%), detect locked-circuit days empirically:
  - **Upper/lower freeze proxy:** `open == high == low == close` AND `|close / prev_close - 1| >= 0.045` (catches 5%/10%/20% limit locks).
  - **Execution rule in backtester:** If a stock is limit-locked on fill day $t+1$ (upper lock for a buy order, or lower lock for a sell order, or `open == high == low == close` with near-zero volume), **block execution** — carry the unfilled order to $t+2$ (or drop entry / force delayed exit at next liquid bar). Ignoring circuit locks manufactures phantom profits in Indian small/mid-cap momentum and reversal strategies.

#### D. Point-in-time snapshot discipline
- Maintain an **immutable `data/raw/` archive** (original zip/csv/json files stamped with download UTC timestamp, never overwritten).
- Materialize `data/curated/` Parquet tables deterministically from `data/raw/` via versioned ETL scripts.
- Store **split-isolated views** (`data/splits/train_2020_2023/` vs `data/splits/holdout_2024_2026/`) so the strategy mining sandbox literally cannot read holdout files.

---

## 2. Backtesting Engines & Indian Execution/Cost Modeling

### 2.1 Comparison of Python backtesting engines for strategy mining

Strategy mining requires running **50 to 5,000+ strategy configurations** (parameter sweeps, feature subsets, GP trees, or LLM-generated rules) and logging every single trial's return vector. No single heavyweight off-the-shelf framework optimizes for both high-throughput trial sweeps and India-specific statutory fee/circuit fidelity.

| Engine | Paradigm | Throughput (1,000 trials × 500 stocks × 4 yrs) | India Cost & Circuit Fidelity | 2026 Maintenance & Overhead | Verdict for Track 1 |
|---|---|---|---|---|---|
| **Custom Polars/NumPy (+ Numba) Matrix Engine** | Vectorized (array/matrix) | **Seconds** (< 5–15 s for 1,000 trials on CPU) | Exact custom Indian fee schedule, turnover tracking, circuit-lock masks, shifted execution built-in | Zero external lock-in; ~250–400 lines of auditable code | **Best Stage 1 (Fast Screener)** |
| **VectorBT (OSS `vectorbt`)** | Vectorized (Numba) | Fast (seconds–minutes) | Awkward for asymmetric Indian buy/sell STT, slab brokerage caps (`min(₹20, 0.03%)`), and per-scrip DP fees | Effectively **maintenance-only** ✅; active development moved to paid **VectorBT PRO** (proprietary/Rust) ✅ | **Skip** — OSS is stagnant & PRO violates zero-budget constraint |
| **Microsoft Qlib** | Cross-sectional ML pipeline + TopK/Dropout simulator | Moderate (designed for ML factor IC + portfolio sim) | China A-share centric defaults (`limit_threshold`, CSI300 calendar); requires custom Indian calendar, exchange fees, and binary data dump conversion | Actively maintained ✅, but heavy boilerplate (~10k+ LOC framework) for a student project | **Reference architecture / optional Stage 1.5**, not primary engine |
| **Custom Lightweight Python/Numba Event Loop** | Event-driven (bar-by-bar portfolio state machine) | Fast enough for verification (50–200 ms per full 7-year multi-stock backtest) | **100% exact:** integer share rounding, T+1 cash settlement, buy/sell asymmetric STT, ₹15.34/scrip DP fee on full/partial sell, intraday `min(₹20, 0.03%)`, circuit-lock order queuing, slippage model | Zero dependency risk; ~300–500 lines; trivial to audit for lookahead | **Best Stage 2 (Verification Engine)** |
| **NautilusTrader** | Event-driven (Rust core + Python API) | Very fast for event-driven; great for tick/L2 | Custom fee models supported via Python/Rust actors, but schema setup for 2,500 Indian EOD equities is heavy | **Gold standard** actively maintained open-source event engine ✅; steep learning curve | **Use only if extending to intraday/crypto order-book execution** |
| **Zipline-Reloaded** | Event-driven (Python/Cython) | Slow for 1,000+ trials | Built around US equity calendar & bundles; painful Indian bundle & statutory fee customization | Community-maintained ✅, complex C-extension install friction | **Skip** |
| **QuantConnect LEAN (Local CLI)** | Event-driven (C# core + Python bridge via Docker) | Slow startup per trial (Docker/CLR overhead) | Requires custom C# or Python brokerage/fee model + custom NSE zip format | Actively maintained ✅, heavy Docker/ecosystem lock-in | **Skip** |
| **Backtrader** | Event-driven (pure Python) | Slow | Requires manual custom commission subclass | **Stagnant / effectively unmaintained** ✅; modern NumPy/Pandas friction | **Avoid** |

### 2.2 Recommended two-stage architecture

For a zero-budget coursework project, build a **unified, lightweight two-stage engine** sharing the exact same `Strategy` contract and Indian cost module:

1. **Stage 1 — Fast Vectorized Screener (Polars + NumPy/Numba):**
   - Operates on aligned 2D float32/float64 matrices `(T_days, N_assets)`: `open`, `close`, `adj_close`, `volume`, `turnover`, `tradable_mask`, `upper_lock_mask`, `lower_lock_mask`.
   - Computes target weights $W_t$ from data $\le t$, enforces a **hard engine-level shift** so $W_t$ executes at $t+1$ (`open[t+1]` or `avg_price[t+1]`), applies proportional round-trip Indian statutory costs + slippage on $|\Delta W_{t+1}|$, and records **every single trial's daily return vector $r^{(k)}_{1:T}$** into the append-only Trial Registry.
   - Evaluates 500–5,000 candidate configurations in seconds, producing the complete $T \times N$ return matrix needed for DSR ($N_{\text{eff}}$), CSCV/PBO, and Hansen's SPA test.
2. **Stage 2 — Strict Event-Driven Verifier (Deterministic Python/Numba loop):**
   - Re-runs the top-$K$ survivors (plus baseline benchmarks and random controls) bar-by-bar using **unadjusted raw prices** for integer share quantities and cash accounting (applying split/bonus share adjustments strictly on `exDate` and crediting cash dividends on payment/ex-date).
   - Enforces **non-linear Indian frictions** that vectorized matrix engines approximate: exact per-order brokerage cap (`min(₹20, 0.03%)`), exact **₹15.34/scrip DP charge** per sell day, **circuit-lock order deferral**, minimum cash buffer, and **T+1 settlement** (no immediate reuse of unsettled delivery sale proceeds without 20% peak-margin rules).
   - **Discrepancy check:** Log `Stage1_Sharpe - Stage2_Sharpe`. Any large gap exposes hidden micro-ticket DP drag, circuit-lock illusions, or rounding fragility.

### 2.3 Exact Indian Equity Transaction Cost Schedule (2025–2026)

All statutory rates below were verified on **1 Dec 2026** against NSE/SEBI circulars, Union Budget 2026 changes (effective 1 April 2026), and Zerodha's published charge schedule ✅.

**Key regulatory updates reflected:**
1. **SEBI "True to Label" Circular (`SEBI/HO/MRD/TPD-1/P/CIR/2024/92`, effective 1 Oct 2024) ✅:** Abolished volume-based exchange fee slabs. NSE now levies a uniform flat cash-market transaction charge of **0.00297%** (₹297/crore) plus **0.0001%** IPFT (₹10/crore) = **0.00307%** (₹307/crore) on both buy and sell sides, passed through to clients with zero broker markup.
2. **Union Budget 2026 (effective 1 April 2026) ✅:** Hiked F&O STT sharply (equity futures sell-side `0.02% → 0.05%`; equity options sell-side premium `0.10% → 0.15%`; options exercise `0.125% → 0.15%`), while leaving **cash equity delivery STT (`0.1%` buy & sell)** and **cash equity intraday STT (`0.025%` sell only)** **unchanged**.

| Cost Component | Equity Delivery (CNC) | Equity Intraday (MIS) | Applicable Side | Verified |
|---|---|---|---|---|
| **Brokerage** (typical discount broker, e.g., Zerodha) | **₹0** | `min(₹20, 0.03%)` per executed order | Both Buy & Sell | ✅ |
| **STT** (Securities Transaction Tax) | **0.1000%** (10.0 bps) | **0.0250%** (2.5 bps) | Delivery: Buy & Sell; Intraday: **Sell only** | ✅ |
| **NSE Transaction + IPFT** (`0.00297% + 0.0001%`) | **0.00307%** (0.307 bps) | **0.00307%** (0.307 bps) | Both Buy & Sell | ✅ |
| **SEBI Turnover Fee** (₹10 / crore) | **0.00010%** (0.010 bps) | **0.00010%** (0.010 bps) | Both Buy & Sell | ✅ |
| **Stamp Duty** (unified Indian Stamp Act) | **0.01500%** (1.50 bps) | **0.00300%** (0.30 bps) | **Buy only** | ✅ |
| **GST** | **18%** on `(Brokerage + NSE Txn + SEBI)` | **18%** on `(Brokerage + NSE Txn + SEBI)` | Both Buy & Sell | ✅ |
| **DP Charges** (Zerodha ₹9.50 + CDSL ₹3.50 = ₹13 + 18% GST) | **₹15.34 / scrip / day** | **₹0** | **Sell only** (per ISIN debited) | ✅ |

#### Effective round-trip statutory cost (before spread & market impact)

| Segment & Ticket Size | Buy Side (bps) | Sell Side (bps) | Fixed Fee Impact | **Total Statutory Round-Trip** |
|---|---:|---:|---:|---:|
| **Delivery — Proportional Floor** (large ticket) | 11.87 bps | 10.37 bps | ~0 bps | **22.25 bps** |
| **Delivery — ₹1,00,000 / position** | 11.87 bps | 10.37 bps | +1.53 bps (₹15.34 DP) | **23.78 bps** |
| **Delivery — ₹25,000 / position** | 11.87 bps | 10.37 bps | +6.14 bps (₹15.34 DP) | **28.38 bps** |
| **Delivery — ₹10,000 / position** | 11.87 bps | 10.37 bps | +15.34 bps (₹15.34 DP) | **37.59 bps** |
| **Intraday — Statutory Only** (₹0 brokerage) | 0.67 bps | 2.87 bps | 0 bps | **3.55 bps** |
| **Intraday — ₹1,00,000 / order** (Zerodha ₹20 cap) | 0.67 bps | 2.87 bps | +4.72 bps (₹40 + GST) | **8.27 bps** |
| **Intraday — ₹50,000 / order** (0.03% × 2 + GST) | 4.21 bps | 6.41 bps | incl. in sides | **10.63 bps** |

> **Why this matters scientifically:** Delivery STT alone (`20 bps` round-trip) makes India's cash delivery friction **~10–20× higher than zero-commission US equities** on statutory fees alone. A high-turnover daily/2-day swing strategy with 100% weekly turnover (52 round-trips/yr) pays **~12%–20%/yr purely in statutory taxes and DP fees before a single rupee of bid-ask spread or slippage**. Any backtest omitting Indian statutory costs is invalid by construction.

#### Slippage & market-impact modeling (on EOD daily bars)
Because free daily bhavcopy lacks L1 bid-ask quotes, model execution friction transparently in three layers:
1. **Effective half-spread proxy:** Estimate per-stock rolling effective spread from daily OHLC using the **Corwin-Schultz (2012, *JF*)** high-low estimator or **Abdi-Ranaldo (2017, *RFS*)** close-midpoint estimator **[Strong]**, floored at `max(1 tick / price, 5 bps)` for Nifty 100 and `10–25 bps` for Nifty Midcap/Smallcap names.
2. **Square-root market impact (Almgren-Chriss / Kyle):**
   $$\text{Impact}_{\text{one-way}} = Y \cdot \sigma_{20d} \cdot \sqrt{\frac{\text{Order Value}}{\text{ADV}_{20d}}}$$
   with empirical impact constant $Y \in [0.5, 1.0]$ and participation cap `Order Value <= 0.02 * ADV_20d`.
3. **Mandatory cost-sensitivity table:** Report every surviving strategy's net Sharpe and DSR across **4 cost regimes**: `0×` (gross), `1× statutory only`, `1× statutory + base slippage`, and `1× statutory + 2× stress slippage`.

---

## 3. Strategy Mining Harness, Statistical Guardrails & Python Sandboxing

### 3.1 Modern AI / automated strategy mining landscape (2025–2026)

| System / Family | Core Mechanism | Evidence Tier & Caveats | Practicality for Zero-Budget Coursework |
|---|---|---|---|
| **Microsoft Qlib + RD-Agent(Q)** (NeurIPS 2025, `microsoft/RD-Agent`) ✅ | Multi-agent closed loop: Research agent (hypothesis) → `Co-STEER` dev agent (Python factor/model code) → Qlib backtest feedback → Multi-Armed Bandit scheduler for joint factor-model co-optimization. | **[Strong]** engineering pattern; **[Contested]** profitability claims (reported "2× annualized return with 70% fewer factors" on CSI 300/500 lack independent DSR / trial-deflation audit and suffer from China A-share benchmark concentration). | **Architecture worth borrowing, full stack is overkill:** requires paid LLM API loops + Qlib binary data setup; better to build a clean lightweight loop with our own Trial Registry and sandbox. |
| **AlphaForge** (AAAI 2025, Shi et al.) ✅ | Two-stage pipeline: generative-predictive NN (Gumbel-Softmax over RPN expression trees) generates formulaic alphas, then a dynamic weight-combiner re-weights active factors across regimes. | **[Contested]** — strong CSI 300/500 & S&P 500 IC benchmarks in paper, limited third-party replication under strict transaction costs & DSR. | **Skip full implementation** (heavy RL/Gumbel training); adopt its **RPN / DSL expression-tree representation** if doing symbolic alpha search. |
| **Alpha-GPT / AlphaAgent** (arXiv 2023–2025) ✅ | Interactive or autonomous LLM generating human-readable formulaic alpha expressions over OHLCV operators, refined from IC/Sharpe feedback. | **[Contested] / [Marketing]** — high risk of temporal contamination (LLM memorized textbook alphas and post-2020 regimes) and hidden trial counts across prompt iterations. | **Directly testable in Experiment 1** as a controlled mining generator (e.g., 50–100 LLM-proposed formulas vs 500–1,000 systematic grid configs) **only if** every single prompt/proposal increments the Trial Registry! |
| **Genetic Programming / Symbolic Alpha (`deap` / `gplearn`)** | Evolves expression trees (`rank`, `ts_mean`, `ts_std`, `delta`, `corr`) maximizing IC or Sharpe on train split. | **[Strong]** as a **stress-test generator for overfitting**: GP can easily evaluate 2,000–10,000 trees in minutes, making it ideal to demonstrate the Bailey/López de Prado overfitting curve. Note: `gplearn` has stale `scikit-learn` compatibility issues ⚠️; **`deap`** or a 150-line custom RPN evolutionary search over Polars/NumPy primitives is cleaner. | **High value for Experiment 1** (fast, deterministic, $0 API cost, exact trial count). |
| **Systematic Parameter / Feature Grid Sweeps** | Pre-registered families (momentum, short-term reversal, volatility breakout, delivery-volume surge, cross-sectional rank factors) swept over clean grids ($N \in \{10, 50, 200, 1000\}$). | **[Strong]** — clean, reproducible, zero LLM leakage, directly reproduces the theoretical EVT scaling of $\mathbb{E}[\max \widehat{SR}]$ vs $\ln N$. | **Core baseline miner for Experiment 1.** |

**Practical coursework verdict:** Use **two clean, $0-cost miners** inside the same harness:
1. **Systematic Parametric & Factor-Expression Grid** ($N = 10 \to 1{,}000+$ trials, deterministic, zero LLM contamination) to measure the exact empirical overfitting curve vs theory.
2. **Optional Symbolic/Evolutionary (`deap`/custom RPN) or Local/Free-Tier LLM Hypothesis Miner** plugged into the *exact same* Trial Registry and sandbox — testing whether smarter search reduces overfitting or merely accelerates it!

### 3.2 Mandatory statistical guardrails (baked into the platform)

In line with `01-evidence-baseline.md` and `05-conclusions.md`, **statistical accounting cannot be an afterthought notebook** — it must be an inescapable architectural bottleneck.

#### 1. Append-Only Trial Registry (tamper-evident trial accounting)
Every execution of the backtest engine automatically inserts a row into `registry/trials.sqlite` **before** returning results to the caller (human, grid script, or LLM):
- `trial_id` (UUID), `experiment_id`, `timestamp_utc`
- `strategy_hash` (SHA-256 of canonical AST/source + parameters), `generator_type` (`grid` | `gp` | `llm` | `manual`)
- `universe_hash`, `train_start`, `train_end`, `cost_regime`
- `is_sharpe`, `is_cagr`, `is_max_dd`, `skew`, `kurtosis`, `avg_daily_turnover`, `n_trades`
- `returns_blob_ref` → pointer to compressed daily return vector $r^{(k)}_{1:T}$ stored in `registry/returns.parquet` (appended in batches)
- **Holdout lock:** Evaluation against `2024–2026` holdout is a **separate CLI command** (`evaluate-holdout --experiment-id ... --freeze`) that hashes and seals the registry before unlocking OOS metrics, recording the exact `oos_eval_count` so repeated peeking at the test set is logged permanently.

#### 2. Deflated Sharpe Ratio (DSR) & Effective Number of Independent Trials ($N_{\text{eff}}$)
**[Strong] Bailey & López de Prado (2014, *JPM* 40(5))** ✅:

Given observed non-annualized (per-period) Sharpe ratio $\widehat{SR}$ over $T$ return observations with sample skewness $\hat{\gamma}_3$ and raw kurtosis $\hat{\gamma}_4$ (normal $= 3$):

$$\text{DSR} = \Phi\!\left(\frac{(\widehat{SR} - \widehat{SR}_0)\sqrt{T - 1}}{\sqrt{1 - \hat{\gamma}_3 \widehat{SR} + \frac{\hat{\gamma}_4 - 1}{4}\widehat{SR}^2}}\right)$$

where $\Phi$ is the standard normal CDF, and the expected maximum Sharpe under the null hypothesis of zero skill across $N_{\text{eff}}$ independent trials is:

$$\widehat{SR}_0 = \sqrt{\mathbb{V}[\{\widehat{SR}_k\}]} \left[ (1 - \gamma)\,\Phi^{-1}\!\left(1 - \frac{1}{N_{\text{eff}}}\right) + \gamma\,\Phi^{-1}\!\left(1 - \frac{1}{N_{\text{eff}}\,e}\right) \right]$$

with Euler–Mascheroni constant $\gamma \approx 0.57721566$ and $\mathbb{V}[\{\widehat{SR}_k\}]$ the cross-sectional variance of trial Sharpe ratios. (Keep $\widehat{SR}$, $\widehat{SR}_0$, and $\mathbb{V}[\widehat{SR}]$ on the **same frequency**, e.g., daily, before annualizing for display.)

**Estimating $N_{\text{eff}}$ (do not use raw $N$ blindly):**
Testing MA(10/50), MA(11/50), and MA(12/50) produces correlated return streams; plugging raw $N$ over-penalizes correlated grids, while ignoring correlation under-penalizes.
- **[Strong] Primary method — ONC Clustering (López de Prado & Lewis 2019, *JPM* 45(4)) ✅:** Compute the $N \times N$ correlation matrix $C$ of logged trial return series, convert to distance $d_{ij} = \sqrt{(1 - C_{ij})/2}$, run **Optimal Number of Clusters (ONC)** (hierarchical / k-means base clustering maximizing quality score $q = \mathbb{E}[S_i]/\sqrt{\mathbb{V}[S_i]}$ over silhouette coefficients, with recursive re-clustering of below-average clusters). Set **$N_{\text{eff}} = K^*$** (number of distinct strategy clusters) and aggregate cluster-level return series to compute $\mathbb{V}[\{\widehat{SR}_c\}]$.
- **Cross-check — Participation Ratio (Effective Rank):** $N_{\text{PR}} = \frac{(\sum_i \lambda_i)^2}{\sum_i \lambda_i^2}$ where $\lambda_i$ are eigenvalues of $C$. Reporting DSR under all three ($N_{\text{raw}}$, $N_{\text{ONC}}$, $N_{\text{PR}}$) gives bulletproof transparency.

#### 3. Minimum Backtest Length (MinBTL)
**[Strong] Bailey, Borwein, López de Prado & Zhu (2014, *Notices of the AMS* 61(5))** ✅:
- For a target significance $Z_*$ (1.645 for 95% one-sided):
  $$\text{MinBTL} = 1 + \left(\frac{Z_*}{\widehat{SR} - \widehat{SR}_0}\right)^2 \left(1 - \hat{\gamma}_3 \widehat{SR} + \frac{\hat{\gamma}_4 - 1}{4}\widehat{SR}^2\right)$$
- **Concrete implication for Experiment 1 (4-year NSE train, 2020–2023, $T \approx 990$ trading days):**
  Assuming daily i.i.d. normal noise ($\sigma_{\text{SR,ann}} \approx 1/\sqrt{4} = 0.50$), the expected maximum annualized Sharpe purely from noise is:
  - $N_{\text{eff}} = 10$ → $\mathbb{E}[\max \widehat{SR}_{\text{ann}}] \approx \mathbf{0.78}$
  - $N_{\text{eff}} = 50$ → $\approx \mathbf{1.12}$
  - $N_{\text{eff}} = 200$ → $\approx \mathbf{1.39}$
  - $N_{\text{eff}} = 1{,}000$ → $\approx \mathbf{1.63}$
  A 4-year backtest cannot distinguish an annualized Sharpe of 1.5 found via 200 independent trials from pure luck. Plotting empirical max-IS Sharpe vs OOS Sharpe as $N$ sweeps from $1 \to 1{,}000$ **is** Experiment 1's centerpiece figure.

#### 4. Probability of Backtest Overfitting (PBO) via CSCV
**[Strong] Bailey, Borwein, López de Prado & Zhu (2017, *Journal of Computational Finance* 20(4); SSRN 2015)** ✅:
1. Take the $T \times N$ matrix $M$ of logged trial returns over the development window.
2. Partition rows into $S$ equal chronological blocks (even $S$, e.g., $S = 16$ blocks of ~62 trading days each for 2020–2023 → $\binom{16}{8} = 12{,}870$ symmetric splits — fast in NumPy!).
3. For each split $c$: combine $S/2$ blocks as IS ($J$) and the remaining $S/2$ blocks as OOS ($\bar{J}$). Select the IS-winning strategy $n^* = \arg\max_n \text{SR}_J(n)$, compute its relative OOS rank $\bar{\omega}_c \in (0, 1)$, and log logit $\lambda_c = \ln\left(\frac{\bar{\omega}_c}{1 - \bar{\omega}_c}\right)$.
4. **$\text{PBO} = \mathbb{P}(\lambda_c < 0)$** — the fraction of splits where the IS winner performs below the OOS median.
5. Also plot the **IS vs OOS Sharpe degradation scatter** across all $\binom{S}{S/2}$ splits and report the **probability of OOS loss** $\mathbb{P}(\text{SR}_{\bar{J}}(n^*) < 0)$.

#### 5. Purged & Embargoed K-Fold CV / CPCV vs Walk-Forward
**[Strong] López de Prado (*Advances in Financial Machine Learning*, 2018, Ch. 7 & 12):**
- **Walk-Forward (Anchored or Rolling):** Best for *chronological realism* and regime-shift inspection (e.g., 2020–2023 train → 2024–2026 final holdout, or rolling 2-year train / 6-month test across 2020–2026), but tests only **one single historical path**.
- **Purged & Embargoed K-Fold CV:** Mandatory whenever training ML models (LightGBM/Ridge) or overlapping multi-day return labels ($h$-day forward returns). **Purge** all training samples whose label span $[t, t+h]$ overlaps the test fold; add an **embargo** of $e \ge \max(h, 5\text{ trading days})$ immediately *after* each test fold to eliminate serial-correlation leakage.
- **CPCV (Combinatorial Purged CV):** Generates multiple full OOS equity paths from $N$ groups / $k$ test groups to inspect the distribution of OOS Sharpe ratios rather than a single point estimate.

#### 6. White's Reality Check (2000) & Hansen's SPA Test (2005)
**[Strong] White (2000, *Econometrica*); Hansen (2005, *JBES*)** ✅:
- Tests $H_0$: no strategy among the $N$ candidates beats a benchmark (e.g., Nifty 500 Equal-Weight, Nifty 50 Total Return, or cash/T-bill) net of costs.
- Directly available in Python via **`arch.bootstrap.SPA`** ✅ (stationary block bootstrap preserving autocorrelation and volatility clustering, `studentize=True` for Hansen's consistent/upper/lower SPA p-values, `studentize=False` for White's Reality Check, plus `arch.bootstrap.MCS` for the Model Confidence Set).
- **Convention note:** `arch.bootstrap.SPA` takes **losses** (lower is better), so pass `-excess_returns` as `models` and `zeros` (or `-benchmark_returns`) as `benchmark`, with `block_size` set to ~10–21 trading days (or Politis-White optimal block length).

### 3.3 Python environments, interface contract & Linux sandboxing

#### A. Reproducible Python environment (`uv`)
- Use **`uv`** (Astral) with `pyproject.toml` + `uv.lock` pinned to Python 3.12 (best wheel support across `polars`, `duckdb`, `numba`, `arch`, `scipy`, `lightgbm`).
- Keep core dependencies minimal (~10 packages): `polars`, `duckdb`, `numpy`, `scipy`, `numba`, `pyarrow`, `arch`, `httpx`, `pytest`, `pydantic`.

#### B. Lookahead-proof Strategy Interface Contract
Do not rely on programmer discipline to prevent lookahead or holdout leakage — enforce both structurally:

1. **Physical split isolation:** Holdout Parquet files (`2024–2026`) live in a separate directory (`data/splits/holdout/`) that is **never mounted or passed** to the mining worker. A candidate strategy literally cannot open what does not exist in its mount namespace.
2. **Engine-owned execution shift:** Candidate code implements a pure function returning **end-of-day target signals or weights** indexed by `(trade_date, isin)`:
   ```python
   # Standardized Strategy Contract (src/backtest/contract.py)
   def generate_signals(panel: pl.DataFrame, params: dict) -> pl.DataFrame:
       """
       Input:  Read-only Polars DataFrame containing ONLY columns <= train_end
               (trade_date, isin, adj_open, adj_high, adj_low, adj_close,
                volume, turnover_lacs, deliv_per, tradable_mask).
       Output: DataFrame[trade_date, isin, signal] where signal[t] is decided
               AFTER market close on day t.
       Rule:   Engine ALWAYS shifts signal[t] -> fills at t+1 (open or vwap).
       """
   ```
3. **Automated Causality / Anti-Lookahead Unit Test (mandatory gate before logging any trial):**
   Before accepting a candidate strategy into the registry, run a **future-perturbation invariance check**:
   - Pick a mid-sample cutoff date $t_0$ (e.g., `2022-06-30`).
   - Run `s1 = generate_signals(panel)` and `s2 = generate_signals(corrupt_after(panel, t_0))` (where all prices/volumes for $t > t_0$ are replaced with random noise or multiplied by 100).
   - **Assert `s1.filter(date <= t_0) == s2.filter(date <= t_0)`** (exact numerical equality within `1e-12`).
   - Any negative shift (`shift(-1)`), whole-sample z-score (`(x - x.mean()) / x.std()` without rolling window), or global quantile normalization **fails immediately and is rejected**.

#### C. Sandboxing untrusted / LLM-generated strategy code on Linux
If Track 1 uses an LLM or GP code-generator that writes arbitrary Python strategy modules, **never execute generated code directly in the host Python process**.

| Sandbox Layer | Isolation Strength | Startup Latency | Resource Caps | Operational Complexity | Verdict |
|---|---|---|---|---|---|
| **Layer 1: AST Static Gate + `subprocess` + `prlimit`** | Weak alone (Python sandbox escapes via object hierarchy are well-known), good as fast pre-filter | ~20–50 ms | Per-process only (`RLIMIT_CPU`, `RLIMIT_AS`) | Zero dependencies | **Always run as pre-check** (rejects banned imports `os`/`sys`/`subprocess`/`socket`/`pathlib` & `eval`/`exec` before spawning) |
| **Layer 2: Bubblewrap (`bwrap`) + `systemd-run --user --scope`** ✅ | **Strong userspace isolation:** `--unshare-all` (blocks network, PID, IPC, UTS), `--clearenv`, `--ro-bind` of `/usr`, `.venv`, and **`data/splits/train/` ONLY** (holdout dir is invisible!) | **~10–50 ms** (can execute 1,000+ isolated runs smoothly) ✅ | **Full cgroup v2 caps** via `systemd-run`: `MemoryMax=2G`, `CPUQuota=100%`, `TasksMax=32` ✅ | Daemonless single binary; no image builds | **Recommended primary sandbox on Linux** |
| **Layer 3: Rootless Podman / Docker** ✅ | Strong container isolation (`--network=none --read-only --cap-drop=ALL --pids-limit=64 --memory=2g --cpus=1`) | ~250 ms–2 s per container | Native cgroup v2 flags | Requires OCI image build & daemon/socket | **Good fallback** if `bwrap` or user namespaces are restricted; reuse one long-lived worker container per batch if running >100 trials |

*Example Linux sandbox invocation (Layer 2 — Bubblewrap + systemd-run):*
```bash
systemd-run --user --scope \
  -p MemoryMax=2G -p CPUQuota=100% -p TasksMax=32 \
  bwrap \
    --unshare-all --die-with-parent --clearenv \
    --ro-bind /usr /usr --ro-bind /lib /lib --ro-bind /lib64 /lib64 --ro-bind /bin /bin \
    --ro-bind /path/to/project/.venv /venv \
    --ro-bind /path/to/project/data/splits/train_2020_2023 /data/train \
    --ro-bind /path/to/candidate.py /work/candidate.py \
    --tmpfs /tmp --proc /proc --dev /dev \
    --setenv PATH /venv/bin:/usr/bin --setenv HOME /tmp \
    timeout 30s /venv/bin/python /venv/lib/runner_entrypoint.py
```
> **Local host check status (`✅` verified 1 Dec 2026):** All six tools are installed on this machine — `python3` (`/home/dnfy/.pyenv/shims/python3`), `uv` (`/home/dnfy/.local/bin/uv`), `bwrap` (`/usr/bin/bwrap`), `systemd-run` (`/usr/bin/systemd-run`), `podman` (`/usr/bin/podman`), and `docker` (`/usr/local/sbin/docker`), with ~31 GiB RAM (~19 GiB available) and ~54 GB free on `/home`. Layer 2 (`bwrap` + `systemd-run`) works out of the box.

---

## 4. Recommended Platform Blueprint

### 4.1 Tech stack (100% zero-budget, open-source)

| Layer | Choice | Why |
|---|---|---|
| **Environment** | `uv` + Python 3.12 (`pyproject.toml`, `uv.lock`) | Deterministic lockfile, 10–100× faster installs than pip/conda |
| **Ingestion** | Custom `httpx` NSE archive downloader + optional `nse` (`NseIndiaApi`) for CA API | Immune to `nsepython`/`jugaad-data` breakage; archives immutable raw files |
| **Storage** | Hive-partitioned **Parquet (Zstd)** + **DuckDB** + **Polars** | ~70 MB for 7-yr NSE daily panel; zero-copy Arrow; fast `ASOF JOIN` & rolling exprs |
| **Trial Registry** | **SQLite** (WAL mode) + append-only `returns.parquet` | ACID audit trail; guarantees honest `N_trials` and $T \times N$ return matrix |
| **Backtester** | **2-Stage Custom Engine:** NumPy/Numba vectorized screener + deterministic Python/Numba event verifier | Full Indian statutory fee schedule (2026 rates), DP ₹15.34/scrip, circuit-lock blocking |
| **Statistics** | Custom DSR + ONC (`scipy`/`scikit-learn`), CSCV/PBO, Purged K-Fold + **`arch.bootstrap.SPA`** | Complete multiple-testing suite with zero black boxes |
| **Sandboxing** | AST gate + **`bwrap` + `systemd-run`** (fallback: Rootless Podman/Docker) | Physical holdout isolation + network/memory/CPU caps for generated code |

### 4.2 Repository & folder layout

```text
strategy-mining-india/
├── pyproject.toml                  # uv project metadata & pinned deps
├── uv.lock                         # exact lockfile
├── configs/
│   ├── india_costs_2026.yaml       # statutory NSE/SEBI/STT/DP schedule + slippage regimes
│   └── experiment_01.yaml          # pre-registered hypothesis, split dates, universe rules
├── data/                           # gitignored! (never redistribute NSE data)
│   ├── raw/                        # immutable append-only downloads (stamped UTC)
│   │   ├── nse_full_bhav/          # sec_bhavdata_full_DDMMYYYY.csv
│   │   ├── nse_udiff_cm/           # BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip
│   │   ├── nse_legacy_cm/          # cmDDMONYYYYbhav.csv.zip (2020-2023 ISIN bridge)
│   │   ├── nse_ca_snapshots/       # daily/periodic corporates-corporateActions JSON
│   │   └── nse_indices/            # ind_close_all_DDMMYYYY.csv + yfinance ^NSEI/^INDIAVIX
│   ├── curated/
│   │   ├── security_master.parquet # ISIN-keyed master (symbol history, first/last seen)
│   │   ├── corporate_actions.parquet # dual-verified split/bonus/dividend/demerger factors
│   │   ├── equity_daily.parquet/   # partitioned by year=YYYY (raw + adj + masks)
│   │   └── ca_audit_report.csv     # flagged mismatches between prev_close & CA API
│   └── splits/                     # physical filesystem boundary for sandbox
│       ├── train_2020_2023/        # ONLY directory mounted into miner sandbox
│       └── holdout_2024_2026/      # unmounted until final frozen evaluation
├── registry/
│   ├── trials.sqlite               # append-only Trial Registry + holdout access log
│   └── trial_returns.parquet       # T x N daily return matrix for DSR/ONC/CSCV/SPA
├── src/
│   ├── ingest/                     # NSE fetchers, ISIN reconciler, CA adjuster, QA checks
│   ├── backtest/
│   │   ├── contract.py             # Strategy interface + future-perturbation causality test
│   │   ├── costs.py                # 2026 NSE delivery/intraday statutory + slippage/impact
│   │   ├── vectorized.py           # Stage 1 fast matrix screener (NumPy/Numba)
│   │   └── event_engine.py         # Stage 2 bar-by-bar verifier (DP, T+1, circuit locks)
│   ├── mining/
│   │   ├── grid_miner.py           # pre-registered systematic parameter & factor sweeps
│   │   ├── symbolic_miner.py       # optional RPN/DEAP evolutionary expression search
│   │   └── llm_miner.py            # optional LLM hypothesis -> sandboxed code loop
│   ├── sandbox/
│   │   ├── ast_guard.py            # static AST import/builtin validator
│   │   └── bwrap_runner.py         # bwrap + systemd-run isolated executor
│   ├── registry/
│   │   └── store.py                # SQLite + Parquet append-only trial logger
│   └── stats/
│       ├── dsr.py                  # PSR, DSR, MinBTL, ONC clustering (N_eff), PR
│       ├── pbo.py                  # CSCV Probability of Backtest Overfitting
│       ├── cv.py                   # Purged & Embargoed K-Fold + CPCV + Walk-Forward
│       └── multiple_testing.py     # arch.bootstrap.SPA (White RC + Hansen SPA + MCS)
├── tests/                          # unit tests (cost math, CA splits, lookahead traps)
└── reports/                        # Experiment 1 plots, tables, pre-registration doc
```

### 4.3 End-to-end data & evaluation flow

```mermaid
flowchart TD
    A["NSE Raw Archives (Immutable) - sec_bhavdata_full + UDiFF/Legacy CM + CA API"] --> B["ETL & QA Pipeline (DuckDB + Polars) - ISIN Master + Dual CA Adjust + EQ/Liquidity/Circuit Masks"]
    B --> C1["Train Partition (2020-2023) - Mounted RO into Sandbox"]
    B --> C2["Holdout Partition (2024-2026) - Physically Unmounted / Locked"]

    M["Strategy Miner (Pre-registered Grid / Symbolic GP / Optional LLM)"] --> S["Sandbox Gate - AST Check + bwrap/systemd-run + Causality Perturbation Test"]
    C1 --> S
    S --> V["Stage 1: Vectorized Screener (NumPy/Numba) - Engine-forced t+1 Shift + Proportional India Costs"]
    V --> R[("Append-Only Trial Registry - SQLite Metadata + T x N Returns Parquet")]

    R --> G["Statistical Guardrails (Train Window) - ONC N_eff -> DSR & MinBTL + CSCV PBO + Hansen SPA"]
    G --> E["Stage 2: Event-Driven Verifier - Integer Shares + Exact 2026 STT/DP/Circuit Locks"]
    E --> F{"Freeze Registry & Unlock Holdout?"}
    C2 --> F
    F --> O["Final OOS Evaluation (2024-2026) - IS vs OOS Decay Curve + Net DSR Report"]
```

### 4.4 Phased build plan (4–6 week course timeline)

| Phase | Duration | Concrete Deliverables & Exit Gate |
|---|---|---|
| **Phase 0: Setup & Pre-registration** | Days 1–3 | Initialize `uv` project; verify local Linux sandbox binary (`bwrap` or `podman`); write and git-commit **`configs/experiment_01.yaml`** (pre-registering exact universe rules, strategy families, trial budgets $N \in \{10, 50, 200, 1000\}$, cost schedule, and primary metrics **before** downloading data). |
| **Phase 1: India Data Pipeline & QA** | Week 1 | Build throttled NSE archive downloader (~1 req/s, resumable); ingest 2020–2026 daily cash files (`sec_bhavdata_full` + ISIN bridge + `ind_close_all` + CA API); run dual-CA audit (`prev_close` vs CA API); emit `equity_daily.parquet` and physically split `train_2020_2023` vs `holdout_2024_2026`. **Exit gate:** spot-check 10 known splits/bonuses/renames (`UNITDSPR`, `HDFCBANK`, `RELIANCE`, `TCS`, `IRCTC`, `TATASTEEL`) for zero artificial return spikes. |
| **Phase 2: Cost Model, 2-Stage Engine & Causality Gate** | Week 2 | Implement `costs.py` (exact 2026 NSE delivery/intraday table + unit tests matching Zerodha's brokerage calculator to the paisa); build Stage 1 vectorized screener + Stage 2 event verifier + `causality_test` (future-perturbation check) + SQLite Trial Registry. **Exit gate:** intentionally buggy lookahead strategy is auto-rejected; buy-and-hold Nifty benchmark reconciles within < 5 bps between Stage 1 and Stage 2. |
| **Phase 3: Statistical Guardrails & Sandbox** | Week 3 | Implement `dsr.py` (DSR, MinBTL, ONC $N_{\text{eff}}$), `pbo.py` (16-block CSCV), `cv.py` (Purged & Embargoed K-Fold), and `multiple_testing.py` (`arch.bootstrap.SPA`). Wire `ast_guard.py` + `bwrap_runner.py`. **Exit gate:** Monte Carlo sanity test on pure white-noise synthetic returns verifies that `DSR` rejects false positives at ~95% and `PBO` converges to $\ge 0.50$. |
| **Phase 4: Experiment 1 Execution & Write-Up** | Weeks 4–5 | Run pre-registered strategy mining sweeps on `2020–2023` across escalating trial budgets ($N = 10, 50, 200, 1{,}000$; optional symbolic GP / LLM miner comparison); compute Stage 2 event verification & cost sensitivity (`0×` to `2×` slippage); **freeze registry**, run **one single** holdout evaluation on `2024–2026`, and generate the centerpiece paper plots: (1) empirical IS vs OOS Sharpe degradation by $N_{\text{eff}}$, (2) CSCV logit distribution & PBO, (3) gross vs net-of-Indian-costs attrition, and (4) DSR pass rate. |

---

## 5. Key References & Primary Sources

- **Statistical Overfitting & Multiple Testing:**
  - Bailey, D. H., Borwein, J. M., López de Prado, M., & Zhu, Q. J. (2014). *Pseudo-Mathematics and Financial Charlatanism: The Effects of Backtest Overfitting on Out-of-Sample Performance.* Notices of the AMS, 61(5), 458–471. **[Strong]**
  - Bailey, D. H., & López de Prado, M. (2014). *The Deflated Sharpe Ratio: Correcting for Selection Bias, Backtest Overfitting, and Non-Normality.* Journal of Portfolio Management, 40(5), 94–107. **[Strong]**
  - Bailey, D. H., Borwein, J. M., López de Prado, M., & Zhu, Q. J. (2017). *The Probability of Backtest Overfitting.* Journal of Computational Finance, 20(4), 39–69. **[Strong]**
  - López de Prado, M. (2018). *Advances in Financial Machine Learning.* Wiley (Ch. 7 Cross-Validation in Finance, Ch. 11–14 Backtesting & DSR). **[Strong]**
  - López de Prado, M., & Lewis, M. J. (2019). *Detection of False Investment Strategies Using Unsupervised Learning Methods.* Journal of Portfolio Management, 45(4), 107–120 (ONC clustering for $N_{\text{eff}}$). **[Strong]**
  - White, H. (2000). *A Reality Check for Data Snooping.* Econometrica, 68(5), 1097–1126; Hansen, P. R. (2005). *A Test for Superior Predictive Ability.* JBES, 23(4), 365–380 (implemented in `arch.bootstrap.SPA`). **[Strong]**
- **Spread & Market Impact:**
  - Corwin, S. A., & Schultz, P. (2012). *A Simple Way to Estimate Bid-Ask Spreads from Daily High and Low Prices.* Journal of Finance, 67(2), 719–760; Abdi, F., & Ranaldo, A. (2017). *A Simple Estimation of Bid-Ask Spreads from Daily Close, High, and Low Prices.* RFS, 30(12), 4437–4480. **[Strong]**
- **AI / Automated Factor Mining:**
  - Microsoft Research Asia (2025). *R&D-Agent for Quantitative Finance (RD-Agent(Q))* (`microsoft/RD-Agent`, `microsoft/qlib`). **[Strong engineering / Contested alpha claims]**
  - Shi, H., et al. (2025). *AlphaForge: A Framework to Mine and Dynamically Combine Formulaic Alpha Factors.* AAAI-25. **[Contested]**
- **India Regulatory & Market Infrastructure (verified 1 Dec 2026 ✅):**
  - SEBI Circular `SEBI/HO/MRD/TPD-1/P/CIR/2024/92` (*Charges levied by Market Infrastructure Institutions — True to Label*, effective 1 Oct 2024).
  - Union Budget 2026 Finance Act STT schedule (effective 1 Apr 2026 — cash equity delivery `0.1%` buy/sell and intraday `0.025%` sell unchanged; F&O STT hiked).
  - NSE UDiFF Cash Market specification (`BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip`, cutover 8 Jul 2024) & Zerodha published fee schedule (NSE CM `0.00307%` incl. `0.0001%` IPFT, SEBI `0.0001%`, Stamp `0.015%`/`0.003%`, DP `₹13 + 18% GST = ₹15.34/scrip`).
