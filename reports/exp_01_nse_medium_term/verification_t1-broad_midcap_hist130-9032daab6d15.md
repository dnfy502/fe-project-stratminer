# Verification Scorecard — t1-broad_midcap_hist130-9032daab6d15

- **Strategy:** broad_midcap_hist130
- **Family:** trend_defense
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.972 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.703 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 29.3% | 1.56 | -22.9% | 4.98 | 1053 |
| `statutory` | 27.7% | 1.49 | -23.2% | 4.96 | 1061 |
| `base` | 21.9% | 1.22 | -26.0% | 4.91 | 1066 |
| `stress` | 17.1% | 0.99 | -27.6% | 4.82 | 1064 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 21.9% | 5.9% |
| Sharpe | 1.22 | 0.12 |
| Profit Factor | 1.79 | 1.18 |
| Win Rate | 65.6% | 63.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 21.9% | 1.22 | -26.0% |
| `next_close` | 25.3% | 1.38 | -22.8% |
| `t2_open` | 27.3% | 1.45 | -21.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 18.2% | 2.08 | -5.3% | 250 |
| 2021 | 46.0% | 2.10 | -9.6% | 248 |
| 2022 | -6.4% | -0.16 | -26.0% | 248 |
| 2023 | 37.1% | 2.05 | -14.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 37.1% | 1.96 | -17.0% | 772 |
| bear_sideways | -20.1% | -1.04 | -25.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 54/1066 trades (sharpe 0.12) |
| execution_delay | PASS | edge survives T+2 execution (119% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.22 vs threshold 0.00 |
| min_trades | PASS | 1066 trades vs minimum 30 |
| dsr | PASS | DSR 0.972 vs minimum 0.95 |
| pbo | FAIL | PBO 0.703 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
