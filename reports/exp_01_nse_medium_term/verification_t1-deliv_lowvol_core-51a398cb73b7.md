# Verification Scorecard — t1-deliv_lowvol_core-51a398cb73b7

- **Strategy:** deliv_lowvol_core
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.834 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.634 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 13.3% | 1.10 | -20.3% | 3.78 | 339 |
| `statutory` | 10.8% | 0.92 | -21.3% | 3.72 | 338 |
| `base` | 8.7% | 0.76 | -24.2% | 3.70 | 341 |
| `stress` | 5.9% | 0.54 | -27.7% | 3.65 | 341 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 8.7% | 1.5% |
| Sharpe | 0.76 | 0.07 |
| Profit Factor | 1.67 | 1.11 |
| Win Rate | 65.1% | 63.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 8.7% | 0.76 | -24.2% |
| `next_close` | 9.3% | 0.81 | -20.4% |
| `t2_open` | 9.2% | 0.80 | -21.7% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 26.6% | 1.72 | -11.5% | 248 |
| 2022 | -11.7% | -0.68 | -19.7% | 248 |
| 2023 | 25.3% | 2.39 | -8.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 16.3% | 1.39 | -12.6% | 772 |
| bear_sideways | -15.4% | -1.16 | -17.0% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 18/341 trades (sharpe 0.07) |
| execution_delay | PASS | edge survives T+2 execution (105% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.76 vs threshold 0.00 |
| min_trades | PASS | 341 trades vs minimum 30 |
| dsr | FAIL | DSR 0.834 vs minimum 0.95 |
| pbo | FAIL | PBO 0.634 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
