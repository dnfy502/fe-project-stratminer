# Verification Scorecard — t1-e2c_weekly_bounded-b1b6a20fc7f3

- **Strategy:** e2c_weekly_bounded
- **Family:** exp2_crisis
- **Rebalance / top-n:** W / 34

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.910 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.537 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.7% | 1.42 | -17.9% | 4.97 | 2664 |
| `statutory` | 15.5% | 1.27 | -18.1% | 4.99 | 2659 |
| `base` | 10.1% | 0.87 | -21.0% | 5.01 | 2615 |
| `stress` | 5.2% | 0.49 | -25.7% | 4.97 | 2626 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 10.1% | -7.7% |
| Sharpe | 0.87 | -0.62 |
| Profit Factor | 1.40 | 0.89 |
| Win Rate | 41.5% | 53.8% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 10.1% | 0.87 | -21.0% |
| `next_close` | 11.0% | 0.93 | -20.2% |
| `t2_open` | 10.5% | 0.89 | -21.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | -1.4% | -0.06 | -18.9% | 250 |
| 2021 | 28.2% | 2.05 | -9.6% | 248 |
| 2022 | -8.9% | -0.73 | -16.6% | 248 |
| 2023 | 27.8% | 2.20 | -9.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 20.7% | 1.67 | -12.3% | 786 |
| bear_sideways | -23.0% | -2.02 | -19.3% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 131/2615 trades (sharpe -0.62) |
| execution_delay | PASS | edge survives T+2 execution (102% of next_open sharpe) |
| base_cost_sharpe | PASS | base cost sharpe 0.87 vs threshold 0.00 |
| min_trades | PASS | 2615 trades vs minimum 30 |
| min_exposure | PASS | exposure 57% / active days 98% vs minimum 55% |
| temporal_stability | FAIL | dominant year 2021 carries 51% of gains; 50% of years positive |
| dsr | FAIL | DSR 0.910 vs minimum 0.95 |
| pbo | FAIL | PBO 0.537 vs maximum 0.30 |

**Gates passed:** 5/9  •  **Overall:** FAIL
