# Verification Scorecard — t1-e2c_pure_ir-06c181ff931e

- **Strategy:** e2c_pure_ir
- **Family:** exp2_crisis
- **Rebalance / top-n:** M / 36

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.976 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.548 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 21.1% | 1.52 | -17.2% | 3.31 | 883 |
| `statutory` | 19.8% | 1.44 | -18.4% | 3.31 | 886 |
| `base` | 16.2% | 1.21 | -21.8% | 3.31 | 885 |
| `stress` | 12.8% | 0.98 | -24.3% | 3.30 | 884 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 16.2% | 3.8% |
| Sharpe | 1.21 | 0.35 |
| Profit Factor | 1.94 | 1.06 |
| Win Rate | 57.9% | 56.1% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 16.2% | 1.21 | -21.8% |
| `next_close` | 16.1% | 1.20 | -20.1% |
| `t2_open` | 15.6% | 1.17 | -21.0% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 7.5% | 0.66 | -17.6% | 250 |
| 2021 | 36.2% | 2.20 | -10.0% | 248 |
| 2022 | -8.2% | -0.55 | -16.0% | 248 |
| 2023 | 36.0% | 2.66 | -9.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 26.9% | 1.92 | -14.2% | 786 |
| bear_sideways | -17.9% | -1.29 | -15.4% | 202 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 45/885 trades (sharpe 0.35) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.21 vs threshold 0.00 |
| min_trades | PASS | 885 trades vs minimum 30 |
| min_exposure | PASS | exposure 64% / active days 98% vs minimum 55% |
| temporal_stability | PASS | dominant year 2021 carries 45% of gains; 75% of years positive |
| dsr | PASS | DSR 0.976 vs minimum 0.95 |
| pbo | FAIL | PBO 0.548 vs maximum 0.30 |

**Gates passed:** 8/10  •  **Overall:** FAIL
