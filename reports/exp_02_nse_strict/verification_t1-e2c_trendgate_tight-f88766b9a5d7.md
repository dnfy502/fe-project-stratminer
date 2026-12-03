# Verification Scorecard — t1-e2c_trendgate_tight-f88766b9a5d7

- **Strategy:** e2c_trendgate_tight
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 36

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.989 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.504 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 23.1% | 1.61 | -14.6% | 2.32 | 738 |
| `statutory` | 22.3% | 1.56 | -14.7% | 2.32 | 744 |
| `base` | 19.5% | 1.39 | -16.5% | 2.32 | 745 |
| `stress` | 17.0% | 1.23 | -18.9% | 2.32 | 747 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 19.5% | 5.9% |
| Sharpe | 1.39 | 0.49 |
| Profit Factor | 2.40 | 1.09 |
| Win Rate | 67.4% | 55.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 19.5% | 1.39 | -16.5% |
| `next_close` | 19.8% | 1.41 | -16.3% |
| `t2_open` | 19.7% | 1.40 | -16.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 11.4% | 1.08 | -15.1% | 250 |
| 2021 | 50.4% | 2.82 | -9.5% | 248 |
| 2022 | -6.6% | -0.38 | -15.0% | 248 |
| 2023 | 30.5% | 2.12 | -9.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.5% | 2.19 | -11.7% | 786 |
| bear_sideways | -22.6% | -1.93 | -18.4% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 38/745 trades (sharpe 0.49) |
| execution_delay | PASS | edge survives T+2 execution (101% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.39 vs threshold 0.00 |
| min_trades | PASS | 745 trades vs minimum 30 |
| min_exposure | PASS | exposure 64% / active days 96% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 52% of gains; 75% of years positive |
| dsr | PASS | DSR 0.989 vs minimum 0.95 |
| pbo | FAIL | PBO 0.504 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
