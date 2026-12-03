# Verification Scorecard — t1-rlv_midflow_m12b-0ca300dc061f

- **Strategy:** rlv_midflow_m12b
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 12

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.943 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.471 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.7% | 1.26 | -28.9% | 3.33 | 407 |
| `statutory` | 21.4% | 1.25 | -28.9% | 3.36 | 404 |
| `base` | 17.0% | 1.01 | -29.0% | 3.22 | 403 |
| `stress` | 13.5% | 0.84 | -29.1% | 3.26 | 407 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 17.0% | -0.7% |
| Sharpe | 1.01 | 0.04 |
| Profit Factor | 2.06 | 1.01 |
| Win Rate | 47.9% | 55.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 17.0% | 1.01 | -29.0% |
| `next_close` | 15.8% | 0.96 | -28.9% |
| `t2_open` | 20.4% | 1.16 | -29.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 24.9% | 1.11 | -29.0% | 250 |
| 2021 | 10.6% | 0.77 | -14.2% | 248 |
| 2022 | -0.4% | 0.07 | -16.6% | 248 |
| 2023 | 36.6% | 2.62 | -7.2% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 33.4% | 2.10 | -14.2% | 786 |
| bear_sideways | -29.9% | -1.29 | -27.0% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 21/403 trades (sharpe 0.04) |
| execution_delay | PASS | edge survives T+2 execution (115% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.01 vs threshold 0.00 |
| min_trades | PASS | 403 trades vs minimum 30 |
| min_exposure | PASS | exposure 89% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 49% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.943 vs minimum 0.95 |
| pbo | FAIL | PBO 0.471 vs maximum 0.30 |

**Gates passed:** 7/10  •  **Overall:** FAIL
