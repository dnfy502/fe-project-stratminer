# Verification Scorecard — t1-rlv_calmflow_m12-e85f508096c4

- **Strategy:** rlv_calmflow_m12
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.922 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.669 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 18.8% | 1.20 | -26.6% | 3.41 | 388 |
| `statutory` | 17.5% | 1.12 | -26.7% | 3.41 | 388 |
| `base` | 13.8% | 0.93 | -26.8% | 3.41 | 399 |
| `stress` | 12.3% | 0.83 | -26.9% | 3.40 | 397 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.8% | -0.2% |
| Sharpe | 0.93 | 0.06 |
| Profit Factor | 1.77 | 1.01 |
| Win Rate | 51.6% | 53.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.8% | 0.93 | -26.8% |
| `next_close` | 12.5% | 0.85 | -27.3% |
| `t2_open` | 16.2% | 1.04 | -27.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 11.0% | 0.61 | -26.8% | 250 |
| 2021 | 30.6% | 1.95 | -9.6% | 248 |
| 2022 | -0.3% | 0.06 | -17.3% | 248 |
| 2023 | 16.2% | 1.68 | -7.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 24.4% | 1.74 | -12.2% | 786 |
| bear_sideways | -19.8% | -0.90 | -25.6% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 20/399 trades (sharpe 0.06) |
| execution_delay | PASS | edge survives T+2 execution (113% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.93 vs threshold 0.00 |
| min_trades | PASS | 399 trades vs minimum 30 |
| min_exposure | PASS | exposure 89% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 51% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.922 vs minimum 0.95 |
| pbo | FAIL | PBO 0.669 vs maximum 0.30 |

**Gates passed:** 7/10  •  **Overall:** FAIL
