# Verification Scorecard — t1-mf_dual_sleeve_v1-d3e056354ea9

- **Strategy:** mf_dual_sleeve_v1
- **Family:** multi_factor
- **Rebalance / top-n:** M / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.958 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.550 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.3% | 1.36 | -22.2% | 3.55 | 728 |
| `statutory` | 15.8% | 1.25 | -22.7% | 3.52 | 701 |
| `base` | 13.1% | 1.06 | -24.2% | 3.53 | 700 |
| `stress` | 10.3% | 0.86 | -25.7% | 3.52 | 721 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.1% | -0.0% |
| Sharpe | 1.06 | 0.06 |
| Profit Factor | 1.82 | 1.01 |
| Win Rate | 52.3% | 53.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.1% | 1.06 | -24.2% |
| `next_close` | 14.1% | 1.13 | -22.2% |
| `t2_open` | 14.8% | 1.18 | -21.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 5.1% | 0.60 | -8.0% | 250 |
| 2021 | 31.1% | 2.04 | -11.8% | 248 |
| 2022 | -3.8% | -0.17 | -20.7% | 248 |
| 2023 | 23.5% | 2.31 | -7.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 22.1% | 1.72 | -14.6% | 786 |
| bear_sideways | -17.0% | -1.35 | -18.3% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 35/700 trades (sharpe 0.06) |
| execution_delay | PASS | edge survives T+2 execution (111% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.06 vs threshold 0.00 |
| min_trades | PASS | 700 trades vs minimum 30 |
| min_exposure | PASS | exposure 76% / active days 96% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 51% of gains; 75% of years positive |
| dsr | PASS | DSR 0.958 vs minimum 0.95 |
| pbo | FAIL | PBO 0.550 vs maximum 0.30 |

**Gates passed:** 7/9  •  **Overall:** FAIL
