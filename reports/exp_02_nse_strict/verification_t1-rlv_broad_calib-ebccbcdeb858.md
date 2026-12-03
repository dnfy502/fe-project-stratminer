# Verification Scorecard — t1-rlv_broad_calib-ebccbcdeb858

- **Strategy:** rlv_broad_calib
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 100

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.909 |
| Effective trials ($N_{\text{eff}}$) | 4.00 |
| CSCV PBO | 0.424 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 26.0% | 1.39 | -33.4% | 4.36 | 2918 |
| `statutory` | 23.9% | 1.30 | -33.5% | 4.35 | 2871 |
| `base` | 19.0% | 1.07 | -33.9% | 4.34 | 2871 |
| `stress` | 14.1% | 0.83 | -34.3% | 4.35 | 2904 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 19.0% | -1.1% |
| Sharpe | 1.07 | 0.03 |
| Profit Factor | 1.79 | 1.01 |
| Win Rate | 55.7% | 58.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 19.0% | 1.07 | -33.9% |
| `next_close` | 19.0% | 1.07 | -33.1% |
| `t2_open` | 20.7% | 1.15 | -33.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 18.7% | 0.86 | -33.9% | 250 |
| 2021 | 35.6% | 2.16 | -10.9% | 248 |
| 2022 | -1.2% | 0.04 | -21.8% | 248 |
| 2023 | 26.1% | 2.22 | -10.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 37.9% | 2.41 | -13.2% | 786 |
| bear_sideways | -33.7% | -1.31 | -32.3% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 144/2871 trades (sharpe 0.03) |
| execution_delay | PASS | edge survives T+2 execution (107% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.07 vs threshold 0.00 |
| min_trades | PASS | 2871 trades vs minimum 30 |
| min_exposure | PASS | exposure 89% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 43% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.909 vs minimum 0.95 |
| pbo | FAIL | PBO 0.424 vs maximum 0.30 |

**Gates passed:** 7/10  •  **Overall:** FAIL
