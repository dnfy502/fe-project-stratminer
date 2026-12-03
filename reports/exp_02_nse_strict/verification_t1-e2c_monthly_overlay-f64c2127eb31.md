# Verification Scorecard — t1-e2c_monthly_overlay-f64c2127eb31

- **Strategy:** e2c_monthly_overlay
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.974 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.498 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 22.2% | 1.57 | -18.0% | 4.24 | 1022 |
| `statutory` | 20.9% | 1.49 | -18.1% | 4.24 | 1021 |
| `base` | 16.3% | 1.20 | -18.5% | 4.22 | 1022 |
| `stress` | 11.9% | 0.91 | -21.1% | 4.21 | 1023 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.3% | 4.5% |
| Sharpe | 1.20 | 0.40 |
| Profit Factor | 1.82 | 1.08 |
| Win Rate | 57.8% | 56.6% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.3% | 1.20 | -18.5% |
| `next_close` | 16.7% | 1.22 | -17.8% |
| `t2_open` | 16.6% | 1.22 | -17.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 9.6% | 0.82 | -18.5% | 250 |
| 2021 | 27.2% | 1.76 | -11.0% | 248 |
| 2022 | -2.9% | -0.14 | -12.6% | 248 |
| 2023 | 35.7% | 2.46 | -8.5% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 27.0% | 1.90 | -11.6% | 786 |
| bear_sideways | -17.4% | -1.26 | -16.7% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 52/1022 trades (sharpe 0.40) |
| execution_delay | PASS | edge survives T+2 execution (101% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.20 vs threshold 0.00 |
| min_trades | PASS | 1022 trades vs minimum 30 |
| min_exposure | PASS | exposure 64% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2023 carries 48% of gains; 75% of years positive |
| dsr | PASS | DSR 0.974 vs minimum 0.95 |
| pbo | FAIL | PBO 0.498 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
