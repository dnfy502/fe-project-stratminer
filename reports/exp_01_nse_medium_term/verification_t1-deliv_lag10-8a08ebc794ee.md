# Verification Scorecard — t1-deliv_lag10-8a08ebc794ee

- **Strategy:** deliv_lag10
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 10

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.854 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.525 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.4% | 1.09 | -29.4% | 3.09 | 226 |
| `statutory` | 16.8% | 1.05 | -29.2% | 3.07 | 230 |
| `base` | 12.5% | 0.83 | -29.6% | 3.05 | 226 |
| `stress` | 10.7% | 0.72 | -31.4% | 3.03 | 233 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 12.5% | -1.1% |
| Sharpe | 0.83 | 0.01 |
| Profit Factor | 1.70 | 1.00 |
| Win Rate | 63.3% | 42.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 12.5% | 0.83 | -29.6% |
| `next_close` | 14.8% | 0.95 | -29.8% |
| `t2_open` | 18.2% | 1.08 | -28.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 10.2% | 0.90 | -11.2% | 250 |
| 2021 | 27.4% | 1.58 | -8.7% | 248 |
| 2022 | -14.5% | -0.68 | -29.6% | 248 |
| 2023 | 34.0% | 2.24 | -13.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 23.9% | 1.45 | -18.7% | 772 |
| bear_sideways | -20.3% | -1.36 | -23.6% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 12/226 trades (sharpe 0.01) |
| execution_delay | PASS | edge survives T+2 execution (129% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.83 vs threshold 0.00 |
| min_trades | PASS | 226 trades vs minimum 30 |
| dsr | FAIL | DSR 0.854 vs minimum 0.95 |
| pbo | FAIL | PBO 0.525 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
