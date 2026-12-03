# Verification Scorecard — t1-e2c_mom_leaders-3b5e947fb4b0

- **Strategy:** e2c_mom_leaders
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 24

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.919 |
| Effective trials ($N_{\text{eff}}$) | 4.00 |
| CSCV PBO | 0.424 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.2% | 1.28 | -24.8% | 2.77 | 650 |
| `statutory` | 18.4% | 1.22 | -25.6% | 2.78 | 654 |
| `base` | 15.8% | 1.08 | -26.9% | 2.80 | 649 |
| `stress` | 13.1% | 0.91 | -28.0% | 2.80 | 650 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.8% | 2.3% |
| Sharpe | 1.08 | 0.23 |
| Profit Factor | 1.99 | 1.04 |
| Win Rate | 50.8% | 55.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.8% | 1.08 | -26.9% |
| `next_close` | 16.2% | 1.10 | -26.0% |
| `t2_open` | 16.4% | 1.10 | -25.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 16.6% | 1.05 | -20.5% | 250 |
| 2021 | 43.0% | 2.36 | -9.6% | 248 |
| 2022 | -15.0% | -0.96 | -23.9% | 248 |
| 2023 | 27.0% | 2.30 | -7.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 29.4% | 1.95 | -15.3% | 786 |
| bear_sideways | -25.1% | -1.54 | -21.8% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 33/649 trades (sharpe 0.23) |
| execution_delay | PASS | edge survives T+2 execution (103% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.08 vs threshold 0.00 |
| min_trades | PASS | 649 trades vs minimum 30 |
| min_exposure | PASS | exposure 69% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 48% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.919 vs minimum 0.95 |
| pbo | FAIL | PBO 0.424 vs maximum 0.30 |

**Gates passed:** 6/9  •  **Overall:** FAIL
