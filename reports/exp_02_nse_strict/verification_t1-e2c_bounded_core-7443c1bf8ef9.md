# Verification Scorecard — t1-e2c_bounded_core-7443c1bf8ef9

- **Strategy:** e2c_bounded_core
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.957 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.432 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 19.6% | 1.37 | -27.4% | 3.19 | 845 |
| `statutory` | 18.4% | 1.30 | -27.4% | 3.19 | 844 |
| `base` | 15.1% | 1.09 | -27.7% | 3.19 | 850 |
| `stress` | 11.6% | 0.86 | -27.9% | 3.18 | 848 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 15.1% | 3.9% |
| Sharpe | 1.09 | 0.35 |
| Profit Factor | 2.01 | 1.07 |
| Win Rate | 60.9% | 58.3% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 15.1% | 1.09 | -27.7% |
| `next_close` | 14.3% | 1.04 | -27.3% |
| `t2_open` | 14.3% | 1.04 | -27.4% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | -3.1% | -0.10 | -27.7% | 250 |
| 2021 | 29.9% | 2.13 | -7.7% | 248 |
| 2022 | 1.1% | 0.15 | -10.9% | 248 |
| 2023 | 38.2% | 2.76 | -8.1% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 28.9% | 2.24 | -8.0% | 786 |
| bear_sideways | -26.6% | -1.45 | -26.2% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 43/850 trades (sharpe 0.35) |
| execution_delay | PASS | edge survives T+2 execution (96% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 1.09 vs threshold 0.00 |
| min_trades | PASS | 850 trades vs minimum 30 |
| min_exposure | PASS | exposure 58% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 54% of gains; 75% of years positive |
| dsr | PASS | DSR 0.957 vs minimum 0.95 |
| pbo | FAIL | PBO 0.432 vs maximum 0.30 |

**Gates passed:** 7/9  •  **Overall:** FAIL
