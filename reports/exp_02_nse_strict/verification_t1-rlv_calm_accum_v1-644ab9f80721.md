# Verification Scorecard — t1-rlv_calm_accum_v1-644ab9f80721

- **Strategy:** rlv_calm_accum_v1
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 20

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.922 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.681 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.1% | 1.18 | -27.5% | 4.12 | 793 |
| `statutory` | 16.7% | 1.10 | -27.5% | 4.13 | 789 |
| `base` | 13.7% | 0.93 | -28.0% | 4.08 | 782 |
| `stress` | 10.4% | 0.73 | -28.3% | 4.11 | 774 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.7% | -1.9% |
| Sharpe | 0.93 | -0.05 |
| Profit Factor | 1.74 | 0.99 |
| Win Rate | 51.9% | 54.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.7% | 0.93 | -28.0% |
| `next_close` | 13.7% | 0.93 | -28.2% |
| `t2_open` | 14.8% | 1.00 | -28.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.3% | 0.78 | -28.0% | 250 |
| 2021 | 15.0% | 1.21 | -11.6% | 248 |
| 2022 | 3.1% | 0.28 | -10.6% | 248 |
| 2023 | 22.6% | 2.29 | -8.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 22.0% | 1.71 | -11.6% | 786 |
| bear_sideways | -14.2% | -0.54 | -26.0% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 40/782 trades (sharpe -0.05) |
| execution_delay | PASS | edge survives T+2 execution (107% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 0.93 vs threshold 0.00 |
| min_trades | PASS | 782 trades vs minimum 30 |
| min_exposure | PASS | exposure 92% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 39% of gains; 100% of years positive |
| dsr | FAIL | DSR 0.922 vs minimum 0.95 |
| pbo | FAIL | PBO 0.681 vs maximum 0.30 |

**Gates passed:** 6/9  •  **Overall:** FAIL
