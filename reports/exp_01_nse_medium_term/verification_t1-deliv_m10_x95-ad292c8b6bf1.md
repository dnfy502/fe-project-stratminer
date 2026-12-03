# Verification Scorecard — t1-deliv_m10_x95-ad292c8b6bf1

- **Strategy:** deliv_m10_x95
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.981 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.550 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.1% | 1.51 | -15.8% | 3.17 | 228 |
| `statutory` | 24.2% | 1.47 | -16.0% | 3.17 | 230 |
| `base` | 22.0% | 1.36 | -16.5% | 3.17 | 230 |
| `stress` | 19.5% | 1.22 | -17.0% | 3.13 | 230 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 22.0% | 9.7% |
| Sharpe | 1.36 | 0.67 |
| Profit Factor | 2.93 | 1.14 |
| Win Rate | 67.0% | 43.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 22.0% | 1.36 | -16.5% |
| `next_close` | 20.8% | 1.29 | -15.9% |
| `t2_open` | 23.6% | 1.42 | -18.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 25.7% | 2.25 | -4.9% | 250 |
| 2021 | 17.7% | 1.05 | -9.7% | 248 |
| 2022 | 4.0% | 0.30 | -16.5% | 248 |
| 2023 | 44.4% | 2.63 | -10.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.8% | 1.94 | -9.7% | 772 |
| bear_sideways | -13.6% | -0.87 | -17.7% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 12/230 trades (sharpe 0.67) |
| execution_delay | PASS | edge survives T+2 execution (105% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.36 vs threshold 0.00 |
| min_trades | PASS | 230 trades vs minimum 30 |
| dsr | PASS | DSR 0.981 vs minimum 0.95 |
| pbo | FAIL | PBO 0.550 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
