# Verification Scorecard — t1-deliv_surge_conc_v3-15c02ef9ba27

- **Strategy:** deliv_surge_conc_v3
- **Family:** delivery_flow
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.972 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.750 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.6% | 1.58 | -18.8% | 3.17 | 273 |
| `statutory` | 24.6% | 1.53 | -19.0% | 3.16 | 267 |
| `base` | 22.4% | 1.41 | -19.3% | 3.15 | 270 |
| `stress` | 20.3% | 1.29 | -19.8% | 3.13 | 275 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 22.4% | 11.2% |
| Sharpe | 1.41 | 0.38 |
| Profit Factor | 3.26 | 2.10 |
| Win Rate | 67.8% | 66.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 22.4% | 1.41 | -19.3% |
| `next_close` | 22.7% | 1.42 | -16.6% |
| `t2_open` | 25.4% | 1.52 | -15.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 26.5% | 2.82 | -4.6% | 250 |
| 2021 | 17.7% | 1.08 | -8.6% | 248 |
| 2022 | 12.4% | 0.68 | -19.3% | 248 |
| 2023 | 34.3% | 2.33 | -10.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 36.1% | 2.15 | -9.1% | 772 |
| bear_sideways | -17.4% | -1.11 | -20.6% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 14/270 trades (sharpe 0.38) |
| execution_delay | PASS | edge survives T+2 execution (108% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.41 vs threshold 0.00 |
| min_trades | PASS | 270 trades vs minimum 30 |
| dsr | PASS | DSR 0.972 vs minimum 0.95 |
| pbo | FAIL | PBO 0.750 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
