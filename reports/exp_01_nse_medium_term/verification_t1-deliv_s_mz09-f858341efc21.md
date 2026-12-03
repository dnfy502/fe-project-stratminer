# Verification Scorecard — t1-deliv_s_mz09-f858341efc21

- **Strategy:** deliv_s_mz09
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.960 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.533 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 20.5% | 1.37 | -19.0% | 3.19 | 261 |
| `statutory` | 19.6% | 1.32 | -19.1% | 3.18 | 259 |
| `base` | 17.3% | 1.18 | -20.1% | 3.17 | 263 |
| `stress` | 14.8% | 1.03 | -21.8% | 3.13 | 264 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 17.3% | 6.0% |
| Sharpe | 1.18 | 0.48 |
| Profit Factor | 2.48 | 1.10 |
| Win Rate | 62.7% | 42.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 17.3% | 1.18 | -20.1% |
| `next_close` | 16.9% | 1.17 | -18.2% |
| `t2_open` | 27.8% | 1.74 | -16.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 19.8% | 2.20 | -4.2% | 250 |
| 2021 | 12.3% | 0.84 | -10.2% | 248 |
| 2022 | 2.8% | 0.24 | -19.7% | 248 |
| 2023 | 37.3% | 2.51 | -10.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 28.3% | 1.83 | -10.2% | 772 |
| bear_sideways | -15.5% | -1.04 | -19.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 14/263 trades (sharpe 0.48) |
| execution_delay | PASS | edge survives T+2 execution (147% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.18 vs threshold 0.00 |
| min_trades | PASS | 263 trades vs minimum 30 |
| dsr | PASS | DSR 0.960 vs minimum 0.95 |
| pbo | FAIL | PBO 0.533 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
