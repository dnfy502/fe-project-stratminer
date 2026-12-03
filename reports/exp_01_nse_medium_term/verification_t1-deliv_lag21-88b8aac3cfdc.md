# Verification Scorecard — t1-deliv_lag21-88b8aac3cfdc

- **Strategy:** deliv_lag21
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.673 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.525 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 11.7% | 0.80 | -25.4% | 3.06 | 232 |
| `statutory` | 9.3% | 0.65 | -29.5% | 3.04 | 234 |
| `base` | 7.1% | 0.52 | -30.5% | 3.03 | 236 |
| `stress` | 5.3% | 0.41 | -31.9% | 3.02 | 239 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 7.1% | -2.4% |
| Sharpe | 0.52 | -0.08 |
| Profit Factor | 1.42 | 0.98 |
| Win Rate | 65.7% | 41.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 7.1% | 0.52 | -30.5% |
| `next_close` | 7.4% | 0.54 | -30.6% |
| `t2_open` | 11.9% | 0.87 | -19.5% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 1.8% | 0.24 | -11.5% | 250 |
| 2021 | 10.0% | 0.63 | -19.4% | 248 |
| 2022 | -5.5% | -0.19 | -20.9% | 248 |
| 2023 | 24.4% | 1.74 | -9.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 15.2% | 1.00 | -22.2% | 772 |
| bear_sideways | -18.7% | -1.22 | -19.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 12/236 trades (sharpe -0.08) |
| execution_delay | PASS | edge survives T+2 execution (167% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.52 vs threshold 0.00 |
| min_trades | PASS | 236 trades vs minimum 30 |
| dsr | FAIL | DSR 0.673 vs minimum 0.95 |
| pbo | FAIL | PBO 0.525 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
