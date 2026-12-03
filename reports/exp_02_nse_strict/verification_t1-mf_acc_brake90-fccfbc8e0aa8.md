# Verification Scorecard — t1-mf_acc_brake90-fccfbc8e0aa8

- **Strategy:** mf_acc_brake90
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.981 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.656 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 20.2% | 1.45 | -25.7% | 2.75 | 326 |
| `statutory` | 19.5% | 1.41 | -26.0% | 2.76 | 339 |
| `base` | 17.0% | 1.25 | -26.9% | 2.74 | 336 |
| `stress` | 14.6% | 1.09 | -27.9% | 2.73 | 331 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 17.0% | 4.7% |
| Sharpe | 1.25 | 0.42 |
| Profit Factor | 2.20 | 1.08 |
| Win Rate | 57.7% | 43.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 17.0% | 1.25 | -26.9% |
| `next_close` | 16.7% | 1.24 | -26.6% |
| `t2_open` | 16.6% | 1.22 | -27.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 9.4% | 1.01 | -7.6% | 250 |
| 2021 | 49.6% | 2.72 | -11.3% | 248 |
| 2022 | -12.0% | -0.70 | -24.0% | 248 |
| 2023 | 30.5% | 2.65 | -6.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 29.1% | 1.97 | -16.4% | 786 |
| bear_sideways | -20.7% | -1.86 | -17.6% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 17/336 trades (sharpe 0.42) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.25 vs threshold 0.00 |
| min_trades | PASS | 336 trades vs minimum 30 |
| min_exposure | PASS | exposure 74% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 53% of gains; 75% of years positive |
| dsr | PASS | DSR 0.981 vs minimum 0.95 |
| pbo | FAIL | PBO 0.656 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
