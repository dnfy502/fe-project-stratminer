# Verification Scorecard — t1-e2c_eq_trendgate-e53f63a80b8b

- **Strategy:** e2c_eq_trendgate
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 36

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.988 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.471 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.2% | 1.55 | -16.5% | 1.93 | 702 |
| `statutory` | 20.6% | 1.51 | -16.6% | 1.93 | 710 |
| `base` | 18.3% | 1.37 | -18.7% | 1.93 | 722 |
| `stress` | 16.1% | 1.22 | -21.0% | 1.93 | 710 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 18.3% | 6.1% |
| Sharpe | 1.37 | 0.53 |
| Profit Factor | 2.58 | 1.10 |
| Win Rate | 68.8% | 55.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 18.3% | 1.37 | -18.7% |
| `next_close` | 18.7% | 1.40 | -18.1% |
| `t2_open` | 18.7% | 1.39 | -18.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 12.1% | 1.09 | -16.9% | 250 |
| 2021 | 41.7% | 2.62 | -8.9% | 248 |
| 2022 | -7.8% | -0.53 | -15.1% | 248 |
| 2023 | 34.3% | 2.36 | -8.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 31.7% | 2.22 | -11.6% | 786 |
| bear_sideways | -22.3% | -1.86 | -18.9% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 37/722 trades (sharpe 0.53) |
| execution_delay | PASS | edge survives T+2 execution (102% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.37 vs threshold 0.00 |
| min_trades | PASS | 722 trades vs minimum 30 |
| min_exposure | PASS | exposure 62% / active days 96% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 46% of gains; 75% of years positive |
| dsr | PASS | DSR 0.988 vs minimum 0.95 |
| pbo | FAIL | PBO 0.471 vs maximum 0.30 |

**Gates passed:** 9/10  •  **Overall:** FAIL
