# Verification Scorecard — t1-deliv_absorb_m15-6575bd3e6cfb

- **Strategy:** deliv_absorb_m15
- **Family:** delivery_flow_absorption
- **Rebalance / top-n:** M / 15

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.958 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.662 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 26.6% | 1.30 | -41.3% | 3.57 | 508 |
| `statutory` | 25.9% | 1.28 | -41.4% | 3.59 | 487 |
| `base` | 20.8% | 1.09 | -40.0% | 3.59 | 511 |
| `stress` | 19.1% | 1.00 | -40.1% | 3.59 | 509 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 20.8% | 1.7% |
| Sharpe | 1.09 | 0.19 |
| Profit Factor | 1.91 | 1.03 |
| Win Rate | 56.2% | 54.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 20.8% | 1.09 | -40.0% |
| `next_close` | 23.3% | 1.18 | -40.1% |
| `t2_open` | 21.9% | 1.13 | -40.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 9.4% | 0.48 | -40.0% | 250 |
| 2021 | 44.2% | 2.43 | -11.7% | 248 |
| 2022 | 3.0% | 0.25 | -17.8% | 248 |
| 2023 | 31.4% | 2.14 | -12.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 35.8% | 2.06 | -13.0% | 786 |
| bear_sideways | -25.1% | -0.86 | -36.8% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 26/511 trades (sharpe 0.19) |
| execution_delay | PASS | edge survives T+2 execution (104% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.09 vs threshold 0.00 |
| min_trades | PASS | 511 trades vs minimum 30 |
| min_exposure | PASS | exposure 96% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 48% of gains; 100% of years positive |
| dsr | PASS | DSR 0.958 vs minimum 0.95 |
| pbo | FAIL | PBO 0.662 vs maximum 0.30 |

**Gates passed:** 7/9  •  **Overall:** FAIL
