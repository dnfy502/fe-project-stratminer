# Verification Scorecard — t1-e2c_longhold-e47447468543

- **Strategy:** e2c_longhold
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 32

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.939 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.656 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 14.1% | 1.14 | -26.6% | 1.70 | 579 |
| `statutory` | 13.4% | 1.09 | -27.1% | 1.70 | 581 |
| `base` | 11.8% | 0.98 | -28.3% | 1.70 | 583 |
| `stress` | 10.1% | 0.85 | -29.5% | 1.71 | 580 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 11.8% | 2.6% |
| Sharpe | 0.98 | 0.27 |
| Profit Factor | 2.14 | 1.05 |
| Win Rate | 63.8% | 56.2% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 11.8% | 0.98 | -28.3% |
| `next_close` | 11.7% | 0.97 | -28.6% |
| `t2_open` | 11.6% | 0.95 | -28.8% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 13.1% | 1.14 | -16.4% | 250 |
| 2021 | 28.0% | 2.01 | -10.5% | 248 |
| 2022 | -15.1% | -1.14 | -18.9% | 248 |
| 2023 | 27.4% | 2.27 | -10.0% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 21.0% | 1.68 | -19.9% | 786 |
| bear_sideways | -18.2% | -1.39 | -15.5% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 30/583 trades (sharpe 0.27) |
| execution_delay | PASS | edge survives T+2 execution (98% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.98 vs threshold 0.00 |
| min_trades | PASS | 583 trades vs minimum 30 |
| min_exposure | PASS | exposure 70% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 40% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.939 vs minimum 0.95 |
| pbo | FAIL | PBO 0.656 vs maximum 0.30 |

**Gates passed:** 7/10  •  **Overall:** FAIL
