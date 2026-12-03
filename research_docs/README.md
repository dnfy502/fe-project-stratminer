# AI Day Trading: Research Dossier

Compiled **11 Nov 2026** for a quantitative finance course project.

Scope is deliberately split into two testable tracks, because they fail for different reasons:

| Track | What it is | Primary failure mode |
|---|---|---|
| **Track 1** | Algo trading / strategy mining — systematic or ML-driven strategy discovery, evaluated by backtest or paper | **Overfitting** (statistical, measurable) |
| **Track 2** | An AI (LLM agent) trading live in real time on available data — tested by paper trading or bar-by-bar replay | **Leakage** (temporal integrity, hard to audit) |

Constraint carried throughout: **zero budget, India-based, backtests only, no real capital.**

## Files

| File | Contents | Status |
|---|---|---|
| `01-evidence-baseline.md` | Retail trading baseline + full evidence base for Track 1 and Track 2 | Reference |
| `02-microstructure.md` | Why the structure of intraday markets works against slow systems | Reference |
| `03-india-data-feasibility.md` | Verified free data sources, pricing, limits, and landmines (India focus) | Reference |
| `04-track-mapping.md` | What each track needs from data; minimum viable datasets; timestamp safety | Reference |
| `05-conclusions.md` | Verdicts, suggested project framing, numbers to cite | Reference |
| `06-track2-fake-internet-research.md` | "Fake Internet" time-travel corpus, 5-dial temporal firewall MCP, local LLM replay architecture | **Parked** (saved for later resumption) |
| `07-track1-mining-platform-research.md` | Strategy mining platform: NSE data layer, 2-stage backtester, Indian costs, DSR/PBO guardrails, sandboxing | **Active** |

## Current Working Decisions (1 Dec 2026)

- **Active focus:** Track 1 (Strategy Mining Platform) on **medium-term NSE cash equities** (swing / multi-day to multi-week horizon; single stocks rather than trading indices directly, using indices only for benchmarks/regime filters).
- **Data:** NSE daily bhavcopies (survivorship-aware ISIN universe) + **Zerodha Kite Connect API** (for longer daily history / optional intraday equity bars; note Kite does not serve expired options).
- **Two-tier evaluation:**
  - **Tier 1 (Fast Mining):** Loose/light friction for rapid exploration and trial logging.
  - **Tier 2 (Verified Backtest):** Full Indian statutory + DP fees, `1×/2×` slippage stress, circuit-lock blocking, future-perturbation causality check, top-5% best trades removal, parameter stability, and statistical overfitting gates (DSR, PBO, locked holdout).
- **Parked:** Track 2 (LLM agent + fake-internet temporal replay) is fully documented in `06-track2-fake-internet-research.md` and parked until ready to resume.

## Evidence tiers used

- **[Strong]** — peer-reviewed, large sample, replicated or replication-resistant
- **[Contested]** — published but disputed, confounded replication, or single-source
- **[Marketing]** — demo-scale evaluations presented as results

## Verification convention (data files)

- ✅ — the page or endpoint was fetched and observed working on 11 Nov 2026
- ⚠️ — secondary source or inference, not confirmed on the vendor page

## What this dossier is not

- Not financial advice, and not a claim that any strategy here is profitable.
- Not a codebase. It is research context; the harness is deliberately undesigned here.
- Not a literature review by an expert. It is a curated evidence map with citations, assembled for coursework.
