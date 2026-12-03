# Verification Scorecard — t1-mf_acc_intensity_v1-584e94cb123a

- **Strategy:** mf_acc_intensity_v1
- **Family:** multi_factor
- **Rebalance / top-n:** M / 14

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.997 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.535 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 25.4% | 1.75 | -18.7% | 3.13 | 328 |
| `statutory` | 24.0% | 1.66 | -19.0% | 3.14 | 343 |
| `base` | 23.5% | 1.63 | -17.7% | 3.12 | 336 |
| `stress` | 19.1% | 1.35 | -22.1% | 3.12 | 345 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 23.5% | 10.3% |
| Sharpe | 1.63 | 0.79 |
| Profit Factor | 3.21 | 1.16 |
| Win Rate | 53.0% | 46.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 23.5% | 1.63 | -17.7% |
| `next_close` | 23.2% | 1.63 | -17.7% |
| `t2_open` | 21.6% | 1.52 | -20.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 20.9% | 2.26 | -4.6% | 250 |
| 2021 | 35.2% | 1.99 | -11.4% | 248 |
| 2022 | 5.7% | 0.41 | -16.2% | 248 |
| 2023 | 34.9% | 2.92 | -6.6% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.1% | 2.17 | -11.4% | 786 |
| bear_sideways | -8.7% | -0.61 | -14.8% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | PASS | edge survives removing top 17/336 trades (sharpe 0.79) |
| execution_delay | PASS | edge survives T+2 execution (94% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.63 vs threshold 0.00 |
| min_trades | PASS | 336 trades vs minimum 30 |
| min_exposure | PASS | exposure 78% / active days 81% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 36% of gains; 100% of years positive |
| dsr | PASS | DSR 0.997 vs minimum 0.95 |
| pbo | FAIL | PBO 0.535 vs maximum 0.30 |

**Gates passed:** 8/9  •  **Overall:** FAIL
