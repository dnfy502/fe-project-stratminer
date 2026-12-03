# 06 — Track 2 Research: Building a "Fake Internet" (Point-in-Time Research Sandbox)

Compiled **1 Dec 2026**. Extends `01-evidence-baseline.md` and `04-track-mapping.md` for **Track 2 / Experiment 2**: giving an LLM trading agent a realistic, searchable web and filings environment per simulated timestamp $t$, **without** leaking future information — and with controlled leakage dials to measure how much apparent alpha leakage manufactures.

Verification convention: ✅ = endpoint/tool empirically tested and observed on 1 Dec 2026. ⚠️ = secondary source or unverified locally.

---

## 1. Why naive "historical web search" fails — the empirical case

Before building a fake internet, the literature now gives a decisive reason why you **cannot** just hand an agent a live web-search API with a `before:YYYY-MM-DD` date filter:

- **[Strong] El Lahib, Xia, Li, Wang & Pi (2026, ACL / `arXiv:2602.00758`)** — *Temporal Leakage in Search-Engine Date-Filtered Web Retrieval*:
  - Using pre-cutoff date filters on live search engines, **71% of Google queries** (`before:`) and **81% of DuckDuckGo queries** returned at least one page with major post-cutoff leakage.
  - **41% (Google)** and **55% (DuckDuckGo)** directly revealed the final future outcome.
  - Feeding those "date-filtered" pages into an LLM forecaster inflated its Brier score from **0.24** (truly leak-free) to **0.10** (leaky).
  - **Four root causes:** (1) retroactively edited/updated live articles keeping their original publish date, (2) dynamic "related stories / trending" sidebars rendered at fetch time, (3) broken or missing publish metadata, and (4) absence/ranking signals from post-cutoff web graphs.

- **[Strong] Wang (Nov 2026, `arXiv:2611.19530` & `arXiv:2611.22177`)** — **`rta-bench-1`** (*LLM Trading Agents Earn Beta, Not Alpha* & *The Only Edge Was Memorized in Training*):
  - Enforces minute-level headline timestamps (fixing calendar-date joining that leaks post-close news into same-day close decisions) and decomposes returns into multi-factor beta vs. alpha.
  - Finding: general-purpose LLM trading agents earn **beta, not alpha**; once training-set memorization and lookahead are removed, stock selection performs no better than random same-sector picks.

- **[Strong] Recent contamination-aware trading benchmarks (2025–2026):**
  - **StockBench** (Chen et al., `arXiv:2510.02209`) — multi-month, post-cutoff sequential stock trading; most LLM agents fail to beat buy-and-hold.
  - **LiveTradeBench** (Yu, Li & You, `arXiv:2511.03628`) — evaluates agents strictly on *live* streaming prices/news (US stocks & Polymarket) to eliminate historical leakage entirely; general LLM arena rank does not predict trading performance.
  - **AI-Trader** (Fan et al., `arXiv:2512.10971`) — live, uncontaminated benchmark across US equities, China A-shares, and crypto; risk management dominates raw reasoning scale.

**Takeaway:** A credible Track 2 harness **must abandon live web search entirely** during replay and serve an **immutable, frozen, local "Fake Internet"** gated by simulated time $t$.

---

## 2. Two independent leakage channels to separate

A fake internet alone does **not** make an LLM backtest clean. Two orthogonal channels exist:

| Channel | What leaks | Solved by Fake Internet? | How to control |
|---|---|---|---|
| **1. Environmental / Retrieval Leakage** | Future news, edited articles, future sidebars, `yfinance Adj Close` rewrites, today's Nifty 50 list, post-close news joined to open | **Yes** — this is what the Fake Internet enforces | Strict `published_at <= t AND crawled_at <= t`, stripped HTML/sidebars, unadjusted bhavcopy, OS-level network isolation |
| **2. Parametric / Weight Contamination** | The LLM memorized 2020–2025 market crashes, earnings surprises, and corporate scandals during pretraining | **No** — lives inside model weights | Pair with **strictly post-cutoff dates** (use an older open-weight model with a known earlier cutoff) OR **forward live-capsule collection** |

