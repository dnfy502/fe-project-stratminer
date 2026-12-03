# Verification Scorecard — t1-broad_lowvol_tilt_60_sp50-6c1a315a1ea8

- **Strategy:** broad_lowvol_tilt_60_sp50
- **Family:** mean_reversion
- **Rebalance / top-n:** 2W / 60

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.781 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.758 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 6.7% | 1.32 | -8.6% | 3.96 | 1720 |
| `statutory` | 5.1% | 1.03 | -10.6% | 3.93 | 1738 |
| `base` | 3.1% | 0.65 | -12.9% | 3.87 | 1745 |
| `stress` | 1.0% | 0.22 | -15.7% | 3.81 | 1719 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 3.1% | -1.8% |
| Sharpe | 0.65 | -0.16 |
| Profit Factor | 1.30 | 0.84 |
| Win Rate | 54.5% | 52.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 3.1% | 0.65 | -12.9% |
| `next_close` | 2.3% | 0.48 | -14.1% |
| `t2_open` | 2.5% | 0.53 | -13.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 2.5% | 1.04 | -2.0% | 250 |
| 2021 | 4.2% | 1.07 | -3.3% | 248 |
| 2022 | -7.4% | -1.24 | -9.7% | 248 |
| 2023 | 14.5% | 2.16 | -4.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 6.2% | 1.15 | -6.9% | 772 |
| bear_sideways | -8.0% | -2.59 | -7.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 88/1745 trades (sharpe -0.16) |
| execution_delay | PASS | edge survives T+2 execution (82% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.65 vs threshold 0.00 |
| min_trades | PASS | 1745 trades vs minimum 30 |
| dsr | FAIL | DSR 0.781 vs minimum 0.95 |
| pbo | FAIL | PBO 0.758 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
