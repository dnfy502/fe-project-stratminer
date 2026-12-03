# Verification Scorecard — t1-deliv_m10_mz06-75c9e39f38d9

- **Strategy:** deliv_m10_mz06
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.990 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.552 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 27.4% | 1.61 | -18.6% | 3.20 | 234 |
| `statutory` | 28.1% | 1.66 | -16.0% | 3.17 | 228 |
| `base` | 25.1% | 1.49 | -19.6% | 3.18 | 233 |
| `stress` | 21.8% | 1.32 | -20.4% | 3.17 | 233 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 25.1% | 11.2% |
| Sharpe | 1.49 | 0.75 |
| Profit Factor | 3.41 | 1.16 |
| Win Rate | 70.8% | 44.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 25.1% | 1.49 | -19.6% |
| `next_close` | 23.1% | 1.38 | -18.5% |
| `t2_open` | 25.8% | 1.50 | -15.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 27.1% | 2.74 | -4.5% | 250 |
| 2021 | 21.5% | 1.23 | -9.3% | 248 |
| 2022 | 11.7% | 0.63 | -19.6% | 248 |
| 2023 | 42.2% | 2.53 | -10.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 39.4% | 2.21 | -9.6% | 772 |
| bear_sideways | -16.1% | -0.98 | -19.6% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 12/233 trades (sharpe 0.75) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.49 vs threshold 0.00 |
| min_trades | PASS | 233 trades vs minimum 30 |
| dsr | PASS | DSR 0.990 vs minimum 0.95 |
| pbo | FAIL | PBO 0.552 vs maximum 0.30 |

**Gates passed:** 7/8  •  **Overall:** FAIL
