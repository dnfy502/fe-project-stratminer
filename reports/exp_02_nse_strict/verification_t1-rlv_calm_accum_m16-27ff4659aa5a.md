# Verification Scorecard — t1-rlv_calm_accum_m16-27ff4659aa5a

- **Strategy:** rlv_calm_accum_m16
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 16

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.949 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.688 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.6% | 1.29 | -29.4% | 3.57 | 558 |
| `statutory` | 19.1% | 1.26 | -29.4% | 3.55 | 562 |
| `base` | 15.4% | 1.05 | -29.5% | 3.48 | 555 |
| `stress` | 12.5% | 0.87 | -29.7% | 3.52 | 563 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.4% | 0.1% |
| Sharpe | 1.05 | 0.08 |
| Profit Factor | 1.98 | 1.02 |
| Win Rate | 52.6% | 56.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.4% | 1.05 | -29.5% |
| `next_close` | 15.2% | 1.03 | -29.8% |
| `t2_open` | 18.2% | 1.22 | -29.9% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 21.1% | 1.07 | -29.5% | 250 |
| 2021 | 21.4% | 1.54 | -10.0% | 248 |
| 2022 | -1.0% | 0.00 | -15.1% | 248 |
| 2023 | 22.0% | 2.33 | -7.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 24.0% | 1.83 | -12.8% | 786 |
| bear_sideways | -13.2% | -0.54 | -26.6% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 28/555 trades (sharpe 0.08) |
| execution_delay | PASS | edge survives T+2 execution (116% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.05 vs threshold 0.00 |
| min_trades | PASS | 555 trades vs minimum 30 |
| min_exposure | PASS | exposure 90% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 34% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.949 vs minimum 0.95 |
| pbo | FAIL | PBO 0.688 vs maximum 0.30 |

**Gates passed:** 7/10  •  **Overall:** FAIL
