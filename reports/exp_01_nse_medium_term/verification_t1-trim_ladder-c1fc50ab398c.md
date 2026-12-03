# Verification Scorecard — t1-trim_ladder-c1fc50ab398c

- **Strategy:** trim_ladder
- **Family:** portfolio_opt
- **Rebalance / top-n:** M / 40

## Verdict: FAIL

| Statistic | Value |
| --- | --- |
| Deflated Sharpe Ratio (DSR) | 0.975 |
| Effective trials ($N_{\text{eff}}$) | 2.00 |
| CSCV PBO | 0.648 |
| Causality Gate | PASS |

## Cost Sensitivity

| Profile | CAGR | Sharpe | MaxDD | Turnover | Trades |
| --- | --- | --- | --- | --- | --- |
| `gross` | 15.6% | 1.54 | -16.6% | 2.64 | 922 |
| `statutory` | 14.6% | 1.45 | -17.2% | 2.63 | 909 |
| `base` | 13.0% | 1.30 | -18.0% | 2.62 | 923 |
| `stress` | 11.4% | 1.15 | -18.8% | 2.60 | 917 |

## Top-5% Best Trades Trimmed Comparison

| Metric | Base (full) | Trimmed top-5% |
| --- | --- | --- |
| CAGR | 13.0% | 6.6% |
| Sharpe | 1.30 | 0.22 |
| Profit Factor | 2.78 | 1.84 |
| Win Rate | 69.1% | 67.5% |

## Execution Delay

| Fill mode | CAGR | Sharpe | MaxDD |
| --- | --- | --- | --- |
| `next_open` | 13.0% | 1.30 | -18.0% |
| `next_close` | 12.9% | 1.29 | -17.3% |
| `t2_open` | 12.7% | 1.27 | -17.3% |

## Regime Breakdown

| Year | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| 2020 | 19.0% | 2.98 | -2.9% | 250 |
| 2021 | 11.2% | 1.02 | -10.5% | 248 |
| 2022 | -4.3% | -0.32 | -15.0% | 248 |
| 2023 | 28.8% | 2.83 | -5.8% | 245 |

| Regime | CAGR | Sharpe | MaxDD | Days |
| --- | --- | --- | --- | --- |
| bull | 20.7% | 1.96 | -11.7% | 772 |
| bear_sideways | -11.7% | -1.32 | -11.5% | 216 |

## Full Gate Checklist

| Gate | Status | Summary |
| --- | --- | --- |
| causality_perturbation | PASS | pre-cutoff signals are invariant to future data corruption |
| trim_top_trades | FAIL | edge collapses without top 47/923 trades (sharpe 0.22) |
| execution_delay | PASS | edge survives T+2 execution (97% of next_open sharpe) |
| parameter_stability | PASS | 100% of neighbours keep a positive Sharpe |
| base_cost_sharpe | PASS | base cost sharpe 1.30 vs threshold 0.00 |
| min_trades | PASS | 923 trades vs minimum 30 |
| dsr | PASS | DSR 0.975 vs minimum 0.95 |
| pbo | FAIL | PBO 0.648 vs maximum 0.30 |

**Gates passed:** 6/8  •  **Overall:** FAIL
