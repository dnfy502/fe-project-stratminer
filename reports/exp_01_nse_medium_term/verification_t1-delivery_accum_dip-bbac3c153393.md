# Verification Scorecard — t1-delivery_accum_dip-bbac3c153393

- **Strategy:** delivery_accum_dip
- **Family:** mean_reversion
- **Rebalance / top-n:** W / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.473 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.648 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 5.0% | 0.88 | -9.6% | 5.11 | 582 |
| `statutory` | 3.7% | 0.65 | -11.7% | 5.08 | 558 |
| `base` | 1.2% | 0.24 | -15.8% | 4.99 | 573 |
| `stress` | -1.3% | -0.20 | -20.1% | 4.93 | 583 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 1.2% | -4.1% |
| Sharpe | 0.24 | -0.46 |
| Profit Factor | 1.11 | 0.67 |
| Win Rate | 40.0% | 36.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 1.2% | 0.24 | -15.8% |
| `next_close` | 0.4% | 0.09 | -18.0% |
| `t2_open` | 0.7% | 0.14 | -17.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.5% | 0.67 | -0.6% | 250 |
| 2021 | -1.6% | -0.22 | -7.2% | 248 |
| 2022 | -7.5% | -1.16 | -10.1% | 248 |
| 2023 | 14.8% | 1.97 | -4.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 3.5% | 0.60 | -10.5% | 772 |
| bear_sideways | -7.0% | -1.55 | -9.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 29/573 trades (sharpe -0.46) |
| execution_delay | WARN | T+2 execution keeps only 60% of next_open sharpe |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.24 vs threshold 0.00 |
| min_trades | PASS | 573 trades vs minimum 30 |
| dsr | FAIL | DSR 0.473 vs minimum 0.95 |
| pbo | FAIL | PBO 0.648 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
