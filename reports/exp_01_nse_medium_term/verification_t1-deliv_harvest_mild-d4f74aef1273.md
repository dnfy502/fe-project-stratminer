# Verification Scorecard — t1-deliv_harvest_mild-d4f74aef1273

- **Strategy:** deliv_harvest_mild
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.820 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.681 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.4% | 1.18 | -17.9% | 4.73 | 380 |
| `statutory` | 14.1% | 1.09 | -18.7% | 4.71 | 379 |
| `base` | 11.3% | 0.90 | -20.5% | 4.66 | 379 |
| `stress` | 8.2% | 0.68 | -23.8% | 4.60 | 377 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 11.3% | 2.2% |
| Sharpe | 0.90 | 0.10 |
| Profit Factor | 1.72 | 1.14 |
| Win Rate | 63.3% | 61.4% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 11.3% | 0.90 | -20.5% |
| `next_close` | 10.1% | 0.81 | -22.8% |
| `t2_open` | 11.7% | 0.92 | -20.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 21.2% | 1.38 | -15.4% | 248 |
| 2022 | -0.0% | 0.09 | -15.9% | 248 |
| 2023 | 26.8% | 2.29 | -8.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 18.9% | 1.45 | -15.4% | 772 |
| bear_sideways | -12.8% | -0.90 | -16.3% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 19/379 trades (sharpe 0.10) |
| execution_delay | PASS | edge survives T+2 execution (103% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.90 vs threshold 0.00 |
| min_trades | PASS | 379 trades vs minimum 30 |
| dsr | FAIL | DSR 0.820 vs minimum 0.95 |
| pbo | FAIL | PBO 0.681 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
