# Verification Scorecard — t1-deliv_surge_c8-daa7184421f6

- **Strategy:** deliv_surge_c8
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 8

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.964 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.511 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 27.4% | 1.61 | -18.3% | 3.16 | 179 |
| `statutory` | 28.3% | 1.65 | -18.6% | 3.17 | 183 |
| `base` | 22.6% | 1.36 | -22.9% | 3.16 | 187 |
| `stress` | 20.7% | 1.27 | -23.7% | 3.10 | 187 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 22.6% | 10.7% |
| Sharpe | 1.36 | 0.35 |
| Profit Factor | 3.23 | 2.00 |
| Win Rate | 69.0% | 67.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 22.6% | 1.36 | -22.9% |
| `next_close` | 21.7% | 1.31 | -21.9% |
| `t2_open` | 28.8% | 1.62 | -17.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 28.5% | 2.61 | -4.4% | 250 |
| 2021 | 12.9% | 0.85 | -9.5% | 248 |
| 2022 | 9.4% | 0.52 | -22.9% | 248 |
| 2023 | 42.5% | 2.52 | -7.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 39.2% | 2.20 | -9.5% | 772 |
| bear_sideways | -22.9% | -1.47 | -23.8% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 10/187 trades (sharpe 0.35) |
| execution_delay | PASS | edge survives T+2 execution (120% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.36 vs threshold 0.00 |
| min_trades | PASS | 187 trades vs minimum 30 |
| dsr | PASS | DSR 0.964 vs minimum 0.95 |
| pbo | FAIL | PBO 0.511 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
