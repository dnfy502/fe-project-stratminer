# Verification Scorecard — t1-deliv_surge_gated-06e562b9646a

- **Strategy:** deliv_surge_gated
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.979 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.554 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.5% | 1.50 | -12.1% | 2.22 | 302 |
| `statutory` | 16.9% | 1.45 | -12.3% | 2.22 | 292 |
| `base` | 15.4% | 1.34 | -12.5% | 2.22 | 305 |
| `stress` | 13.7% | 1.21 | -12.9% | 2.21 | 283 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.4% | 4.6% |
| Sharpe | 1.34 | 0.46 |
| Profit Factor | 2.89 | 1.09 |
| Win Rate | 49.8% | 42.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.4% | 1.34 | -12.5% |
| `next_close` | 14.7% | 1.29 | -12.1% |
| `t2_open` | 15.3% | 1.39 | -12.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 13.0% | 1.93 | -4.3% | 250 |
| 2021 | 22.5% | 1.69 | -6.4% | 248 |
| 2022 | 1.8% | 0.19 | -12.5% | 248 |
| 2023 | 26.1% | 2.43 | -8.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 25.6% | 2.07 | -8.9% | 772 |
| bear_sideways | -15.5% | -1.58 | -14.6% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 16/305 trades (sharpe 0.46) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.34 vs threshold 0.00 |
| min_trades | PASS | 305 trades vs minimum 30 |
| dsr | PASS | DSR 0.979 vs minimum 0.95 |
| pbo | FAIL | PBO 0.554 vs maximum 0.30 |

**Gates passed:** 5/7  •  **Overall:** FAIL
