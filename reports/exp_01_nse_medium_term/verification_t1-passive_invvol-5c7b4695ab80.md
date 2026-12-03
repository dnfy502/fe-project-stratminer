# Verification Scorecard — t1-passive_invvol-5c7b4695ab80

- **Strategy:** passive_invvol
- **Family:** trend_defense
- **Rebalance / top-n:** M / 250

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.946 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.861 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 16.3% | 1.32 | -18.6% | 1.99 | 3951 |
| `statutory` | 14.4% | 1.20 | -19.8% | 1.97 | 3937 |
| `base` | 12.8% | 1.08 | -20.6% | 1.96 | 3949 |
| `stress` | 10.9% | 0.94 | -21.7% | 1.95 | 3919 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 12.8% | 6.4% |
| Sharpe | 1.08 | 0.17 |
| Profit Factor | 2.63 | 1.74 |
| Win Rate | 61.9% | 59.9% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 12.8% | 1.08 | -20.6% |
| `next_close` | 12.6% | 1.06 | -20.1% |
| `t2_open` | 12.6% | 1.07 | -20.1% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 0.0% | 0.00 | 0.0% | 250 |
| 2021 | 25.6% | 1.80 | -9.9% | 248 |
| 2022 | -2.1% | -0.05 | -19.3% | 248 |
| 2023 | 32.0% | 2.72 | -9.3% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 21.7% | 1.81 | -10.9% | 772 |
| bear_sideways | -15.2% | -1.14 | -17.2% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 198/3949 trades (sharpe 0.17) |
| execution_delay | PASS | edge survives T+2 execution (100% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.08 vs threshold 0.00 |
| min_trades | PASS | 3949 trades vs minimum 30 |
| dsr | FAIL | DSR 0.946 vs minimum 0.95 |
| pbo | FAIL | PBO 0.861 vs maximum 0.30 |

**Gates passed:** 5/8  •  **Overall:** FAIL
