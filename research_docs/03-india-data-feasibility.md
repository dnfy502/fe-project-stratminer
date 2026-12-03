# 03 — India Data Feasibility (Zero Budget)

Verified **11 Nov 2026**. ✅ = fetched and observed working. ⚠️ = secondary source or inference, unconfirmed on the vendor page.

---

## A1. NSE/BSE licensing reality

The [NSE Data Sharing & Usage Policy](https://www.nseindia.com/static/market-data/nse-data-policy) states trading members/subscribers "shall not be permitted to redistribute any Market Data, except as agreed in the Relevant Agreement." ✅

NSE paid **₹40.35 crore** to SEBI in Aug 2025 to settle a data-sharing case ⚠️ — the exchange is currently enforcement-sensitive.

**NSE Market Data Pricing – Domestic, effective 1 April 2026** ([PDF](https://nsearchives.nseindia.com/web/mediaattachment/2026-03/NSE_Pricing_file_-_Domestic_clients_20260309171343.pdf)) ✅:

| Product | Cost (INR, excl. GST) |
|---|---|
| EOD data, Capital Market or F&O | **1,00,000 / year / site** |
| Historical **Trade** Data (CM or F&O) | **1,10,000 / year / site** |
| Historical **Order & Trade** Data (CM/F&O) | **12,50,000 / year / site** |
| Realtime TBT, CM (vendor fixed fee) | 53,00,000 / year + ₹2,100 / user / month |
| Realtime L1 CM (vendor) | 25,50,000 / year + ₹1,145 / user / month |
| 15-min delayed L1, per site | 1,40,000 / year |
| 1-min snapshot (15-min delayed) | 1,20,000 / year / medium |

**Structural point:** NSE's historical-trade product is **₹1.1 lakh/year**, while the daily bhavcopy covering the same prices is **free**. The free file is a published regulatory/reporting artefact; the paid product is the cleaned, licensed, redistributable one. Taking the free file for coursework is normal. **Republishing it as a dataset or product is redistribution.**

---

## A2. Free / cheap Indian equity data

### yfinance (`.NS`) — empirically tested ✅ (yfinance 1.2.0)

| Interval | Actual history returned | Evidence |
|---|---|---|
| `1m` | **~7 calendar days** (2,534 bars for RELIANCE.NS, 2–11 Nov 2026) | ✅ |
| `5m` | **~60 days** (4,393 bars, 14 Aug – 11 Nov) | ✅ |
| `60m` | **~730 days** (3,424 bars) | ✅ |
| `1d` | `max`: RELIANCE 1996-01-01, ^NSEI 2007-09-17, ^INDIAVIX 2008-03-03 | ✅ |

Yahoo's docs say intraday "cannot extend last 60 days" and many guides claim 1m = 30 days. **The observed limit is 7 days.** ✅ Timestamps are **UTC** — 03:45 UTC = 09:15 IST; localise before computing session bars.

Failure modes observed in a single session ✅:
- After a burst of requests, **valid** tickers return `"No data found, symbol may be delisted"` (LTIM.NS did this while RELIANCE.NS worked). It is throttling, not delisting.
- Genuinely dead tickers return the same message: MINDTREE.NS, HDFC.NS, DHFL.NS, JPASSOCIAT.NS → 404
- Renames break continuity: **MCDOWELL-N.NS → 404**; UNITDSPR.NS works with history back to 2002-06
- No SLA, unofficial API, no adjustment metadata beyond `Adj Close`. Yahoo ToS prohibits redistribution.

### NSE bhavcopy — the workhorse ✅

| File | URL pattern | Coverage found |
|---|---|---|
| Full bhavcopy (with delivery %) | `nsearchives.nseindia.com/products/content/sec_bhavdata_full_DDMMYYYY.csv` | **2020-01-01 → today** (2019 = 404) |
| UDiFF CM bhavcopy (zip) | `nsearchives.nseindia.com/content/cm/BhavCopy_NSE_CM_0_0_0_YYYYMMDD_F_0000.csv.zip` | **2024-01-02 → today** (2023 = 404) |
| UDiFF F&O bhavcopy | `nsearchives.nseindia.com/content/fo/BhavCopy_NSE_FO_0_0_0_YYYYMMDD_F_0000.csv.zip` | 2024-01-02 → today |
| Legacy monthly bhavcopy | `content/historical/EQUITIES/YYYY/MON/cmDDMONYYYYbhav.csv.zip` | Works for 2019 (GET 200) — **HEAD returns 503**, so don't health-check with HEAD |

NSE cut over to **UDiFF format on 8 July 2024** ⚠️; old paths stopped updating for current dates. File names change over time — [all-reports](https://www.nseindia.com/all-reports) is the authoritative index ✅. No login, no published rate limit; throttle to ~1 req/sec.

The full bhavcopy is richer than most people realise: it carries `SERIES`, so **T2T/illiquid filtering is reconstructable historically** (06-Nov-2026: 2,746 EQ, 201 BE, 384 SM, 79 ST, 33 BZ) ✅, plus `DELIV_QTY`/`DELIV_PER`.

### Other free NSE endpoints ✅

- **Index history:** `nsearchives.nseindia.com/content/indices/ind_close_all_DDMMYYYY.csv` — 2016 → today; all indices with P/E, P/B, div yield
- **FII/DII:** `https://www.nseindia.com/api/fiidiiTradeReact` (needs `Referer: nseindia.com`) — same-day provisional cash-market flows only
- **Corporate actions:** `/api/corporates-corporateActions?index=equities&from=DD-MM-YYYY&to=DD-MM-YYYY` — returns `exDate`, `isin`, `subject` (split/bonus/dividend)
- **Block deals:** `/api/block-deal` works; bulk-deal endpoint name unconfirmed ⚠️
- **Index constituents:** `/api/equity-stockIndices?index=NIFTY 50` returned 404 in test ⚠️ (has moved)

### Broker APIs (all require a real demat account)

| Broker | Cost | Historical access |
|---|---|---|
| Zerodha Kite Connect | **₹500/month**; `Personal` tier free but orders/portfolio only | Historical candles bundled; minute bars, `continuous=1` for futures ✅ |
| FYERS API | Free; Prime for higher limits | Standard: daily **5 yrs (2021+)**, intraday **1 yr (2025+)**; Prime intraday **5+ yrs**, 500k req/day ✅ |
| Angel One SmartAPI | Free with account ⚠️ | Intraday back to ~2015 ⚠️ |
| Dhan / Upstox | Free with account ✅ | Depth unverified ⚠️ |

Kite Connect at ₹500/mo is the cheapest *legitimate* route to multi-year Indian intraday + continuous futures. Note 2025–26 SEBI algo rules: **static IP required for order placement** (matters for Track 2, not for data pulls).

---

## A3. Survivorship bias

Hard in India, and the binding constraint is **prices, not lists**.

**Practical recipe:** build the universe as the **union of symbols appearing in every daily bhavcopy since 2020** — that captures names that later delisted, because they traded until they didn't.

The problem is **pricing** them: Yahoo deletes delisted tickers ✅, and NSE's bhavcopy keeps only the final day's print, not a history under a stable ID. One practitioner measurement found a current-constituent universe missed ~115 delisted NSE names ⚠️.

Free delisted *lists* exist (NSE/BSE delisted-scrip pages). Free delisted *price history* effectively does not.

In practice: (a) accept survivorship and state it, (b) use index-level data (no survivorship problem), or (c) CMIE Prowess/Capitaline via a college library ⚠️.

---

## A4. India-specific landmines

| Landmine | Detail |
|---|---|
| **Adjusted vs unadjusted** | Bhavcopy is unadjusted with no adjustment factor. yfinance `Adj Close` applies split+dividend adjustment and **rewrites history retroactively**. Joining them silently creates fake gaps at split dates. |
| **Splits / bonus** | Parse corporate-actions `subject` on `exDate` and adjust manually. Face-value changes and bonus ratios are free-text. |
| **Symbol changes** | Verified breakage (MCDOWELL-N → UNITDSPR). **Join on ISIN**, not symbol — UDiFF bhavcopy and the CA API both carry ISIN ✅ |
| **T2T / illiquid** | Filter `SERIES == EQ`; `BE` is T2T (delivery-only, no intraday) |
| **Circuit breakers** | Bhavcopy gives no band. A stock that hit a 5%/10% band shows O=H=L=C and near-zero volume — corrupts momentum signals and fill assumptions |
| **F&O ban period** | No free historical ban list; reconstruct from "no new positions" circulars (manual) ⚠️ |
| **Dual listing on BSE** | NSE and BSE closes differ, volume is split across venues, Yahoo `.BO` is thin. Use NSE only; never compare a `.NS` close to a `.BO` open |

---

## B. Alternative markets

### B5. US equities

| Source | Free tier | Limits | History |
|---|---|---|---|
| yfinance | 1m/5m/60m/1d | 7d / 60d / 730d ✅ | Daily to 1960s–70s ⚠️ |
| Stooq | Daily OHLCV CSV | **Now behind a JS challenge** — plain `curl` returns a browser-verify page ✅ | Long ⚠️ |
| Alpha Vantage | Daily/intraday JSON | **25 requests/day**, 5/min ✅ | 20+ yrs ⚠️ |
| Massive (ex-Polygon) | Free tier, 5 req/min, no card ✅ | EOD + 2 yrs ⚠️ | 2 yrs free |
| Alpaca | **$0**, 200 calls/min, **paper account included** ✅ | IEX realtime via websocket, 15-min delayed via API | 7+ yrs |
| Databento | **$125 credits, expire 6 months** ✅ | Pay-as-you-go after | Tick, 20+ yrs |

### B6. Crypto — the deepest free intraday source

- **Binance** `GET /api/v3/klines` → 200 ✅. 1,000 candles/request, `startTime`/`endTime` pagination. BTCUSDT 1m back to **Aug 2017** ⚠️
- **Coinbase** `brokerage/market/products/{id}/candles` → 200 ✅ (300 candles/request, 1m–1d)
- **Kraken** public OHLC **connection-reset** in test ✅ — treat as unreliable, not gone

India context: Binance is **FIU-IND registered and accessible** ✅. Tax: 30% flat on gains + **1% TDS per transaction** ⚠️ — irrelevant for backtests with no money, but do not paper-trade on an Indian exchange account without understanding it.

### B7. Nifty futures and options

- **EOD:** UDiFF F&O bhavcopy zip ✅ — every contract with O/H/L/C, settle, volume, OI, validity. A complete daily F&O panel.
- **Intraday:** free historical data **does not exist legitimately**. Cheapest route is Kite Connect ₹500/mo with `continuous=1`. Tick data is licensed (TBT ₹53 lakh/yr fixed).

---

## C. Legal note: coursework vs violation

**Fine:**
- Downloading bhavcopy / `ind_close_all` / corporate-actions for personal analysis
- Storing locally
- Publishing **results, charts and code** with attribution
- yfinance / Binance public endpoints within rate limits
- Quoting small extracts in a report

**Violation:**
- Redistributing NSE data wholesale (public GitHub bhavcopy dataset, an API others query, a dashboard with raw prices)
- Reselling derived feeds
- Scraping NSE at volume or bypassing bot protection
- Using Kite Connect data to serve anyone but yourself
- Presenting Yahoo-adjusted prices as exchange data

A public "NSE historical dataset" repo is the clearest red line — and given the ₹40 crore settlement, not a theoretical one.
