# Verification Scorecard — t1-deliv_conviction_core-c69dcaefa37e

- **Strategy:** deliv_conviction_core
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.960 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.726 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 16.8% | 1.30 | -21.9% | 3.73 | 330 |
| `statutory` | 15.4% | 1.20 | -22.7% | 3.70 | 326 |
| `base` | 14.7% | 1.16 | -20.9% | 3.69 | 330 |
| `stress` | 10.4% | 0.85 | -26.1% | 3.62 | 331 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 14.7% | 7.3% |
| Sharpe | 1.16 | 0.31 |
| Profit Factor | 2.30 | 1.59 |
| Win Rate | 71.8% | 70.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 14.7% | 1.16 | -20.9% |
| `next_close` | 13.3% | 1.06 | -23.4% |
| `t2_open` | 14.5% | 1.12 | -16.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 25.5% | 1.64 | -12.7% | 248 |
| 2022 | 0.3% | 0.11 | -17.5% | 248 |
| 2023 | 37.8% | 3.03 | -7.9% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 23.0% | 1.77 | -13.3% | 772 |
| bear_sideways | -12.0% | -0.86 | -16.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 17/330 trades (sharpe 0.31) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.16 vs threshold 0.00 |
| min_trades | PASS | 330 trades vs minimum 30 |
| dsr | PASS | DSR 0.960 vs minimum 0.95 |
| pbo | FAIL | PBO 0.726 vs maximum 0.30 |

**Gates passed:** 5/7  •  **Overall:** FAIL
