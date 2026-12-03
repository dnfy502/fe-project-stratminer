# Verification Scorecard — t1-e2c_lowvol_overlay-3039474e12d8

- **Strategy:** e2c_lowvol_overlay
- **Family:** exp2_crisis
- **Rebalance / top-n:** 2W / 22

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.931 |
| Effective trials ($N_{\text{eff}}$) | 3.00 |
| CSCV PBO | 0.416 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 20.6% | 1.55 | -25.1% | 6.13 | 1165 |
| `statutory` | 18.5% | 1.41 | -26.3% | 6.14 | 1131 |
| `base` | 13.9% | 1.09 | -28.4% | 6.11 | 1140 |
| `stress` | 9.4% | 0.77 | -30.6% | 6.12 | 1111 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.9% | -1.9% |
| Sharpe | 1.09 | -0.09 |
| Profit Factor | 1.64 | 0.98 |
| Win Rate | 53.4% | 54.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.9% | 1.09 | -28.4% |
| `next_close` | 13.7% | 1.08 | -27.4% |
| `t2_open` | 12.8% | 1.00 | -27.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 18.8% | 1.31 | -16.0% | 250 |
| 2021 | 31.1% | 1.97 | -10.8% | 248 |
| 2022 | -16.2% | -1.27 | -25.2% | 248 |
| 2023 | 29.1% | 3.23 | -3.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 24.0% | 1.79 | -17.3% | 786 |
| bear_sideways | -18.3% | -1.45 | -18.1% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 57/1140 trades (sharpe -0.09) |
| execution_delay | PASS | edge survives T+2 execution (92% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.09 vs threshold 0.00 |
| min_trades | PASS | 1140 trades vs minimum 30 |
| min_exposure | PASS | exposure 79% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 39% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.931 vs minimum 0.95 |
| pbo | FAIL | PBO 0.416 vs maximum 0.30 |

**Gates passed:** 6/9  •  **Overall:** FAIL
