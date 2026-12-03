# Verification Scorecard — t1-deliv_softflow_m12_hold90-4564b6b8cfeb

- **Strategy:** deliv_softflow_m12_hold90
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.990 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.655 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 34.0% | 1.59 | -32.6% | 2.55 | 323 |
| `statutory` | 33.2% | 1.55 | -32.6% | 2.55 | 337 |
| `base` | 30.7% | 1.46 | -32.6% | 2.55 | 339 |
| `stress` | 28.1% | 1.35 | -32.7% | 2.56 | 342 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 30.7% | 13.7% |
| Sharpe | 1.46 | 0.75 |
| Profit Factor | 3.57 | 1.15 |
| Win Rate | 58.4% | 55.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 30.7% | 1.46 | -32.6% |
| `next_close` | 30.8% | 1.46 | -32.5% |
| `t2_open` | 31.4% | 1.48 | -31.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 32.7% | 1.26 | -32.6% | 250 |
| 2021 | 37.6% | 1.73 | -12.5% | 248 |
| 2022 | 8.9% | 0.55 | -18.0% | 248 |
| 2023 | 47.1% | 2.87 | -7.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 46.8% | 2.35 | -14.4% | 786 |
| bear_sideways | -17.7% | -0.55 | -30.9% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 17/339 trades (sharpe 0.75) |
| execution_delay | PASS | edge survives T+2 execution (102% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.46 vs threshold 0.00 |
| min_trades | PASS | 339 trades vs minimum 30 |
| min_exposure | PASS | exposure 96% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 36% of gains; 100% of years positive |
| dsr | PASS | DSR 0.990 vs minimum 0.95 |
| pbo | FAIL | PBO 0.655 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
