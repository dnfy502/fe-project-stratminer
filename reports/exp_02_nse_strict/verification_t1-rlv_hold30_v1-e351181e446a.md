# Verification Scorecard — t1-rlv_hold30_v1-e351181e446a

- **Strategy:** rlv_hold30_v1
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 30

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.964 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.415 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.3% | 1.34 | -24.9% | 2.78 | 959 |
| `statutory` | 18.3% | 1.28 | -25.0% | 2.80 | 946 |
| `base` | 16.0% | 1.14 | -25.1% | 2.78 | 925 |
| `stress` | 13.5% | 0.98 | -25.2% | 2.81 | 922 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.0% | 2.2% |
| Sharpe | 1.14 | 0.23 |
| Profit Factor | 2.31 | 1.04 |
| Win Rate | 55.5% | 55.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.0% | 1.14 | -25.1% |
| `next_close` | 15.8% | 1.13 | -24.6% |
| `t2_open` | 17.2% | 1.21 | -24.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.6% | 0.85 | -25.1% | 250 |
| 2021 | 32.6% | 2.41 | -10.0% | 248 |
| 2022 | -4.0% | -0.23 | -17.7% | 248 |
| 2023 | 23.0% | 2.62 | -5.9% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 26.0% | 2.22 | -12.6% | 786 |
| bear_sideways | -16.6% | -0.70 | -23.6% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 47/925 trades (sharpe 0.23) |
| execution_delay | PASS | edge survives T+2 execution (106% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.14 vs threshold 0.00 |
| min_trades | PASS | 925 trades vs minimum 30 |
| min_exposure | PASS | exposure 93% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 45% of gains; 75% of years positive |
| dsr | PASS | DSR 0.964 vs minimum 0.95 |
| pbo | FAIL | PBO 0.415 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