### Why entity anonymization alone is unreliable
Masking tickers/dates (`RELIANCE` → `CORP_A`, shifting years) is a useful secondary stress test, **not** a primary guarantee:
- Recent evaluations show frontier LLMs perform **structural de-anonymization** — reconstructing identity and macro era from distinctive numerical fingerprints (revenue scales, crisis volatility spikes, specific regulatory phrasing or CEO quotes).
- **Better zero-budget strategy (viable on this machine):** Run a local open-weight model via **Ollama** (verified installed ✅; machine has **31 GiB RAM**, ~19 GiB free ✅) whose training cutoff is cleanly **earlier** than your test window — e.g., a 2024–early-2025 cutoff 7B–14B model (such as Qwen2.5 or Llama 3.1) evaluated on **late-2025 to Nov 2026** NSE data. That gives **12–18 months of genuinely post-cutoff Indian market history** at $0 API cost, *and* lets you run the exact same model on 2023–2024 to measure parametric contamination directly.

---

## 3. Zero-budget corpus sources for an Indian "Fake Internet"

All endpoints below were checked on **1 Dec 2026** under the zero-budget constraint (no paid news APIs, no AWS egress bills, fitting comfortably inside the machine's **54 GB** free disk space ✅).

### 3.1 Historical News Archive — Common Crawl (`CC-NEWS` + `CC-MAIN`) — **Best Primary Source**

Raw `CC-NEWS` WARC files on `https://data.commoncrawl.org/crawl-data/CC-NEWS/YYYY/MM/` are free and timestamped to the exact second (`CC-NEWS-20261130233832-00136.warc.gz`) ✅ — **341 WARC files in Nov 2026 alone** ✅. However, **each compressed WARC file is ~1.0 GB** ✅ (~340 GB/month), so downloading full WARCs locally is impractical.

**The zero-budget, low-disk workaround (verified working ✅):**
Use **pre-built Parquet/CDX indices** on Hugging Face + **HTTP `Range` requests** (or pre-extracted Parquet shards) to pull *only* Indian financial domains (`economictimes.indiatimes.com`, `moneycontrol.com`, `livemint.com`, `business-standard.com`, `financialexpress.com`, `thehindubusinessline.com`, `ndtvprofit.com`, `reuters.com`):

| Source | Status (1 Dec 2026) | Coverage | Why it works for a Fake Internet |
|---|---|---|---|
| **Infini-News Corpus** (`ruggsea/infini-news-corpus`, `arXiv:2605.18337`) | ✅ HTTP 200, public, **ungated** | `year=2016` → `year=2026` Parquet shards | Already extracted with `trafilatura` (strips nav/sidebars!), carries exact WARC crawl timestamps + URL provenance. Query remote Parquet shards by domain/date via DuckDB `httpfs` without downloading terabytes. |
| **Infini-News Index** (`ruggsea/infini-news-index`) | ✅ HTTP 200, public, **ungated** | 1.3B CC-NEWS articles | FM-index for fast substring/keyword discovery across the full archive. |
| **CC-NEWS Community CDX/Parquet Index** (`brian-learns/cdx-cc-news`) | ✅ HTTP 200, public, **ungated** | `year=2016` → `year=2026` Parquet + CDXJ | Maps `(url, crawl_timestamp)` → `(warc_filename, offset, length)`. Filter to Indian finance domains in DuckDB, then fetch only those exact 5–50 KB WARC records via HTTP `Range` from `data.commoncrawl.org`. |
| **Common Crawl `CC-MAIN` Parquet URL Index** (`cc-index-table.paths.gz`) | ✅ HTTP 200 (`CC-MAIN-2026-47`) | Monthly crawls since 2008 | Good for broader web pages (company investor pages, macro reports). Note: the live HTTP CDX server (`index.commoncrawl.org`) returned intermittent `502`/`504` on wildcard queries ✅ — always prefer the Parquet index over live CDX HTTP queries. |

> **Disk budget estimate:** Filtering 12–18 months of `Infini-News` / `cdx-cc-news` to ~8 Indian financial domains yields ~50,000–200,000 clean articles — roughly **150–500 MB** in SQLite/Parquet.

### 3.2 Point-in-Time Encyclopedic / Company Reference — Wikipedia Revision API
- **Endpoint:** `https://en.wikipedia.org/w/api.php?action=query&titles=<Page>&prop=revisions&rvstart=<ISO_UTC>&rvdir=older&rvlimit=1`
- **Status:** ✅ HTTP 200 verified (`Reliance_Industries` strictly before `2024-01-01T00:00:00Z` returned `revid=1192780992`, `2023-12-31T08:12:53Z`).
- **Role in Fake Internet:** Lets the agent look up a company's business segments, subsidiaries, or macro background **strictly as written before $t$** — preventing leaks of later mergers, demergers, or defaults.

### 3.3 Regulatory, Macro, and Exchange Filings (India)
| Source | Status (1 Dec 2026) | Notes & caveats |
|---|---|---|
| **RBI Press Releases RSS** (`rbi.org.in/pressreleases_rss.xml`) | ✅ HTTP 200 | Clean XML feed with timestamps; ideal for macro/MPC policy context in forward collection. |
| **SEBI RSS** (`sebi.gov.in/sebirss.xml`) | ✅ HTTP 200 | Regulatory circulars, orders, and enforcement actions. |
| **Indian Markets RSS** (Moneycontrol `marketreports.xml`, ET Markets `1977021501.cms`, LiveMint `/rss/markets`) | ✅ All HTTP 200 | Live feeds only (recent items); ideal for an append-only **Forward Time-Capsule Collector** (see §5). |
| **NSE & BSE Corporate Announcements JSON APIs** (`/api/corporate-announcements`, `api.bseindia.com/.../AnnSubCategoryGetData/w`) | ❌ HTTP 403 via plain Python `urllib` ✅ | Strict Akamai/Cloudflare WAF enforcement. Do **not** build a brittle scraper that fights bot protection; use exchange announcements only if fetched cleanly via a sanctioned client or forward browser/RSS capture, and treat CC-NEWS + RBI/SEBI + bhavcopy as the reliable backbone. |

### 3.4 Secondary / Fallback Archives (and Why Not to Rely on Them)
- **GDELT v2:**
  - `GDELT DOC 2.0` JSON API is capped at **3 months** rolling history ⚠️ and timed out on SSL handshake in test ✅.
  - Raw 15-min files (`data.gdeltproject.org/gdeltv2/lastupdate.txt`) return **HTTP 200 ✅**, and historical GKG (2015+) is on Google BigQuery (`gdelt-bq.gdeltv2.gkg_partitioned`, 1 TB/mo free tier — **must** filter by `_PARTITIONTIME` or one unfiltered scan burns the free tier).
  - **Catch:** GDELT only stores URLs/metadata/tone, not article bodies. Fetching old URLs from live news sites today re-introduces **edited-page and sidebar leakage**! Only useful as a URL discovery layer paired with Wayback/CC snapshots.
- **Wayback Machine CDX API (`web.archive.org/cdx/search/cdx`):**
  - Returned **HTTP 503** on a single test query ✅. Heavily rate-limited and frequently overloaded; treat as a slow manual fallback only, never a bulk corpus source.

---

## 4. Architecture of the "Fake Internet"

### 4.1 Core Invariant: Dual-Timestamp Temporal Firewall

Every document $d$ stored in the Fake Internet MUST carry **two** UTC timestamps:
1. `published_at_utc` — extracted publication / broadcast time (converted carefully from IST `UTC+05:30` to UTC).
2. `crawled_at_utc` — immutable capture time from the WARC header / RSS poll time / Wikipedia revision timestamp.

Define the effective availability timestamp:
$$\text{available\_at}(d) = \max(\text{published\_at\_utc}(d),\ \text{crawled\_at\_utc}(d))$$

Wait — why `max` instead of `published_at`?
- If an article was published on 10 Jan 2026 (`published_at = Jan 10`) and crawled on 10 Jan 2026 at 14:05 (`crawled_at = Jan 10 14:05`), it becomes visible at `14:05`.
- If an article was published on 10 Jan 2026, **updated** on 12 Jan 2026 with "Update: Stock plunged 15% the next day", and crawled on 12 Jan (`crawled_at = Jan 12`), using `published_at` would **leak Jan 12 into Jan 10**! Using `crawled_at <= sim_now` guarantees **zero future bytes can ever exist inside the document body**.
- For strict causality, every query requires:
  $$\text{published\_at\_utc} \le t_{\text{sim}} \quad \text{AND} \quad \text{crawled\_at\_utc} \le t_{\text{sim}}$$

### 4.2 Two Delivery Architectures (Compare & Pick)

#### Option A (Recommended): Time-Gated Local Tool / MCP Server + OS Network Isolation
Instead of emulating DNS/TLS/HTML rendering, give the LLM agent a clean set of **research tools** backed by a single local **SQLite FTS5** (verified `3.54.1` with `FTS5` ✅) or **Tantivy** index + DuckDB market store:
- `search_news(query, domain=None, days_back=7, limit=10)` → runs BM25 search strictly over `WHERE available_at_utc <= :sim_now` (and `>= :sim_now - days_back`), returning title, domain, publish timestamp, URL, and snippet.
- `open_article(url)` → returns the `trafilatura`-cleaned markdown body of that exact pre-$t$ capture (zero sidebars, zero "related posts", zero "X days ago" relative strings!).
- `search_wiki(entity)` → returns the Wikipedia revision strictly prior to `sim_now`.
- `get_market_data(symbol, lookback_days=20)` → returns **unadjusted** daily bhavcopy OHLCV + delivery % + FII/DII flows strictly for `trade_date < sim_date` (plus today's open if simulating intraday/open entry).
- `submit_order(symbol, side, qty, rationale)` → logged with decision timestamp strictly before the execution bar.

**Hard Isolation Guarantee:** Run the agent worker inside `bwrap --unshare-net` (verified installed at `/usr/bin/bwrap` ✅) or `docker run --network=none` ✅, communicating *only* with the Fake Internet server over a Unix domain socket or local MCP stdio pipe. The agent **physically cannot reach the live internet** even if it tries.

#### Option B (Optional Extension): Real HTTP/HTTPS Proxy (`mitmproxy` + `pywb`)
If you ever want to test an off-the-shelf browser agent (e.g., Playwright/browser-use) that expects real HTTP URLs and rendered HTML:
- Run a local **`pywb`** (Python Wayback) replay server over local WARC/CDXJ archives with `closest` capped at `sim_now`, fronted by a **`mitmproxy`** addon inside an isolated network namespace.
- Requests to `https://search.fake/` serve a synthetic HTML search-results page backed by SQLite FTS5; requests to archived URLs serve the frozen WARC capture (with JS/external subresources blocked and `<aside>`/related-links stripped); any URL not captured $\le t$ returns a clean `404`.
- **Verdict:** Cool demo, but adds heavy HTML/JS fragility with zero extra scientific validity over Option A. Build **Option A** first.

### 4.3 Local Search Engine Choice (BM25 + Subtle IDF Leakage)

From local benchmarks and machine capabilities:
- **SQLite FTS5** (built into Python `sqlite3` `3.54.1` ✅, zero extra server): Best default for 50k–500k articles. Single portable `.db` file holding `articles`, `articles_fts` (BM25), `wiki_revisions`, and `agent_traces`. Latency ~5–30 ms per query.
- **Tantivy (`tantivy-py`)**: Drop-in upgrade if corpus exceeds ~500k–1M documents (<1 ms latency, Lucene-grade analyzers and native fast-field timestamp range filters).
- **Subtle Leakage Caveat — Corpus-Wide IDF:** In a single FTS5 table covering 2025–2026, BM25's Inverse Document Frequency (IDF) is computed across *all* rows in the table before your `WHERE available_at_utc <= :sim_now` filter runs. In theory, a term that explodes in frequency *after* $t$ gets slightly lower IDF *before* $t$.
  - **Practical severity:** Negligible for coarse trading decisions, **but worth explicitly noting in the report** as a methodological detail!
  - **Clean fix if you want 100% purity:** Partition FTS5 tables by month (or build rolling per-quarter FTS5 indices) so BM25 statistics never see future months.

### 4.4 Document Sanitization Pipeline (Critical Anti-Leakage Hygiene)
Before any archived HTML enters the Fake Internet database:
1. Extract main article text only with **`trafilatura`** (or use `Infini-News`'s already-cleaned text) — strips "Most Read", "Related Markets News", stock ticker widgets, and comment sections that often get injected dynamically.
2. **Reject or flag** URLs whose `crawled_at_utc - published_at_utc > 48 hours` (catches silently updated "live market blogs" and revised earnings recaps!).
3. Normalize all timestamps to explicit IST/UTC strings; strip any relative date strings ("Updated 2 hours ago").
4. Deduplicate syndicated wire copies (PTI / Reuters) using content hash / SimHash so search results aren't flooded with 10 copies of one headline.

---

## 5. Two Complementary Operating Modes for Experiment 2

| Mode | Time Window | Data Source | Strengths | Weaknesses |
|---|---|---|---|---|
| **Mode A: Historical Replay ("Time Machine")** | e.g., **Jul 2025 – Nov 2026** (or **Jan 2024 – Nov 2026**) | `Infini-News` / `cdx-cc-news` Indian finance slice + Wikipedia PIT + NSE bhavcopy + FII/DII | Immediate 12–24 months of backtest history; supports controlled pre-cutoff vs. post-cutoff comparison right away | Requires careful model-cutoff selection (use a pre-Jul-2025 open-weight model for clean OOS) |
| **Mode B: Live Forward Time-Capsule** | **Dec 2026 → course deadline** (4–12 weeks) | Daily cron archiving Moneycontrol/ET/LiveMint/RBI/SEBI RSS + NSE bhavcopy + FII/DII append-only | **100% zero parametric leakage AND 100% zero environmental leakage** — mathematically unfakeable (same principle as LiveTradeBench) | Short calendar horizon (low statistical power alone) |

**Best design:** Run **Mode A** for statistical depth + controlled leakage ablations, and start a lightweight **Mode B** daily cron collector immediately so your final write-up also includes a genuinely forward, strictly out-of-sample live-capsule evaluation!

---

## 6. Experiment 2 Blueprint: The 5-Dial Leakage Ablation

The Fake Internet directly operationalizes `05-conclusions.md`'s Experiment 2 by exposing a single configuration parameter `leakage_mode` on the Fake Internet server — keeping the **exact same agent prompt, tools, universe, and Indian transaction cost model** constant across all runs:

| Dial | Configuration | Leakage Channel Tested | Expected Empirical Signature |
|---|---|---|---|
| **Dial 0 (Clean)** | Post-cutoff local model (e.g., 2024–early-2025 cutoff) + `published_at <= t_open AND crawled_at <= t_open` + `trafilatura`-cleaned text + unadjusted bhavcopy | **None** (true baseline) | Underperforms or matches buy-and-hold net of Indian costs; alpha ≈ 0 (replicating FINSABER / `rta-bench-1`) |
| **Dial 1 (Parametric)** | Same airtight Fake Internet, **pre-cutoff** dates (e.g., 2023–2024) or a newer post-2026 model | **Weight memorization** | Sharpe / hit rate jumps despite identical tool constraints (replicating *Profit Mirage*) |
| **Dial 2 (Calendar Join)** | Relax cut from `09:15 IST` open to `date(published_at) <= trade_date` (allows intraday + post-close news into same-day decision) | **Timestamp misalignment** | Significant phantom alpha on earnings/event days (replicating `rta-bench-1`'s calendar-join finding) |
| **Dial 3 (Dirty Web / Live Fetch)** | Allow `crawled_at > t` re-crawled pages (updated articles + sidebars) or `yfinance Adj Close` | **Search-filter / revision leakage** | Reproduces El Lahib et al.'s (2026) leakage inflation locally |
| **Dial 4 (Oracle Lookahead)** | Shift firewall forward (`available_at <= t + 1d` or `t + 5d`) | **Explicit future leak** (FinAgent-bug analog) | Upper-bound Sharpe ceiling; calibrates the dollar/Sharpe value of 1 day of future information |

### Bonus Control: Single-Shot Classifier vs. Research Agent
Following `01-evidence-baseline.md` §2.3 (Lopez-Lira & Tang vs. agent scaffolding), run **two agent architectures** under Dial 0:
1. **Single-shot classifier:** One headline batch → `BUY / HOLD / SELL` JSON.
2. **Multi-step research agent:** Iterative `search_news` → `open_article` → `search_wiki` → `get_market_data` → trade decision.

Comparing (1) vs. (2) tests directly whether agentic web research over the Fake Internet adds signal or merely adds latency, tokens, turnover, and degrees of freedom.

---

## 7. Minimal Viable Stack & Phased Build Plan

**Tech stack (100% zero-budget, local Linux):**
- **Ingestion:** Python + `duckdb` (streaming remote Parquet from `ruggsea/infini-news-corpus` or `brian-learns/cdx-cc-news`) + `trafilatura` + `warcio` (if pulling raw WARC byte ranges) + `feedparser` (for Mode B RSS collector).
- **Fake Internet Store:** Single **SQLite 3.54 (`FTS5`)** database (monthly-partitioned FTS tables if testing IDF purity) + shared **DuckDB/Parquet** market store from Track 1.
- **Serving & Isolation:** Local Python **MCP server** (or FastAPI on Unix socket) enforcing `sim_now` and `leakage_mode`; agent executed with `bwrap --unshare-net` (or Docker `--network=none`).
- **LLM Backbone:** Local **Ollama** (zero API cost, deterministic `seed` + `temperature=0`, pinned weights, known pretraining cutoff — e.g., `qwen2.5:7b`/`14b` or `llama3.1:8b` for post-cutoff 2025–2026 replay), plus optional comparison against a newer model for Dial 1.
- **Audit Log:** Append-only JSONL trace recording every `(sim_now, tool_name, query, returned_doc_ids, max_doc_timestamp, model_reasoning, order)` — enabling an automated **Leakage Auditor** script that mathematically verifies `max(doc.available_at_utc) <= decision_timestamp` on 100% of Dial 0 runs.

**Phased build:**
1. **Phase 1 (Data slice):** Query 1 month of `ruggsea/infini-news-corpus` (e.g., Nov 2025) in DuckDB to measure exact Indian financial domain article counts & quality; simultaneously start the Mode B daily RSS + RBI + SEBI + bhavcopy cron job.
2. **Phase 2 (Fake Internet MVP):** Load 6–12 months of Indian finance news + PIT Wikipedia into SQLite FTS5; expose `search_news`, `open_article`, `search_wiki`, `get_market_data` with `sim_now` + `leakage_mode` dials + automated Leakage Auditor.
3. **Phase 3 (Replay & Ablation):** Run single-shot vs. multi-step agent on a small liquid universe (e.g., 15–20 NSE large-caps or Nifty 50 proxy) across Dials 0–4; record cost-adjusted returns, turnover, factor-adjusted alpha, and leakage-attributable Sharpe delta.
