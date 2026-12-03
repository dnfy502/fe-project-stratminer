# Verification Scorecard — t1-rlv_ceiling30_a-6a3c2946e649

- **Strategy:** rlv_ceiling30_a
- **Family:** rel_lowvol
- **Rebalance / top-n:** M / 30

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.909 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.548 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.5% | 1.11 | -28.3% | 3.22 | 1063 |
| `statutory` | 14.1% | 1.02 | -28.3% | 3.23 | 1059 |
| `base` | 12.0% | 0.89 | -28.4% | 3.23 | 993 |
| `stress` | 9.4% | 0.72 | -28.8% | 3.26 | 996 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 12.0% | 0.4% |
| Sharpe | 0.89 | 0.10 |
| Profit Factor | 1.86 | 1.02 |
| Win Rate | 50.4% | 55.7% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 12.0% | 0.89 | -28.4% |
| `next_close` | 10.5% | 0.79 | -28.7% |
| `t2_open` | 11.8% | 0.87 | -28.6% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 15.2% | 0.81 | -28.4% | 250 |
| 2021 | 21.6% | 1.87 | -10.6% | 248 |
| 2022 | -3.9% | -0.21 | -17.3% | 248 |
| 2023 | 17.1% | 2.13 | -6.7% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 22.4% | 2.00 | -13.7% | 786 |
| bear_sideways | -21.2% | -0.92 | -26.4% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 50/993 trades (sharpe 0.10) |
| execution_delay | PASS | edge survives T+2 execution (98% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 0.89 vs threshold 0.00 |
| min_trades | PASS | 993 trades vs minimum 30 |
| min_exposure | PASS | exposure 93% / active days 100% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 40% of gains; 75% of years positive |
| dsr | FAIL | DSR 0.909 vs minimum 0.95 |
| pbo | FAIL | PBO 0.548 vs maximum 0.30 |

**Gates passed:** 7/10  •  **Overall:** FAIL
