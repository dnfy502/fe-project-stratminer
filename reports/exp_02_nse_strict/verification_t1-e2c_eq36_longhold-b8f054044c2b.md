# Verification Scorecard — t1-e2c_eq36_longhold-b8f054044c2b

- **Strategy:** e2c_eq36_longhold
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 44

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.965 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.475 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 17.2% | 1.27 | -24.3% | 1.58 | 764 |
| `statutory` | 16.4% | 1.23 | -24.8% | 1.57 | 758 |
| `base` | 14.9% | 1.13 | -25.8% | 1.59 | 763 |
| `stress` | 13.1% | 1.01 | -27.0% | 1.59 | 755 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 14.9% | 4.2% |
| Sharpe | 1.13 | 0.38 |
| Profit Factor | 2.42 | 1.07 |
| Win Rate | 68.8% | 57.0% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 14.9% | 1.13 | -25.8% |
| `next_close` | 14.5% | 1.10 | -26.0% |
| `t2_open` | 14.2% | 1.08 | -26.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 13.2% | 1.05 | -19.1% | 250 |
| 2021 | 37.0% | 2.40 | -10.1% | 248 |
| 2022 | -13.5% | -0.95 | -19.1% | 248 |
| 2023 | 30.1% | 2.30 | -9.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 25.4% | 1.86 | -17.7% | 786 |
| bear_sideways | -18.9% | -1.33 | -16.9% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 39/763 trades (sharpe 0.38) |
| execution_delay | PASS | edge survives T+2 execution (96% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.13 vs threshold 0.00 |
| min_trades | PASS | 763 trades vs minimum 30 |
| min_exposure | PASS | exposure 72% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 45% of gains; 75% of years positive |
| dsr | PASS | DSR 0.965 vs minimum 0.95 |
| pbo | FAIL | PBO 0.475 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
